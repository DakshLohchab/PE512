"""Check one clock, exact synchronizer connectivity and generic cone depths."""

import json
import subprocess
import sys
from collections import defaultdict
from functools import cache

from check_pair_synth import COMB, inspect
from run_core import ROOT, RTL, fresh

OUT = ROOT / "synth"


def audit(module):
    # Reuse the pair primitive whitelist and positive-edge clock checks.
    result = inspect(module)
    assert result["state_bits"] == 2 * 501 + 26 + 21
    wires = module["netnames"]
    ports = module["ports"]
    assert (
        len(ports["mem_rdata"]["bits"]) == 32
        and ports["mem_rdata"]["direction"] == "input"
    )
    registers = {}
    inputs = {}
    consumers = defaultdict(list)
    for name, cell in module["cells"].items():
        if cell["type"] == "$scopeinfo":
            continue
        conn = cell["connections"]
        args = []
        for k, bits in conn.items():
            if cell["port_directions"][k] == "input":
                args.extend(bits)
                for bit in bits:
                    consumers[bit].append((name, k))
        if cell["type"] in COMB:
            inputs[conn["Y"][0]] = args
        else:
            registers[conn["Q"][0]] = (name, cell)

    @cache
    def depth(bit):
        return 0 if bit not in inputs else 1 + max(map(depth, inputs[bit]))

    raw = ports["ui_in"]["bits"][3:] + ports["uio_in"]["bits"]
    first, second = [wires["sampler.stage" + str(n)] for n in (1, 2)]
    assert (
        first["attributes"]["async_reg"] == second["attributes"]["async_reg"] == "true"
    )
    s1, s2 = first["bits"], second["bits"]
    assert len(set(s1 + s2)) == 26
    assert wires["samples"]["bits"] == s2[:5] + ["0"] * 5 + s2[5:]
    for a, b in zip(raw + s1, s1 + s2, strict=True):
        name, cell = registers[b]
        assert cell["type"] == "$_SDFF_PP0_" and cell["connections"]["D"] == [a]
        assert consumers[a] == [(name, "D")]
    assert all(consumers[bit] for bit in s2)
    result["two_flop_chains"] = len(s1)
    result["ports"] = len(ports)
    result["port_bits"] = sum(len(port["bits"]) for port in ports.values())
    result["successor_levels"] = [
        max(map(depth, ports["successor_pc"]["bits"][i : i + 7])) for i in (0, 7)
    ]
    result["pin_register_levels"] = {}
    for output, skip in (("uo_out", 3), ("uio_out", 0), ("uio_oe", 0)):
        cells = [registers[bit][1] for bit in ports[output]["bits"][skip:]]
        result["pin_register_levels"][output] = {
            k: max(depth(bit) for cell in cells for bit in cell["connections"][k])
            for k in ("D", "E", "R")
        }
    return result


def main(tool):
    fresh(OUT)
    script = OUT / "core.ys"
    netlist = OUT / "core.json"
    script.write_text(f"""read_verilog -sv {" ".join(RTL)}
hierarchy -check -top pe512_core
proc
flatten
opt
check -assert
select -assert-none t:$dlatch t:$adlatch t:$dlatchsr
scc -expect 0
synth -top pe512_core -noabc
check -assert
scc -expect 0
stat
write_json {netlist}
""")
    with (OUT / "yosys.log").open("w") as f:
        subprocess.run(
            [tool, "-s", script],
            stdout=f,
            stderr=subprocess.STDOUT,
            timeout=180,
            check=True,
        )
    result = audit(json.loads(netlist.read_text())["modules"]["pe512_core"])
    (OUT / "summary.json").write_text(json.dumps(result, indent=2) + "\n")
    print("PASS generic core synthesis", result)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    main(sys.argv[1])
