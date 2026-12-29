"""Audit actual flattened post-synthesis primitives and count logic levels."""

import json
import subprocess
import sys
from collections import defaultdict
from functools import cache

from check_pair_synth import COMB, FF
from run_spi import ROOT, RTL, fresh


def inspect(module, integrated):
    wires = module["netnames"]
    ports = module["ports"]
    flops = {}
    args = {}
    sinks = defaultdict(list)
    for name, cell in module["cells"].items():
        kind = cell["type"]
        if kind == "$scopeinfo":
            continue
        conn = cell["connections"]
        inputs = []
        for k, bits in conn.items():
            if cell["port_directions"][k] == "input":
                for b in bits:
                    sinks[b].append((name, k))
                    inputs.append(b)
        if kind in COMB:
            args[conn["Y"][0]] = inputs
        else:
            assert kind.startswith(FF) and conn["C"] == ports["clk"]["bits"], (
                kind,
                conn,
            )
            flops[conn["Q"][0]] = (name, conn)

    def levels(destinations, origins=()):
        # Ignore paths that do not pass through the requested starting net.
        @cache
        def depth(bit):
            if bit in origins:
                return 0
            if bit not in args:
                return -10000 if origins else 0
            return 1 + max(map(depth, args[bit]))

        n = max(map(depth, destinations))
        assert n >= 0
        return n

    def stages(prefix, raw):
        first, second = [wires[prefix + "stage" + str(i)] for i in (1, 2)]
        assert (
            first["attributes"]["async_reg"]
            == second["attributes"]["async_reg"]
            == "true"
        )
        a, b = first["bits"], second["bits"]
        assert len(set(a + b)) == 2 * len(raw)
        for source, dest in zip(raw + a, a + b, strict=True):
            name, conn = flops[dest]
            assert conn["D"] == [source] and sinks[source] == [(name, "D")]
            assert all(
                source not in p["bits"]
                for p in ports.values()
                if p["direction"] == "output"
            )
        assert all(sinks[q] for q in b)
        return b

    def inputs(bits, pins="DER"):
        return [b for q in bits for k in pins for b in flops[q][1].get(k, [])]

    prefix = "spi." if integrated else ""
    cs = stages(prefix, ports["ui_in" if integrated else "pins"]["bits"][:3])[2:]
    reply = wires[prefix + "reply"]["bits"]
    assert len(reply) == 32
    result = {
        "state_bits": len(flops),
        "comb": len(args),
        "chains": 3,
        "clock": "posedge clk",
        "reply_D": levels(inputs(reply, "D")),
        "reply_all": levels(inputs(reply)),
    }
    for i, key in enumerate(("miso", "ready")):
        q = ports["uo_out"]["bits"][i : i + 1] if integrated else ports[key]["bits"]
        result[key] = levels(inputs(q))
    if integrated:
        stages("core.sampler.", ports["ui_in"]["bits"][3:] + ports["uio_in"]["bits"])
        result.update(
            chains=16, delta_state=len(flops) - 1049, delta_comb=len(args) - 5087
        )
        for key in ("offered", "polled", "tx_credit"):
            bits = ports[key]["bits"]
            result[key] = levels(bits)
            result["cs_to_" + key] = levels(bits, cs)
            result[key + "_to_reply"] = levels(inputs(reply, "D"), bits)
        result["cs_to_reply"] = levels(inputs(reply), cs)
        for key, offset in (("uo_out", 3), ("uio_out", 0), ("uio_oe", 0)):
            bits = ports[key]["bits"][offset:]
            result[key] = {k: levels(inputs(bits, k)) for k in "DER"}
    return result


def main(tool):
    out = ROOT / "synth"
    fresh(out)
    results = {}
    for top in ("pe512_mgmt_spi", "pe512_managed_core"):
        script = out / (top + ".ys")
        net = out / (top + ".json")
        sources = RTL if top == "pe512_managed_core" else ["rtl/pe512_mgmt_spi.sv"]
        script.write_text(f"""read_verilog -sv {" ".join(map(str, sources))}
hierarchy -check -top {top}
proc
flatten
opt
check -assert
select -assert-none t:$dlatch t:$adlatch t:$dlatchsr
scc -expect 0
synth -top {top} -noabc
check -assert
scc -expect 0
stat
write_json {net}
""")
        with (out / (top + ".log")).open("w") as f:
            subprocess.run(
                [tool, "-s", script],
                check=True,
                timeout=240,
                stdout=f,
                stderr=subprocess.STDOUT,
            )
        results[top] = inspect(
            json.loads(net.read_text())["modules"][top], top == "pe512_managed_core"
        )
        print("PASS", top, results[top], flush=True)
    (out / "summary.json").write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    main(sys.argv[1])
