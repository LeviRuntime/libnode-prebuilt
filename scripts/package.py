"""Create separately downloadable gzip tar archives and SHA-256 sidecars."""

import argparse
import hashlib
import pathlib
import sys
import tarfile
import tempfile
import time

from common import ROOT, write_github_output


class Progress:
    def __init__(self, label, total_bytes, total_entries=0):
        self.label = label
        self.total_bytes = total_bytes
        self.total_entries = total_entries
        self.done_bytes = 0
        self.done_entries = 0
        self.started = time.monotonic()
        self.last_report = self.started

    def report(self, force=False):
        now = time.monotonic()
        if not force and now - self.last_report < 5:
            return
        self.last_report = now
        elapsed = max(now - self.started, 0.001)
        if self.total_bytes:
            fraction = min(self.done_bytes / self.total_bytes, 1)
            rate = self.done_bytes / elapsed
            remaining = max(self.total_bytes - self.done_bytes, 0) / rate if rate else 0
            if self.total_bytes < 1024:
                amount = f"{self.done_bytes:,}/{self.total_bytes:,} B"
                speed = f"{rate:.0f} B/s"
            elif self.total_bytes < 1024 ** 2:
                amount = f"{self.done_bytes / 1024:.1f}/{self.total_bytes / 1024:.1f} KiB"
                speed = f"{rate / 1024:.1f} KiB/s"
            else:
                amount = f"{self.done_bytes / 1024 ** 2:.0f}/{self.total_bytes / 1024 ** 2:.0f} MiB"
                speed = f"{rate / 1024 ** 2:.1f} MiB/s"
        else:
            fraction = self.done_entries / self.total_entries if self.total_entries else 1
            remaining = 0
            amount = f"{self.done_entries}/{self.total_entries} entries"
            speed = ""
        filled = min(int(fraction * 24), 24)
        eta = f"ETA {remaining:.0f}s" if remaining else "ETA <1s"
        detail = f" {self.done_entries:,}/{self.total_entries:,} entries" if self.total_entries else ""
        print(
            f"{self.label} [{'=' * filled}{' ' * (24 - filled)}] {fraction:6.1%} "
            f"{amount}{detail} {speed} elapsed {elapsed:.0f}s {eta}",
            file=sys.stderr,
            flush=True,
        )

    def add_bytes(self, count):
        self.done_bytes += count
        self.report()

    def add_entry(self):
        self.done_entries += 1
        self.report()


class ProgressReader:
    def __init__(self, source, progress):
        self.source = source
        self.progress = progress

    def read(self, size=-1):
        data = self.source.read(size)
        self.progress.add_bytes(len(data))
        return data


def scan_items(source, label):
    print(f"Scanning {label} inputs...", file=sys.stderr, flush=True)
    started = time.monotonic()
    last_report = started
    items = []
    total_bytes = 0
    for item in source.rglob("*"):
        items.append(item)
        if item.is_file() and not item.is_symlink():
            total_bytes += item.stat().st_size
        now = time.monotonic()
        if now - last_report >= 5:
            print(
                f"Scanning {label}: {len(items):,} entries, {total_bytes / 1024 ** 2:.0f} MiB found",
                file=sys.stderr,
                flush=True,
            )
            last_report = now
    items.sort()
    print(
        f"Scanned {label}: {len(items):,} entries, {total_bytes / 1024 ** 2:.0f} MiB total",
        file=sys.stderr,
        flush=True,
    )
    return items, total_bytes


def sha256_with_progress(path, label):
    total = path.stat().st_size
    progress = Progress(f"Hashing {label}", total)
    size = f"{total / 1024:.1f} KiB" if total < 1024 ** 2 else f"{total / 1024 ** 2:.0f} MiB"
    print(f"Hashing {label} ({size})...", file=sys.stderr, flush=True)
    progress.report(force=True)
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 ** 2), b""):
            digest.update(chunk)
            progress.add_bytes(len(chunk))
    progress.report(force=True)
    return digest.hexdigest()


def make_archive(source, output, archive_root=""):
    output.parent.mkdir(parents=True, exist_ok=True)
    items, total_bytes = scan_items(source, output.name)
    progress = Progress(f"Packing {output.name}", total_bytes, len(items))
    progress.report(force=True)
    with tempfile.NamedTemporaryFile(prefix=f".{output.name}.", suffix=".tmp", dir=output.parent, delete=False) as temporary:
        staged = pathlib.Path(temporary.name)
    try:
        with tarfile.open(staged, mode="w:gz", compresslevel=6) as archive:
            for item in items:
                relative = item.relative_to(source).as_posix()
                arcname = f"{archive_root}/{relative}" if archive_root else relative
                info = archive.gettarinfo(str(item), arcname=arcname)
                if info.isfile():
                    with item.open("rb") as handle:
                        archive.addfile(info, ProgressReader(handle, progress))
                else:
                    archive.addfile(info)
                progress.add_entry()
        progress.report(force=True)
        staged.replace(output)
    finally:
        staged.unlink(missing_ok=True)
    digest = sha256_with_progress(output, output.name)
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
