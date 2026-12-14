"""Verify staged libnode outputs or the separate release archives and hashes."""

import argparse
import pathlib
import tarfile

from common import ROOT, sha256

ARCHIVES = {
    "libnode-windows-x64.tar.gz": "libnode.dll",
    "sdk-windows-x64.tar.gz": "include/node/node.h",
    "pdb-windows-x64.tar.gz": ".pdb",
    "node-modules-windows-x64.tar.gz": "",
}


def verify_stage(sdk):
    required = [
        "libnode.dll", "sdk/lib/node.lib", "sdk/include/node/node.h", "sdk/LICENSE",
        "build-info.txt", "symbols", "node_modules",
    ]
    for relative in required:
        if not (sdk / relative).exists():
            raise RuntimeError(f"Missing libnode output: {relative}")
    profile = dict(line.split("=", 1) for line in (sdk / "build-info.txt").read_text(encoding="utf-8").splitlines() if "=" in line)
    if profile.get("host") != "windows-x64" or profile.get("linkage") != "dll" or profile.get("runtime") != "MD":
        raise RuntimeError("Unexpected libnode build profile")
    if not any((sdk / "symbols").glob("*.pdb")):
        raise RuntimeError("No PDB files were staged")
    if not any((sdk / "node_modules").iterdir()):
        raise RuntimeError("The packaged node_modules directory is empty")
    print(f"LIBNODE_STAGE_PASS {sdk}")


def verify_release(release):
    for name, expected in ARCHIVES.items():
        archive_path = release / name
        checksum_path = release / f"{name}.sha256"
        if not archive_path.is_file() or not checksum_path.is_file():
            raise RuntimeError(f"Missing release archive or checksum: {name}")
        fields = checksum_path.read_text(encoding="utf-8").split()
        if len(fields) != 2 or fields[1] != name or sha256(archive_path) != fields[0]:
            raise RuntimeError(f"Checksum mismatch: {name}")
        with tarfile.open(archive_path, "r:gz") as archive:
            members = archive.getmembers()
            names = {member.name.replace("\\", "/") for member in members}
            if any(pathlib.PurePosixPath(member.name).is_absolute() or ".." in pathlib.PurePosixPath(member.name).parts for member in members):
                raise RuntimeError(f"Unsafe path in archive: {name}")
            files = [member.name.replace("\\", "/") for member in members if member.isfile()]
            if name == "libnode-windows-x64.tar.gz" and files != ["libnode.dll"]:
                raise RuntimeError("The DLL archive must contain only libnode.dll")
            if name == "sdk-windows-x64.tar.gz":
                if expected not in names or "LICENSE" not in names:
                    raise RuntimeError("The SDK archive is missing headers or the Node.js license")
                if any(path.startswith(("node_modules/", "symbols/")) or path.lower().endswith((".dll", ".pdb")) for path in names):
                    raise RuntimeError("The SDK archive contains runtime modules, a DLL, or debug symbols")
            if name == "pdb-windows-x64.tar.gz" and (not files or any(not path.lower().endswith(".pdb") for path in files)):
                raise RuntimeError("The PDB archive must contain only PDB files")
            if name == "node-modules-windows-x64.tar.gz" and (
                not files or any(not path.startswith("node_modules/") for path in names)
            ):
                raise RuntimeError("The node_modules archive must contain only a node_modules/ tree")
    actual_archives = {path.name for path in release.glob("*.tar.gz")}
    if actual_archives != set(ARCHIVES):
        raise RuntimeError(f"Unexpected release archives: {sorted(actual_archives)}")
    actual_checksums = {path.name for path in release.glob("*.tar.gz.sha256")}
    expected_checksums = {f"{name}.sha256" for name in ARCHIVES}
    if actual_checksums != expected_checksums:
        raise RuntimeError("Release checksum sidecars do not match the archive set")
    print(f"LIBNODE_RELEASE_PASS {release}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sdk", type=pathlib.Path, default=ROOT / "dist/windows-x64")
    parser.add_argument("--release", type=pathlib.Path, default=ROOT / "dist")
    args = parser.parse_args()
    verify_stage(args.sdk.resolve(strict=True))
    if args.release.exists() and any(args.release.glob("*.tar.gz")):
        verify_release(args.release.resolve(strict=True))


if __name__ == "__main__":
    main()
