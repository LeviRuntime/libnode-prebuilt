"""Record the upstream tag, source commit and package version after a successful build."""

import argparse
import json
import os
import pathlib
import re
import subprocess

from common import ROOT, capture, run, write_github_output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", default=os.environ.get("NODE_VERSION", ""))
    parser.add_argument("--source", default=os.environ.get("NODE_SOURCE", ""))
    parser.add_argument("--commit", action="store_true", help="Commit and push the state update")
    args = parser.parse_args()
    if not re.fullmatch(r"v\d+\.\d+\.\d+", args.version) or not re.fullmatch(r"[0-9a-f]{40}", args.source):
        parser.error("Expected a stable version tag and exact 40-character Node.js source commit")
    (ROOT / "upstream.json").write_text(json.dumps({
        "upstream": args.version, "source": args.source, "version": args.version.removeprefix("v"),
    }, indent=4) + "\n", encoding="utf-8")
    if args.commit:
        run("git", "config", "user.name", "github-actions[bot]")
        run("git", "config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com")
        run("git", "add", "upstream.json")
        result = subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=ROOT)
        if result.returncode == 1:
            run("git", "commit", "-m", f"chore: record libnode {args.version}")
            run("git", "push")
        elif result.returncode != 0:
            result.check_returncode()
        write_github_output({"sha": capture("git", "rev-parse", "HEAD")})


if __name__ == "__main__":
    main()
