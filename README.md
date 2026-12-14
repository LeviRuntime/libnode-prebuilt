# libnode-prebuilt

Automated Windows x64 builds of Node.js as `libnode.dll`, with matching import libraries, headers, symbols and packaged runtime modules. Release assets are separate so runtime users can fetch the DLL and modules without downloading the development SDK.

The workflow checks the latest stable Node.js release daily. It resolves the release tag to an exact source commit, builds with Visual Studio x64 and Node's `vcbuild.bat release x64 dll package` configuration, verifies the output, and publishes a GitHub release. Manual workflow runs can select a stable `vX.Y.Z` tag and build parallelism.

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

The release tag matches the upstream Node.js tag (`vX.Y.Z`). After publishing, the workflow checks out `LeviRuntime/xmake-repo` with `secrets.XMAKE_REPO_TOKEN`, updates `packages/l/libnode-prebuilt/versions.txt` with the SDK archive checksum, and pushes the change. `upstream.json` records the upstream Node.js tag, exact source commit and package version for the most recent successful automated build.
