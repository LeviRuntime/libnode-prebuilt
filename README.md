# libnode-prebuilt

Automated Windows x64 builds of Node.js as `libnode.dll`, with matching import libraries, headers, symbols and packaged runtime modules. Release assets are separate so runtime users can fetch the DLL and modules without downloading the development SDK.

The workflow checks the latest stable Node.js release daily. It resolves the upstream tag to an exact source commit, builds with Visual Studio x64 and Node's `vcbuild.bat release x64 dll package` configuration, verifies the output, and publishes a GitHub release. Normal release tags follow upstream as `vX.Y.Z`; workflow dispatch can publish a patch revision such as `v26.15.0-patch.1` from upstream tag `v26.15.0`.

## Local build

Requirements: Windows x64, Visual Studio 2022 C++ tools with the Visual Studio ClangCL and LLVM toolset components, Python 3, Git, NASM and 7-Zip. Node 26 also needs the Rust MSVC toolchain for Temporal. Open an x64 Visual Studio developer shell, then run:

```powershell
python scripts/build.py --version v24.1.0 --source <40-character-node-commit> --jobs 4
python scripts/verify.py
python scripts/package.py
python scripts/verify.py
```

`scripts/build.py` checks out the exact commit into `build/source` and stages outputs under `dist/windows-x64/`.

## Release files

- `libnode-windows-x64.tar.gz`: only `libnode.dll`, for runtime use.
- `node-modules-windows-x64.tar.gz`: a `node_modules/` tree for runtime deployments.
- `sdk-windows-x64.tar.gz`: Node.js headers, import/static libraries and the Node.js license for developers. This is indexed in `LeviRuntime/xmake-repo` as `libnode-prebuilt`.
- `pdb-windows-x64.tar.gz`: matching debug symbols.
- Each archive has a `.sha256` sidecar, following the `llvm-prebuilt` release convention.

The release tag always has a `v` prefix. For a patch rebuild, set the workflow `version` to `26.15.0-patch.1` and `upstream_tag` to `v26.15.0`; the old `v26.15.0` release remains untouched. Each patch rebuild needs a new alias such as `-patch.2` if the prior tag is already used. Patch aliases are SemVer prereleases, so xmake consumers should pin one explicitly, for example `add_requires("libnode-prebuilt 26.15.0-patch.1")`. Package versions in xmake's `versions.txt` do not include `v`.

After publishing, the workflow checks out `LeviRuntime/xmake-repo` with `secrets.XMAKE_REPO_TOKEN`, updates `packages/l/libnode-prebuilt/versions.txt` with the SDK archive checksum, and pushes the change. `upstream.json` records the upstream Node.js tag, exact source commit and published package version.
