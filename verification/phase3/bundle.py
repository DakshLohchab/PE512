"""Create a new, checksum-protected review archive from an unchanged pinned checkout."""

import hashlib
import json
import subprocess
import sys
import zipfile
from pathlib import Path

if not __debug__:
    raise RuntimeError("Enable assertions")
base = "12ea7a77220a50a12e30779548031fb1a70ef57a"
root = Path.cwd()
evidence = Path("docs/results/phase-3")
build = Path("build/phase3")
src = Path("verification/phase3")


def git(*args):
    return subprocess.check_output(["git", *args], text=True).strip()


def sha(b):
    return hashlib.sha256(b).hexdigest()


def main():
    assert git("rev-parse", "HEAD") == base and not git("status", "--porcelain", "-uno")
    dest = (
        Path(sys.argv[1]).resolve()
        if len(sys.argv) > 1
        else root.parent / "PE512_Phase_3_Review.zip"
    )
    assert not dest.is_relative_to(root) and not dest.exists()
    subprocess.run(
        ["sha256sum", "-c", "--quiet", evidence / "baseline/tracked.sha256"], check=True
    )
    files = {name: Path(name) for name in git("ls-files").splitlines()}
    assert len(files) == 214
    for path in [Path("docs/phase-3.md"), *src.glob("*"), *evidence.rglob("*")]:
        if path.is_dir():
            continue
        assert path.suffix in {
            ".sv",
            ".py",
            ".cpp",
            ".sh",
            ".md",
            ".json",
            ".log",
            ".sha256",
            ".xml",
            ".csv",
            ".ys",
            ".tsv",
            ".txt",
            ".status",
            ".vcd",
            "",
        }
        files[str(path)] = path
    runs = json.loads((evidence / "totals.json").read_text())
    assert runs["cases"] == 18
    labels = sorted(p.name[:-11] for p in evidence.glob("*-wires.json"))
    assert len(labels) == 18
    for label in labels:
        for suffix in ("pins.gz", "drive.gz", "events.gz", "state.xz", "probe.xz"):
            name = f"{label}.{suffix}"
            files["captures/" + name] = (
                build / "compact" if suffix.endswith("xz") else build
            ) / name
    assert all(
        f.is_file() and not f.is_symlink() and f.resolve().is_relative_to(root)
        for f in files.values()
    )
    sums = {}
    with zipfile.ZipFile(
        dest, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=3
    ) as z:
        for name, path in sorted(files.items()):
            payload = path.read_bytes()
            sums[name] = sha(payload)
            z.writestr(name, payload)
        for name, body in (
            ("BASE_SHA", (base + "\n").encode()),
            ("REVIEW.md", (src / "README.md").read_bytes()),
        ):
            z.writestr(name, body)
            sums[name] = sha(body)
        z.writestr(
            "SHA256SUMS", "".join(f"{sums[name]}  {name}\n" for name in sorted(sums))
        )
    with zipfile.ZipFile(dest) as z:
        assert z.testzip() is None
        assert len(z.namelist()) == len(sums) + 1
        for line in z.read("SHA256SUMS").decode().splitlines():
            expected, name = line.split("  ", 1)
            assert sha(z.read(name)) == expected == sums[name], name
    print("PASS archive CRC and", len(sums), "checksums")
    print(dest, dest.stat().st_size, sha(dest.read_bytes()))


if __name__ == "__main__":
    main()
