"""Reproducible validation entry point. No network or external package needed."""

import argparse
import json
import platform
import subprocess
import sys
import unittest
from copy import deepcopy
from datetime import UTC, datetime
from itertools import zip_longest
from pathlib import Path
from time import perf_counter

from .asm import firmware
from .loopback import loopback
from .proof import controls
from .scenario import boot, experiment
from .spec import VALID
from .trace import Capture


def isolation(baseline, peer):
    for a, b in zip_longest(baseline.peers, peer.peers):
        if a != b:
            cycle = min(row[0] for row in (a, b) if row) // 2
            raise AssertionError(
                f"peer difference cycle {cycle}: fixed/OE/out/MISO/RX {a} vs {b}"
            )
    for k in ("uart", "uart_in", "spi"):
        m, n = getattr(baseline, k), getattr(peer, k)
        assert m.edges == n.edges
        if k == "spi":
            assert m.tx == n.tx and m.rx == n.rx and m.selected == n.selected
        else:
            assert m.words == n.words and m.starts == n.starts
    return {
        "changes_compared": len(peer.peers),
        "differences": 0,
        "first_divergence": None,
    }


def validate(args):
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    start = perf_counter()
    full = args.action == "full"
    report = {
        "utc": datetime.now(UTC).isoformat(),
        "python": platform.python_version(),
        "system": platform.system(),
        "command": "python -m pe512 "
        + " ".join(x for x in sys.argv[1:] if x != "--child"),
        "seed": 512,
        "duration_ms": args.ms,
        "results": {},
    }

    def save():
        report["seconds"] = round(perf_counter() - start, 3)
        (out / "summary.json").write_text(json.dumps(report, indent=2) + "\n")

    if full:
        suite = unittest.defaultTestLoader.discover("tests", top_level_dir=".")
        tests = unittest.TextTestRunner(verbosity=1).run(suite)
        if not tests.wasSuccessful():
            raise RuntimeError("quick tests failed")
        report.update(
            unit_tests=tests.testsRun,
            encodings=len(VALID),
            legal=sum(VALID),
            random_seeds=list(range(32)),
            controls=controls(),
        )
        print("Service controls complete", flush=True)
        save()
    for src in Path("firmware").glob("*.asm"):
        pr = firmware(src.stem)
        pr.save(out / src.name)
        (out / (src.stem + ".warnings")).write_text("\n".join(pr.warnings))
    t = perf_counter()
    template = boot(args.ms)
    assert template.words_written == template.words_compared == 512
    report["boot"] = {
        "cycles": template.chip.cycle,
        "frames": template.frames,
        "seconds": round(perf_counter() - t, 3),
        "words_written": template.words_written,
        "words_compared": template.words_compared,
    }
    cases = [
        ("nominal", 540, "normal", 17),
        ("worst", 570, "normal", 0),
        ("vary", "vary", "normal", 1),
        ("stretch", 540, "stretch", 17),
        ("nack", 540, "nack", 17),
        ("timeout", 540, "timeout", 17),
        ("reverse", 540, "normal", 17),
        ("nops", 570, "normal", 0),
    ]
    if not full:
        cases = [
            (
                args.variant,
                args.gap if args.gap == "vary" else int(args.gap),
                args.variant,
                17,
            )
        ]
    for name, gap, variant, phase in cases:
        # Each copy starts from a completed, checked pin-level boot, before RUN.
        bus = boot(args.ms, reverse=True) if name == "reverse" else deepcopy(template)
        capture = Capture(
            out / name, args.wave if name in ("nominal", "timeout") or not full else 0
        )
        try:
            r, world, sched = experiment(
                bus,
                args.ms,
                gap,
                variant,
                phase,
                capture,
                range(0, 120 * args.ms, 24) if name == "nops" else (),
            )
            r["core_trace_sha256"] = capture.digest.hexdigest()
            if name == "reverse":
                assert (
                    r["core_trace_sha256"]
                    == report["results"]["nominal"]["core_trace_sha256"]
                )
            if name == "nominal":
                baseline = world
                baseline_gaps = sched.gaps
            if full and name in ("stretch", "nack", "timeout", "reverse"):
                assert baseline_gaps == sched.gaps
                r["isolation"] = isolation(baseline, world)
            r["host_nops"] = sum(
                (int(req, 16) >> 28) == 0 for _, req, _, _ in capture.host
            )
            report["results"][name] = r
            print(
                name,
                r["cycles"],
                r["max_gap"],
                r["uart_bytes"],
                r["spi_words"],
                r["i2c_stops"],
                r["faults"],
                flush=True,
            )
            save()
        except Exception as exc:
            capture.window("failure")
            report["failure"] = {
                "case": name,
                "error": str(exc),
                "cycle": bus.chip.cycle,
            }
            save()
            raise
        finally:
            capture.save(bus.world)
    if full:
        report["loopback"] = loopback()
        print("Loopback", report["loopback"], flush=True)
    report["passed"] = True
    save()
    print("PASS", out / "summary.json", report["seconds"], "s", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["full", "quick", "scenario"])
    parser.add_argument("--out", default="artifacts")
    parser.add_argument("--ms", type=int, default=10)
    parser.add_argument("--gap", choices=["540", "570", "vary"], default="540")
    parser.add_argument(
        "--variant", choices=["normal", "stretch", "timeout", "nack"], default="normal"
    )
    parser.add_argument(
        "--wave", type=int, default=8192, help="initial RUN cycles in VCD"
    )
    parser.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if not __debug__:
        parser.error("verification requires Python assertions")
    if args.ms < (10 if args.action == "full" else 1) or args.wave < 0:
        parser.error("invalid duration")
    if not args.child:
        cmd = [sys.executable, "-m", "pe512", *sys.argv[1:], "--child"]
        sys.exit(
            subprocess.run(
                cmd,
                check=False,
                timeout=60 if args.action == "quick" else 300 + 30 * args.ms,
            ).returncode
        )
    if args.action == "quick":
        unittest.main(module=None, argv=["unittest", "discover", "-v"])
    else:
        validate(args)


if __name__ == "__main__":
    main()
