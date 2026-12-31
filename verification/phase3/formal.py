"""Prove safety separately from covers. Fail on timeout or an absent expected witness."""

import json
import os
import re
import subprocess
from pathlib import Path

if not __debug__:
    raise RuntimeError("enable assertions")
root = Path("build/phase3/formal")
root.mkdir(parents=True, exist_ok=True)
src = Path("verification/phase3")
tool = os.environ.get("YOSYS", "yosys")
fifo = Path("rtl/pe512_fifo.sv")
raw = fifo.read_text()


def derive(name, old, new):
    assert raw.count(old) == 1
    path = root / name
    path.write_text(raw.replace(old, new))
    return path


bad = derive("bad.sv", "write_req && !full", "write_req && (!full || read_req)")
taps = derive(
    "taps.sv",
    "module pe512_fifo (",
    "module pe512_fifo (output [1:0] rp,wp,output [63:0] cells,",
)
taps.write_text(
    taps.read_text().replace(
        "endmodule",
        """assign rp=read_ptr;
assign wp=write_ptr;
assign cells={words[3],words[2],words[1],words[0]};
endmodule""",
    )
)
results = {}


def run(name, files, top, opts, kind):
    marker = {
        "proof": "no model found: SUCCESS!",
        "fault": "model found: FAIL!",
        "cover": "SAT solving finished - model found",
        "induction": "Induction step proven: SUCCESS!",
    }[kind]
    commands = f"""read_verilog -sv {files}
prep -flatten -top {top}
memory_map
opt
check -assert
sat {opts} -show-ports -timeout 160 -dump_vcd {root}/{name}.vcd
"""
    script = root / (name + ".ys")
    script.write_text(commands)
    log = root / (name + ".log")
    with log.open("w") as f:
        proc = subprocess.run(
            [tool, "-s", script],
            stdout=f,
            stderr=subprocess.STDOUT,
            check=False,
            timeout=350,
        )
    s = log.read_text()
    ok = proc.returncode == 0 and marker in s and "TIMEOUT" not in s
    results[name] = {
        "status": "PASS" if ok else "INCONCLUSIVE",
        "exit": proc.returncode,
        "goal": kind,
        "options": opts,
        "marker": marker if marker in s else None,
    }
    if ok and kind in ("fault", "cover"):
        rows = {}
        for t, key, value in re.findall(r"(?m)^\s*(\d+)\s+\\(\w+)\s+(\d+)\s", s):
            rows.setdefault(int(t), {})[key] = int(value)
        if kind == "fault":
            first = min(t for t, row in rows.items() if row["good"] == 0)
            if name == "full-write":
                assert (
                    rows[first]["full_read_fault"] == 1
                    and rows[first]["level_out"] == 4
                )
            else:
                assert rows[first - 1]["tb"] == 1 and rows[first]["inject"] == 1
            results[name]["first"] = first
        else:
            assert rows[max(rows)]["witness"] == 1
        results[name]["trace"] = rows
    print(name, results[name]["status"], flush=True)
    (root / "summary.json").write_text(json.dumps(results, indent=2) + "\n")
    if not ok:
        print(s[-600:])


q = src / "queue.sv"
run("full-write", f"{bad} {q}", "queue", "-seq 9 -prove good 1 -falsify", "fault")
run("smoke", f"{fifo} {q}", "queue", "-seq 9 -prove good 1 -verify", "proof")
instrumented = f"-DTAPS {taps} {q}"
run(
    "order",
    instrumented,
    "queue",
    "-seq 1 -tempinduct -maxsteps 5 -prove good 1 -verify",
    "induction",
)
run("wrap", instrumented, "queue", "-seq 10 -set-at 10 witness 1", "cover")
pair = (
    " ".join(
        "rtl/pe512_" + n + ".sv"
        for n in ("decode", "execute_comb", "lane", "fifo", "fetch_bank", "pair")
    )
    + f" {src}/relation.sv"
)
run(
    "isolation",
    pair,
    "relation",
    "-seq 16 -set inject 0 -prove good 1 -verify",
    "proof",
)
run("timeout", pair, "relation", "-seq 16 -set inject 0 -set-at 16 witness 1", "cover")
run(
    "shared-stall",
    pair,
    "relation",
    "-seq 16 -set inject 1 -prove good 1 -falsify",
    "fault",
)
run("deeper", f"{fifo} {q}", "queue", "-seq 10 -prove good 1 -verify", "proof")
assert all(d["status"] == "PASS" for d in results.values()), results
