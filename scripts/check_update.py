"""Select an upstream Node.js tag and the version used for the package release.

Normal releases use the upstream version unchanged (``26.15.0``). Patch rebuilds
can use an alias such as ``26.15.0-patch.1`` and publish as ``v26.15.0-patch.1``
while building from upstream tag ``v26.15.0``.
"""

import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request

UPSTREAM_REPOSITORY = os.environ.get("UPSTREAM_REPO", "nodejs/node")
PACKAGE_REPOSITORY = os.environ.get("GITHUB_REPOSITORY", "LeviRuntime/libnode-prebuilt")
STATE_FILE = os.environ.get("UPSTREAM_STATE", "upstream.json")
VERSION = re.compile(r"^v(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")
PACKAGE_VERSION = re.compile(
    r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
    r"(?:-([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?$"
)
ASSETS = {
    f"{name}{suffix}"
    for name in (
        "libnode-windows-x64.tar.gz", "sdk-windows-x64.tar.gz",
        "pdb-windows-x64.tar.gz", "node-modules-windows-x64.tar.gz",
    )
    for suffix in ("", ".sha256")
}

Core = tuple[int, int, int]
Version = tuple[Core, tuple[str, ...]]


def api_get(path):
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "LeviRuntime-libnode-prebuilt",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token := os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(f"https://api.github.com{path}", headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        if error.code == 403:
            raise RuntimeError("GitHub API denied the request; check GITHUB_TOKEN and API rate limits") from error
        raise


def parse_version(text):
    value = str(text).strip()
    if value.startswith("v"):
        value = value[1:]
    match = PACKAGE_VERSION.fullmatch(value)
    if not match:
        return None
    core = tuple(map(int, match.groups()[:3]))
    prerelease = tuple(match.group(4).split(".")) if match.group(4) else ()
    return core, prerelease


def format_version(version):
    core, prerelease = version
    value = ".".join(map(str, core))
    return f"{value}-{'.'.join(prerelease)}" if prerelease else value


def format_core(core):
    return ".".join(map(str, core))


def compare_versions(left, right):
    """Compare package versions using SemVer precedence."""
    if left[0] != right[0]:
        return -1 if left[0] < right[0] else 1
    left_pre, right_pre = left[1], right[1]
    if not left_pre or not right_pre:
        if left_pre == right_pre:
            return 0
        return 1 if not left_pre else -1
    for one, other in zip(left_pre, right_pre):
        if one == other:
            continue
        one_numeric, other_numeric = one.isdigit(), other.isdigit()
        if one_numeric and other_numeric:
            return -1 if int(one) < int(other) else 1
        if one_numeric != other_numeric:
            return -1 if one_numeric else 1
        return -1 if one < other else 1
    if len(left_pre) == len(right_pre):
        return 0
    return -1 if len(left_pre) < len(right_pre) else 1


def latest_upstream_tag():
    candidates = []
    for page in range(1, 11):
        releases = api_get(f"/repos/{UPSTREAM_REPOSITORY}/releases?per_page=100&page={page}")
        if not isinstance(releases, list):
            raise RuntimeError("Cannot read Node.js releases")
        for release in releases:
            tag = release.get("tag_name", "")
            match = VERSION.fullmatch(tag)
            if match and not release.get("prerelease") and not release.get("draft"):
                candidates.append((tuple(map(int, match.groups())), tag))
        if len(releases) < 100:
            break
    if not candidates:
        raise RuntimeError("No stable Node.js release found")
    return max(candidates)[1]


def source_commit(tag):
    reference = api_get(
        f"/repos/{UPSTREAM_REPOSITORY}/git/ref/tags/{urllib.parse.quote(tag, safe='')}"
    )
    if reference is None:
        raise RuntimeError(f"Node.js tag does not exist: {tag}")
    value = reference["object"]
    for _ in range(8):
        if value["type"] == "commit" and re.fullmatch(r"[0-9a-f]{40}", value["sha"]):
            return value["sha"]
        if value["type"] != "tag":
            break
        value = api_get(f"/repos/{UPSTREAM_REPOSITORY}/git/tags/{value['sha']}")["object"]
    raise RuntimeError(f"Cannot resolve Node.js source commit for {tag}")


def read_state():
    try:
        with open(STATE_FILE, encoding="utf-8") as handle:
            state = json.load(handle)
    except FileNotFoundError:
        return "", "", None
    upstream = str(state.get("upstream", ""))
    source = str(state.get("source", ""))
    version = parse_version(state.get("version", ""))
    if not upstream and not source and version is None:
        return "", "", None
    upstream_match = VERSION.fullmatch(upstream)
    if (
        not upstream_match
        or not re.fullmatch(r"[0-9a-f]{40}", source)
        or version is None
        or tuple(map(int, upstream_match.groups())) != version[0]
    ):
        raise RuntimeError(f"Invalid upstream release state in {STATE_FILE}")
    return upstream, source, version


def release_for(version):
    tag = "v" + format_version(version)
    return api_get(f"/repos/{PACKAGE_REPOSITORY}/releases/tags/{urllib.parse.quote(tag, safe='')}")


def package_tag_exists(tag):
    return api_get(f"/repos/{PACKAGE_REPOSITORY}/git/ref/tags/{urllib.parse.quote(tag, safe='')}") is not None


def release_checksum(release):
    if release.get("draft"):
        raise RuntimeError("The matching libnode release is still a draft")
    assets = {asset["name"]: asset for asset in release.get("assets", [])}
    if not ASSETS.issubset(assets):
        raise RuntimeError("The matching libnode release is incomplete; repair it explicitly")
    checksum_asset = assets["sdk-windows-x64.tar.gz.sha256"]
    request = urllib.request.Request(
        checksum_asset["browser_download_url"], headers={"User-Agent": "LeviRuntime-libnode-prebuilt"}
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        fields = response.read(1024).decode("utf-8").split()
    if len(fields) != 2 or fields[1] != "sdk-windows-x64.tar.gz" or not re.fullmatch(r"[a-f0-9]{64}", fields[0]):
        raise RuntimeError("The matching libnode release has an invalid SDK checksum")
    return fields[0]


def ensure_tag_available(version):
    tag = "v" + format_version(version)
    if release_for(version) or package_tag_exists(tag):
        raise RuntimeError(
            f"Release tag {tag} already exists and will not be deleted; "
            "publish a patch rebuild with a new version such as "
            f"{format_core(version[0])}-patch.1 instead"
        )


def set_outputs(*, version, upstream_tag, source, has_update, sha256=""):
    outputs = {
        "version": format_version(version),
        "node_version": upstream_tag,
        "upstream_tag": upstream_tag,
        "tag": "v" + format_version(version),
        "source": source,
        "package_sha256": sha256,
        "has_update": "true" if has_update else "false",
    }
    for name, value in outputs.items():
        print(f"{name}={value}")
        if output := os.environ.get("GITHUB_OUTPUT"):
            with open(output, "a", encoding="utf-8") as handle:
                handle.write(f"{name}={value}\n")


def select(version="", upstream_tag=""):
    if upstream_tag and not version:
        raise ValueError("Set a published package version when selecting a specific upstream tag")
    latest_tag = latest_upstream_tag()
    latest_match = VERSION.fullmatch(latest_tag)
    latest_version = tuple(map(int, latest_match.groups()))
    built_tag, built_source, published_version = read_state()

    if version:
        package_version = parse_version(version)
        if package_version is None:
            raise ValueError("Published version must be SemVer, for example 26.15.0-patch.1")
        selected_tag = upstream_tag or f"v{format_core(package_version[0])}"
        selected_match = VERSION.fullmatch(selected_tag)
        if not selected_match or tuple(map(int, selected_match.groups())) != package_version[0]:
            raise ValueError("The release version core must match a stable upstream vX.Y.Z tag")
        source = source_commit(selected_tag)
        if published_version is not None and compare_versions(package_version, published_version) <= 0:
            print(
                "warning: SemVer prerelease aliases sort before the matching stable version; "
                "consumers may need to pin this package version explicitly"
            )
        ensure_tag_available(package_version)
        set_outputs(version=package_version, upstream_tag=selected_tag, source=source, has_update=True)
        return

    if built_tag == latest_tag and published_version is not None:
        release = release_for(published_version)
        if release:
            checksum = release_checksum(release)
            set_outputs(
                version=published_version, upstream_tag=built_tag, source=built_source,
                has_update=False, sha256=checksum,
            )
            return
        tag = "v" + format_version(published_version)
        if package_tag_exists(tag):
            raise RuntimeError(f"Tag {tag} exists without a complete release; repair it explicitly")
        ensure_tag_available(published_version)
        source = source_commit(built_tag)
        set_outputs(version=published_version, upstream_tag=built_tag, source=source, has_update=True)
        return

    package_version = (latest_version, ())
    release = release_for(package_version)
    if release:
        checksum = release_checksum(release)
        source = source_commit(latest_tag)
        set_outputs(
            version=package_version, upstream_tag=latest_tag, source=source,
            has_update=False, sha256=checksum,
        )
        return
    ensure_tag_available(package_version)
    source = source_commit(latest_tag)
    set_outputs(version=package_version, upstream_tag=latest_tag, source=source, has_update=True)


def main():
    select(
        os.environ.get("FORCED_VERSION", "").strip(),
        os.environ.get("FORCED_UPSTREAM_TAG", "").strip(),
    )


if __name__ == "__main__":
    main()
