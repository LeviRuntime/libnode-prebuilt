"""Create separately downloadable gzip tar archives and SHA-256 sidecars."""

import argparse
import pathlib
import tarfile
import tempfile

from common import ROOT, sha256, write_github_output


def make_archive(source, output, archive_root=""):
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(prefix=f".{output.name}.", suffix=".tmp", dir=output.parent, delete=False) as temporary:
        staged = pathlib.Path(temporary.name)
    try:
        with tarfile.open(staged, mode="w:gz", compresslevel=6) as archive:
            for item in sorted(source.rglob("*")):
                relative = item.relative_to(source).as_posix()
                arcname = f"{archive_root}/{relative}" if archive_root else relative
                archive.add(item, arcname=arcname, recursive=False)
        staged.replace(output)
    finally:
        staged.unlink(missing_ok=True)
    digest = sha256(output)
    output.with_suffix(output.suffix + ".sha256").write_text(f"{digest}  {output.name}\n", encoding="utf-8")
    return digest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sdk", type=pathlib.Path, default=ROOT / "dist/windows-x64")
    args = parser.parse_args()
    sdk = args.sdk.resolve(strict=True)
    required = {
        "libnode.dll": sdk / "libnode.dll",
        "sdk/include/node/node.h": sdk / "sdk/include/node/node.h",
        "sdk/lib/node.lib": sdk / "sdk/lib/node.lib",
        "sdk/LICENSE": sdk / "sdk/LICENSE",
        "symbols": sdk / "symbols",
        "node_modules": sdk / "node_modules",
    }
    for name, path in required.items():
        if not path.exists():
            raise RuntimeError(f"Missing package input: {name}")
    output = ROOT / "dist"
    output.mkdir(parents=True, exist_ok=True)
    sources = {
        "sdk-windows-x64.tar.gz": sdk / "sdk",
        "pdb-windows-x64.tar.gz": sdk / "symbols",
        "node-modules-windows-x64.tar.gz": (sdk / "node_modules", "node_modules"),
    }
    # Package the DLL alone under a temporary directory outside the SDK tree.
    with tempfile.TemporaryDirectory(prefix=".libnode-dll-", dir=output) as temporary:
        dll_stage = pathlib.Path(temporary)
        (dll_stage / "libnode.dll").write_bytes((sdk / "libnode.dll").read_bytes())
        sources["libnode-windows-x64.tar.gz"] = dll_stage
        checksums = {}
        for name, source in sources.items():
            archive_root = ""
            if isinstance(source, tuple):
                source, archive_root = source
            digest = make_archive(source, output / name, archive_root)
            checksums[name] = digest
    sdk_hash = checksums["sdk-windows-x64.tar.gz"]
    write_github_output({"sdk_sha256": sdk_hash})
    print("\n".join(f"{name}: {digest}" for name, digest in checksums.items()))


if __name__ == "__main__":
    main()
