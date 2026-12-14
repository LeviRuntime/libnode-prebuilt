"""Resolve the latest stable Node.js release and skip already published builds."""

import json
import os
import re
import subprocess
import urllib.error
import urllib.parse
import urllib.request

UPSTREAM = "nodejs/node"
VERSION = re.compile(r"^v(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")
ASSETS = {
    f"{name}{suffix}"
    for name in (
        "libnode-windows-x64.tar.gz", "sdk-windows-x64.tar.gz",
        "pdb-windows-x64.tar.gz", "node-modules-windows-x64.tar.gz",
    )
    for suffix in ("", ".sha256")
}


def api_get(path):
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "LeviRuntime-libnode-prebuilt"}
    if token := os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(f"https://api.github.com{path}", headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise


def latest_tag():
    tags = []
    for page in range(1, 11):
        try:
            releases = api_get(f"/repos/{UPSTREAM}/releases?per_page=100&page={page}")
        except urllib.error.HTTPError as error:
            if error.code != 403:
                raise
            request = urllib.request.Request("https://nodejs.org/dist/index.json", headers={"User-Agent": "LeviRuntime-libnode-prebuilt"})
            with urllib.request.urlopen(request, timeout=30) as response:
                versions = json.load(response)
            stable = []
            for item in versions:
                match = VERSION.fullmatch(item.get("version", ""))
                if match:
                    stable.append((tuple(map(int, match.groups())), item["version"]))
            if not stable:
                raise RuntimeError("No stable Node.js release found on nodejs.org")
            return max(stable)[1]
        if not isinstance(releases, list):
            raise RuntimeError("Cannot read Node.js releases")
        for release in releases:
            tag = release.get("tag_name", "")
            match = VERSION.fullmatch(tag)
            if match and not release.get("prerelease") and not release.get("draft"):
                tags.append((tuple(map(int, match.groups())), tag))
        if len(releases) < 100:
            break
    if not tags:
        raise RuntimeError("No stable Node.js release found")
    return max(tags)[1]


def select(version=""):
    tag = version or latest_tag()
    if not VERSION.fullmatch(tag):
        raise ValueError("Node.js version must be a stable tag such as v24.1.0")
    repository = os.environ.get("GITHUB_REPOSITORY", "LeviRuntime/libnode-prebuilt")
    try:
        release = api_get(f"/repos/{repository}/releases/tags/{urllib.parse.quote(tag, safe='')}")
    except urllib.error.HTTPError as error:
        if error.code != 403:
            raise
        output = subprocess.check_output(
            ["git", "ls-remote", f"https://github.com/{repository}.git", f"refs/tags/{tag}", f"refs/tags/{tag}^{{}}"],
            text=True, encoding="utf-8",
        )
        if any(f"refs/tags/{tag}" in line for line in output.splitlines()):
            raise RuntimeError(f"Release {tag} exists but its assets cannot be checked due to GitHub API rate limiting") from error
        release = None
    if release:
        assets = {asset["name"]: asset for asset in release.get("assets", [])}
        if not ASSETS.issubset(assets) or release.get("draft"):
            raise RuntimeError(f"Existing release {tag} is incomplete; repair it explicitly")
        checksum_asset = assets["sdk-windows-x64.tar.gz.sha256"]
        request = urllib.request.Request(checksum_asset["browser_download_url"], headers={"User-Agent": "LeviRuntime-libnode-prebuilt"})
        with urllib.request.urlopen(request, timeout=30) as response:
            fields = response.read(1024).decode("utf-8").split()
        digest = fields[0] if len(fields) == 2 and fields[1] == "sdk-windows-x64.tar.gz" else ""
        if not re.fullmatch(r"[a-f0-9]{64}", digest):
            raise RuntimeError(f"Published release {tag} has no valid libnode package checksum")
        return {"has_update": "false", "version": tag, "package_sha256": digest}
    try:
        reference = api_get(f"/repos/{UPSTREAM}/git/ref/tags/{urllib.parse.quote(tag, safe='')}")
    except urllib.error.HTTPError as error:
        if error.code != 403:
            raise
        output = subprocess.check_output(
            ["git", "ls-remote", f"https://github.com/{UPSTREAM}.git", f"refs/tags/{tag}", f"refs/tags/{tag}^{{}}"],
            text=True, encoding="utf-8",
        )
        references = {line.split()[1]: line.split()[0] for line in output.splitlines() if len(line.split()) == 2}
        source = references.get(f"refs/tags/{tag}^{{}}") or references.get(f"refs/tags/{tag}")
        if not source or not re.fullmatch(r"[0-9a-f]{40}", source):
            raise RuntimeError(f"Cannot resolve Node.js source commit for {tag}") from error
        return {"has_update": "true", "version": tag, "source": source}
    if not reference:
        raise RuntimeError(f"Node.js tag does not exist: {tag}")
    value = reference["object"]
    for _ in range(8):
        if value["type"] == "commit" and re.fullmatch(r"[0-9a-f]{40}", value["sha"]):
            source = value["sha"]
            break
        if value["type"] != "tag":
            break
        value = api_get(f"/repos/{UPSTREAM}/git/tags/{value['sha']}")["object"]
    else:
        source = ""
    if not source:
        raise RuntimeError(f"Cannot resolve Node.js source commit for {tag}")
    return {"has_update": "true", "version": tag, "source": source}


def main():
    values = select(os.environ.get("FORCED_VERSION", "").strip())
    for name, value in values.items():
        print(f"{name}={value}")
    from common import write_github_output
    write_github_output(values)


if __name__ == "__main__":
    main()
