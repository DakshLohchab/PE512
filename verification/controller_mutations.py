"""Compile isolated edits. Only a precise functional mismatch counts."""

import json
import shutil
import subprocess
from pathlib import Path

from pe512.spec import frame
from verification.controller_sweep import load
from verification.controller_trace import ROOT, Replay

EDITS = {
    "drop-tx": ("legacy_tx || x_offer", "x_offer"),
    "wrong-rx": ("legacy_rx ? addr[1:0]", "legacy_rx ? ~addr[1:0]"),
    "load7": ("<= offset + 8'd1;", "<= (offset + 8'd1) & 8'h7f;"),
    "gap": ("offset==0 || offset==loaded", "1'b1 || offset==loaded"),
    "retention": ("length>known[8*i +: 8]", "length!=known[8*i +: 8]"),
    "tag": ("metadata <= word[27:16];", "metadata <= {metadata[11:8],word[23:16]};"),
    "immediate": (".defer(defer)", ".defer(1'b0)"),
    "side-effect": ("cfg_write = accepted", "cfg_write = other_valid"),
    "partial": ("op==7 && !partial", "op==7"),
    "halt": ("halt = other_valid && op==8", "halt = 1'b0"),
    "clear": ("(errors & ~clear_mask) | events", "(errors | events) & ~clear_mask"),
    "irq": ("(|errors) || (|done)", "(|errors) || (|fault) || (|done)"),
    "snapshot": (
        "op==4 ? read_value",
        "op==4 ? ((addr==23 && timeout_evt[0]) ? 16'd0 : read_value)",
    ),
    "flush": ("op==9 ? mask", "op==9 ? 4'hf"),
}
EXPECTED = {
    "drop-tx": "DIFF E4011 actions 00000200 00000000",
    "gap": "DIFF E1002 control 00000003 00000503",
    "retention": "DIFF E2005 known 00000002 00000001",
    "tag": "DIFF E2508 reply 05010002 00010002",
    "immediate": "DIFF E2507 pins a0000004 20000006",
    "side-effect": "DIFF E3010 reg2 00000000 00000001",
    "partial": "DIFF E3510 control 00000003 00000007",
    "flush": "DIFF E4513 control 00001003 0000f003",
    "wrong-rx": "DIFF E69283 actions 0000100a 0000000a",
    "load7": "DIFF E64193 reg11 00000001 00000000",
    "halt": "DIFF E66737 actions 00000000 0000000a",
    "clear": "DIFF E65734 pins 60000006 60000002",
    "irq": "DIFF E66236 pins 60000002 60000006",
    "snapshot": "DIFF E67779 reply 0617010d 06170000",
}


def vectors(path, long):
    b = Replay()
    if long:
        load(b, 0, [0x5080, 0xC000, 1])
        b.raw(frame(3, 0, 18, 270))
        b.raw(frame(7, 1, 0, 1))
        b.raw(frame(10, 2, 0, 32767), start=b.last_start + 1080)
        b.raw(frame(10, 3, 0, 32767))
        b.raw(frame(8, 4))
        b.raw(frame(7, 5, 0, 1))
        b.raw(frame(4, 6, 23), start=b.last_start + 1080)
        b.raw(frame(8, 7))

        # Fresh RUN with external WAIT input high to produce a real RX head.
        class High:
            def inputs(self, q, pins):
                return 8, 0

            def after(self, q, pins):
                pass

        b.world = High()
        b.raw(frame(7, 8, 0, 1))
        b.raw(frame(6, 9, 0))
        b.raw(0)
    else:
        for op, a, d in [
            (1, 0, 1),
            (1, 2, 3),
            (1, 1, 2),
            (1, 0, 3),
            (2, 1, 0),
            (3, 2, 257),
            (7, 0, 1),
            (5, 1, 42),
            (9, 0, 1),
            (2, 2, 0),
            (0, 0, 0),
        ]:
            b.raw(frame(op, 5, a, d))
    pos = 0
    with (path / "vectors.txt").open("w") as f:
        for raw in b.chip.stim:
            values = [raw]
            for size in (12, 16, 4, 80):
                values.append(int.from_bytes(b.chip.trace[pos : pos + size], "little"))
                pos += size
            del values[3]  # Only the native runner checks the extra pulse bus.
            f.write(" ".join(format(v, "x") for v in values) + "\n")
    return b.chip.cycle


def main():
    root = ROOT / "mutants"
    if root.exists():
        shutil.rmtree(root)
    root.mkdir()
    results = {}
    for long in (False, True):
        p = root / ("long" if long else "short")
        p.mkdir()
        n = vectors(p, long)
        for name in [
            "control",
            *(
                k
                for k in EDITS
                if (k in ("wrong-rx", "load7", "halt", "clear", "irq", "snapshot"))
                == long
            ),
        ]:
            sources = sorted(Path("rtl").glob("*.sv"))
            if name != "control":
                source = Path(
                    "rtl/pe512_known.sv"
                    if name == "retention"
                    else "rtl/pe512_controller.sv"
                )
                old, new = EDITS[name]
                code = source.read_text()
                assert code.count(old) == 1
                mutated = p / (name + ".sv")
                mutated.write_text(code.replace(old, new))
                sources[sources.index(source)] = mutated
            subprocess.run(
                [
                    "iverilog",
                    "-g2012",
                    "-Wall",
                    "-s",
                    "tb_controller_compare",
                    "-o",
                    p / "sim",
                    *sources,
                    "verification/pe512_fetch_memory.sv",
                    "verification/controller_fixture.sv",
                    "verification/tb_controller_compare.sv",
                ],
                check=True,
                timeout=60,
            )
            result = subprocess.run(
                ["vvp", "sim"],
                cwd=p,
                check=False,
                capture_output=True,
                text=True,
                timeout=180,
            )
            (p / (name + ".log")).write_text(result.stdout + result.stderr)
            first = result.stdout.splitlines()[0]
            print(name, first, flush=True)
            if name == "control":
                assert result.returncode == 0 and first == f"PASS {n}"
            else:
                assert result.returncode == 1 and first.startswith("DIFF ")
                results[name] = first
    assert results == EXPECTED
    (root / "summary.json").write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    main()
