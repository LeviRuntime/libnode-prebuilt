"""Update the libnode-prebuilt xmake package version and push the package repository."""

import argparse
from functools import cmp_to_key
import hashlib
import os
import pathlib
import re
import shutil
import subprocess

from check_update import compare_versions, format_version, parse_version
from common import ROOT, run, write_github_output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository", type=pathlib.Path, required=True, help="Checked out LeviRuntime/xmake-repo")
    parser.add_argument("--version", default=os.environ.get("PACKAGE_VERSION", ""))
    parser.add_argument("--commit", action="store_true", help="Commit and push the package update")
    args = parser.parse_args()
    package_version = parse_version(args.version)
    if package_version is None:
        parser.error("Expected an X.Y.Z package version, optionally with a patch alias")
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
    for line_number, line in enumerate(existing, start=1):
        fields = line.split()
        if not fields:
            continue
        if len(fields) != 2 or parse_version(fields[0]) is None or not re.fullmatch(r"[a-f0-9]{64}", fields[1]):
            raise ValueError(f"Invalid libnode version entry at {versions}:{line_number}")
        if fields[0] in records:
            raise ValueError(f"Duplicate libnode package version {fields[0]} at {versions}:{line_number}")
        records[fields[0]] = fields[1]
    version = format_version(package_version)
    records[version] = digest
    ordered = sorted(
        records,
        key=cmp_to_key(lambda left, right: compare_versions(parse_version(left), parse_version(right))),
        reverse=True,
    )
    versions.write_text("".join(f"{name} {records[name]}\n" for name in ordered), encoding="utf-8")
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
