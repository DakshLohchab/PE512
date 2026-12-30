"""Check unflattened multiplicity and flattened generic logic cones."""

import json
import subprocess
import sys
from collections import Counter, defaultdict
from functools import cache

from check_pair_synth import COMB, FF
from controller_trace import ROOT
from run_spi import RTL, fresh


def audit(module, top):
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

    if top == "pe512_known":
        assert len(flops) == 32
        return {
            "state_bits": len(flops),
            "comb": len(args),
            "known_D": levels(inputs(ports["known"]["bits"], "D")),
            "known_all": levels(inputs(ports["known"]["bits"])),
        }
    prefix = "spi."
    cs = stages(prefix, ports["ui_in"]["bits"][:3])[2:]
    reply = wires[prefix + "reply"]["bits"]
    assert len(reply) == 32 and reply[31] == "0"
    reply = reply[:31]  # status range 0..7, upper bit tied low
    result = {
        "state_bits": len(flops),
        "comb": len(args),
        "chains": 16,
        "clock": "posedge clk",
        "reply_D": levels(inputs(reply, "D")),
        "reply_all": levels(inputs(reply)),
    }
    for i, key in enumerate(("miso", "ready")):
        q = ports["uo_out"]["bits"][i : i + 1]
        result[key] = levels(inputs(q))
    stages("core.sampler.", ports["ui_in"]["bits"][3:] + ports["uio_in"]["bits"])
    result.update(delta_state=len(flops) - 1131, delta_comb=len(args) - 5355)
    for key in ("offered", "polled", "tx_credit"):
        bits = wires[key]["bits"]
        result[key] = levels(bits)
        result["cs_to_" + key] = levels(bits, cs)
        result[key + "_to_reply"] = levels(inputs(reply, "D"), bits)
    result["cs_to_reply"] = levels(inputs(reply), cs)
    for key, offset in (("uo_out", 3), ("uio_out", 0), ("uio_oe", 0)):
        bits = ports[key]["bits"][offset:]
        result[key] = {k: levels(inputs(bits, k)) for k in "DER"}
    for key in (
        "read_value",
        "response",
        "run",
        "halt",
        "mem_en",
        "mem_we",
        "mem_addr",
        "irq",
        "legacy_tx",
        "legacy_rx",
        "events",
    ):
        result[key] = levels(wires[key]["bits"])
    result["read_to_reply"] = levels(inputs(reply, "D"), wires["read_value"]["bits"])
    result["legacy_tx_to_grants"] = levels(
        wires["offered"]["bits"], wires["legacy_tx"]["bits"]
    )
    result["legacy_rx_to_grants"] = levels(
        wires["polled"]["bits"], wires["legacy_rx"]["bits"]
    )
    return result


def main(tool):
    out = ROOT / "synth"
    fresh(out)
    results = {}
    for top in ("pe512_known", "pe512_controller"):
        script = out / (top + ".ys")
        net = out / (top + ".json")
        hierarchy = out / (top + "-hierarchy.json")
        script.write_text(f"""read_verilog -sv {" ".join(map(str, RTL))}
hierarchy -check -top {top}
proc
opt
check -assert
write_json {hierarchy}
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
                stdout=f,
                stderr=subprocess.STDOUT,
                check=True,
                timeout=300,
            )
        modules = json.loads(hierarchy.read_text())["modules"]
        mult = Counter()

        def visit(name, modules=modules, mult=mult):
            for c in modules[name]["cells"].values():
                if c["type"] in modules:
                    mult[c["type"]] += 1
                    visit(c["type"])

        visit(top)
        if top == "pe512_controller":
            assert all(
                mult[k] == 1 for k in ("pe512_core", "pe512_mgmt_spi", "pe512_xfer")
            )
            assert not mult["pe512_managed_core"] and not mult["pe512_fetch_memory"]
        results[top] = audit(json.loads(net.read_text())["modules"][top], top)
        results[top]["instances"] = mult
        print("PASS", top, results[top])
    (out / "summary.json").write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    main(sys.argv[1])
