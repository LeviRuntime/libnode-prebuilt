"""Update the libnode-prebuilt xmake package version and push the package repository."""

import argparse
import hashlib
import os
import pathlib
import re
import shutil
import subprocess

from common import ROOT, run, write_github_output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository", type=pathlib.Path, required=True, help="Checked out LeviRuntime/xmake-repo")
    parser.add_argument("--version", default=os.environ.get("NODE_VERSION", ""))
    parser.add_argument("--commit", action="store_true", help="Commit and push the package update")
    args = parser.parse_args()
    if not re.fullmatch(r"v\d+\.\d+\.\d+", args.version):
        parser.error("Expected a stable Node.js version tag such as v24.1.0")
    repository = args.repository.resolve(strict=True)
    package = repository / "packages/l/libnode-prebuilt"
    template = ROOT / "templates/libnode-prebuilt.xmake.lua"
    if not template.is_file():
        raise RuntimeError(f"Missing xmake package template: {template}")
    package.mkdir(parents=True, exist_ok=True)
    shutil.copy2(template, package / "xmake.lua")
    asset = ROOT / "dist/sdk-windows-x64.tar.gz"
    digest = os.environ.get("PACKAGE_SHA256", "")
    if asset.is_file():
        with asset.open("rb") as handle:
            digest = hashlib.file_digest(handle, "sha256").hexdigest()
    if not re.fullmatch(r"[a-f0-9]{64}", digest):
        raise RuntimeError("Missing or invalid SHA-256 for the published SDK archive")
    versions = package / "versions.txt"
    existing = versions.read_text(encoding="utf-8").splitlines() if versions.exists() else []
    records = {}
    for line in existing:
        fields = line.split()
        if len(fields) == 2:
            records[fields[0]] = fields[1]
    version = args.version.removeprefix("v")
    records[version] = digest
    versions.write_text("".join(f"{name} {value}\n" for name, value in sorted(records.items(), key=lambda item: tuple(map(int, item[0].split("."))), reverse=True)), encoding="utf-8")
    if args.commit:
        run("git", "config", "user.name", "github-actions[bot]", cwd=repository)
        run("git", "config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com", cwd=repository)
        run("git", "add", "packages/l/libnode-prebuilt/xmake.lua", "packages/l/libnode-prebuilt/versions.txt", cwd=repository)
        result = subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=repository)
        if result.returncode == 1:
            run("git", "commit", "-m", f"feat: update libnode-prebuilt to {version}", cwd=repository)
            run("git", "push", cwd=repository)
        elif result.returncode != 0:
            result.check_returncode()
        write_github_output({"xmake_sha": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repository, text=True).strip()})
    print(f"Updated {package} to {version} ({digest})")


if __name__ == "__main__":
    main()
