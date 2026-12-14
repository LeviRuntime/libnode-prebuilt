"""Record the upstream tag, source commit and package version after a successful build."""

import argparse
import json
import os
import pathlib
import re
import subprocess

from common import ROOT, capture, run, write_github_output


UPSTREAM_VERSION = re.compile(r"^v(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")
PACKAGE_VERSION = re.compile(
    r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
    r"(?:-([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?$"
)


def parse_package_version(value):
    value = value.removeprefix("v")
    match = PACKAGE_VERSION.fullmatch(value)
    return (tuple(map(int, match.groups()[:3])), value) if match else None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", default=os.environ.get("PACKAGE_VERSION", ""))
    parser.add_argument("--upstream", default=os.environ.get("NODE_UPSTREAM", ""))
    parser.add_argument("--source", default=os.environ.get("NODE_SOURCE", ""))
    parser.add_argument("--commit", action="store_true", help="Commit and push the state update")
    args = parser.parse_args()
    package_version = parse_package_version(args.version)
    upstream_match = UPSTREAM_VERSION.fullmatch(args.upstream)
    if (
        package_version is None
        or upstream_match is None
        or package_version[0] != tuple(map(int, upstream_match.groups()))
        or not re.fullmatch(r"[0-9a-f]{40}", args.source)
    ):
        parser.error("Expected matching package/upstream versions and an exact 40-character source commit")
    (ROOT / "upstream.json").write_text(json.dumps({
        "upstream": args.upstream, "source": args.source, "version": package_version[1],
    }, indent=4) + "\n", encoding="utf-8")
    if args.commit:
        run("git", "config", "user.name", "github-actions[bot]")
        run("git", "config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com")
        run("git", "add", "upstream.json")
        result = subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=ROOT)
        if result.returncode == 1:
            run("git", "commit", "-m", f"chore: record libnode {package_version[1]}")
            run("git", "push")
        elif result.returncode != 0:
            result.check_returncode()
        write_github_output({"sha": capture("git", "rev-parse", "HEAD")})


if __name__ == "__main__":
    main()
