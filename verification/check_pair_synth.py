"""Audit the flattened pair and count the generic logic feeding its successor."""

import json
import subprocess
import sys
from collections import Counter
from functools import cache

from run_pair import BUILD, RTL, fresh

OUT = BUILD / "synth"
COMB = {"$_AND_", "$_OR_", "$_XOR_", "$_NOT_", "$_MUX_"}
FF = ("$_SDFFE_P", "$_SDFFCE_P", "$_DFFE_P", "$_DFF_P", "$_SDFF_P")


def inspect(module):
    ports = module["ports"]
    cells = module["cells"]
    clk = ports["clk"]["bits"]
    drivers = {}
    hist = Counter()
    flops = 0
    for name, cell in cells.items():
        kind = cell["type"]
        conn = cell["connections"]
        if kind == "$scopeinfo":
            continue
        hist[kind] += 1
        if kind in COMB:
            (out,) = conn["Y"]
            drivers[out] = name
        else:
            assert kind.startswith(FF) and conn["C"] == clk, (name, kind, conn)
            flops += 1

    @cache
    def cone(bit):
        if bit not in drivers:
            return frozenset(), 0
        name = drivers[bit]
        cell = cells[name]
        inputs = [
            cone(w)
            for k, wires in cell["connections"].items()
            if cell["port_directions"][k] == "input"
            for w in wires
        ]
        return frozenset([name]).union(*(s for s, _ in inputs)), 1 + max(
            d for _, d in inputs
        )

    paths = [cone(bit) for bit in ports["successor_pc"]["bits"]]
    gates = set().union(*(s for s, _ in paths))
    levels = max(d for _, d in paths)
    assert levels > 0 and flops >= 190 + 256
    return {
        "clock": "posedge clk",
        "latches": 0,
        "combinational_loops": 0,
        "cells": hist,
        "state_bits": flops,
        "combinational": len(drivers),
        "successor_cone": {
            "cells": len(gates),
            "levels": levels,
            "types": Counter(cells[n]["type"] for n in gates),
        },
    }


def synth(tool, bank):
    path = OUT / str(bank)
    path.mkdir()
    script = path / "pair.ys"
    netlist = path / "pair.json"
    script.write_text(f"""read_verilog -sv {" ".join(RTL)}
chparam -set BANK_ID {bank} pe512_pair
hierarchy -check -top pe512_pair
rename -top pe512_pair
proc
flatten
opt
check -assert
select -assert-none t:$dlatch t:$adlatch t:$dlatchsr
scc -expect 0
synth -top pe512_pair -noabc
check -assert
scc -expect 0
stat
write_json {netlist}
""")
    with (path / "yosys.log").open("w") as log:
        subprocess.run(
            [tool, "-s", script],
            stdout=log,
            stderr=subprocess.STDOUT,
            timeout=180,
            check=True,
        )
    module = json.loads(netlist.read_text())["modules"]["pe512_pair"]
    assert module["ports"]["slot_lane"]["bits"][1] == str(bank)
    assert module["ports"]["mem_rdata"]["direction"] == "input"
    return inspect(module)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    fresh(OUT)
    summary = {bank: synth(sys.argv[1], bank) for bank in range(2)}
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print("PASS generic pair synthesis", summary)
