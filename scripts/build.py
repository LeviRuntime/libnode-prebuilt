"""Build Node.js as a Windows x64 DLL and stage the redistributable SDK."""

import argparse
import os
import pathlib
import shutil
import subprocess
import tempfile

from common import ROOT, capture, run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", default=os.environ.get("NODE_VERSION"), help="Exact Node.js tag, for example v24.1.0")
    parser.add_argument("--source", default=os.environ.get("NODE_SOURCE"), help="Exact Node.js source commit")
    parser.add_argument("--jobs", type=int, default=int(os.environ.get("BUILD_JOBS", "4")))
    parser.add_argument("--source-dir", type=pathlib.Path, default=ROOT / "build/source")
    args = parser.parse_args()
    if not args.version or not args.version.startswith("v") or not args.source:
        parser.error("--version and --source are required")
    if not 1 <= args.jobs <= 64:
        parser.error("--jobs must be between 1 and 64")
    if os.name != "nt":
        raise RuntimeError("libnode builds require Windows x64 and Visual Studio C++ tools")
    source = args.source_dir.resolve()
    source.parent.mkdir(parents=True, exist_ok=True)
    if not (source / ".git").exists():
        run("git", "-c", "core.longpaths=true", "clone", "--filter=blob:none", "--no-checkout", "https://github.com/nodejs/node.git", source)
    elif capture("git", "status", "--porcelain", cwd=source):
        raise RuntimeError("Node.js source checkout has local changes; use a clean build/source directory")
    run("git", "fetch", "--depth=1", "origin", args.version, cwd=source)
    run("git", "checkout", "--detach", args.source, cwd=source)
    actual_source = capture("git", "rev-parse", "HEAD", cwd=source)
    if actual_source != args.source:
        raise RuntimeError(f"Checked out {actual_source}, expected {args.source}")

    env = {name.upper(): value for name, value in os.environ.items()}
    path_entries = [env.get("PATH", "")]
    for tools in (
        pathlib.Path(env.get("PROGRAMFILES", r"C:\Program Files")) / "NASM",
        pathlib.Path(env.get("USERPROFILE", "")) / ".cargo/bin",
    ):
        if tools.is_dir():
            path_entries.append(str(tools))
    env["PATH"] = os.pathsep.join(path_entries)
    env["NUMBER_OF_PROCESSORS"] = str(args.jobs)
    # Rust std (used by Node's Temporal implementation) imports these Windows
    # synchronization APIs from synchronization.lib when linking with lld-link.
    link_flags = env.get("LINK", "").strip()
    synchronization_lib = "/defaultlib:synchronization.lib"
    if synchronization_lib.lower() not in link_flags.lower():
        env["LINK"] = f"{link_flags} {synchronization_lib}".strip()
    subprocess.run(
        ["cmd.exe", "/d", "/s", "/c", "call vcbuild.bat release x64 dll package"],
        cwd=source, env=env, check=True,
    )
    release = source / "Release"
    package = release / f"node-{args.version}-win-x64"
    required = [release / "libnode.dll", release / "node.lib", package / "include/node/node.h", package / "node_modules"]
    missing = [str(path) for path in required if not path.exists()]
    if missing:
        raise RuntimeError("Node.js build did not produce required outputs: " + ", ".join(missing))

    dist = ROOT / "dist/windows-x64"
    dist.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".libnode-install-", dir=dist.parent) as temporary:
        stage = pathlib.Path(temporary)
        shutil.copy2(release / "libnode.dll", stage / "libnode.dll")
        sdk = stage / "sdk"
        (sdk / "lib").mkdir(parents=True)
        (sdk / "include").mkdir()
        for library in release.glob("*.lib"):
            shutil.copy2(library, sdk / "lib" / library.name)
        shutil.copytree(release / "lib", sdk / "lib", dirs_exist_ok=True)
        shutil.copytree(package / "include/node", sdk / "include/node")
        shutil.copy2(source / "LICENSE", sdk / "LICENSE")
        shutil.copytree(package / "node_modules", stage / "node_modules")
        pdbs = sorted(release.glob("*.pdb"))
        if not pdbs:
            raise RuntimeError("Node.js build produced no PDB files")
        symbols = stage / "symbols"
        symbols.mkdir()
        for pdb in pdbs:
            shutil.copy2(pdb, symbols / pdb.name)
        (stage / "build-info.txt").write_text(
            f"upstream=nodejs/node\nversion={args.version}\nsource={args.source}\nhost=windows-x64\nlinkage=dll\nruntime=MD\n",
            encoding="utf-8",
        )
        if dist.exists():
            shutil.rmtree(dist)
        shutil.copytree(stage, dist)
    print(dist)


if __name__ == "__main__":
    main()
