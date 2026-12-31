"""Compress successive edge deltas losslessly for review. No simulation input changes."""

import gzip
import hashlib
import lzma
import sys
from pathlib import Path

if not __debug__:
    raise RuntimeError("Enable assertions")
root = Path("build/phase3")
output = root / "compact"
output.mkdir(exist_ok=True)


def compress(label):
    for kind, width in (("probe", 36), ("state", 112)):
        name = f"{label}.{kind}"
        src = root / (name + ".gz")
        target = output / (name + ".xz")
        h = hashlib.sha256()
        filters = [
            {"id": lzma.FILTER_DELTA, "dist": width},
            {"id": lzma.FILTER_LZMA2, "preset": 0},
        ]
        with (
            gzip.open(src, "rb") as stream,
            lzma.open(target, "wb", filters=filters) as dest,
        ):
            while chunk := stream.read(1048576):
                dest.write(chunk)
                h.update(chunk)
        with lzma.open(target, "rb") as check:
            assert hashlib.file_digest(check, "sha256").digest() == h.digest()
        print(h.hexdigest(), name, flush=True)


if __name__ == "__main__":
    for label in sys.argv[1:] or sorted(p.name[:-8] for p in root.glob("*.pins.gz")):
        compress(label)
