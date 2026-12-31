"""Collect only completed, cross-checked trials. Machine-readable ledgers use core edges."""

import csv
import json
from pathlib import Path

from sim import OUT, save


def trial(name):
    return json.loads((OUT / (name + ".json")).read_text())


def table(name, header, rows):
    with (OUT / (name + ".csv")).open("w", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(header.split())
        writer.writerows(rows)


def hexwords(values):
    return " ".join(f"{w:04X}" for w in values)


def main():
    variants = ("normal", "stretch", "nack", "timeout")
    seeds = (512, 2601, 4096)
    labels = (
        ["540", "570", "vary", "nop", "margin"]
        + [f"{seed}-{variant}" for seed in seeds for variant in variants]
        + ["long"]
    )
    rows = []
    refills = []
    lanes = []
    for label in labels:
        s = trial(label)
        wire = trial(label + "-wires")
        error = s["errors"][-1][1] if s["errors"] else 0
        assert (
            error
            == {"normal": 0, "stretch": 0, "nack": 512, "timeout": 8704}[s["variant"]]
        )
        assert not s["missed_deadlines"] and not s["pending_reports"]
        assert s["probed"] + 1 == s["cycles"] == wire["halt"] - wire["e0"]
        assert wire["reports"] + len(s["nops"]) == s["frames"]
        assert wire["service_tx"] == sum(s["tx_data"]) - 12
        assert wire["service_rx"] == sum(map(len, s["rx_data"]))
        rows.append(
            [
                label,
                s["seed"],
                wire["e0"],
                wire["halt"],
                s["cycles"],
                s["cutoff"],
                wire["frames"],
                s["frames"],
                *wire["gaps"],
                *wire["uart"],
                *divmod(wire["spi_samples"], 16),
                s["i2c_stops"],
                f"{error:04X}",
                s["prefix"],
                s["peer_sha"],
            ]
        )
        for i, t in enumerate(s["trailing"]):
            lanes.append(
                [
                    label,
                    i,
                    t["accepted"],
                    t["pulled"],
                    hexwords(t["tx"]),
                    t["pushed"],
                    t["returned"],
                    hexwords(t["rx"]),
                    t["pc"],
                    f"{t['osr']:04X}",
                    f"{t['isr']:04X}",
                ]
            )
            refills.extend([label, i, *v] for v in s["leads"][i])
            if s["open_empty"][i] is not None:
                refills.append([label, i, *s["open_empty"][i], None, None])
    for seed in seeds:
        quartet = [trial(f"{seed}-{v}") for v in variants]
        for key in (
            "cycles",
            "cutoff",
            "peer_sha",
            "uart_bytes",
            "spi_words",
            "frames",
        ):
            assert all(t[key] == quartet[0][key] for t in quartet)
        for t in quartet[1:]:
            assert t["trailing"][:3] == quartet[0]["trailing"][:3]
            assert t["rx_data"][:3] == quartet[0]["rx_data"][:3]
    live = trial("live")
    assert set(live) == {"normal", "timeout", "nack"}
    for v, report in live.items():
        assert report["pin_sha"] == trial("512-" + v)["pin_sha"]
        if v != "normal":
            assert report["recovery"]["edges"] == 61020
    assert (OUT / "sweep.csv").read_bytes() == Path(
        "docs/results/sweep.csv"
    ).read_bytes()
    assert trial("abort")["expected"] == "commit gap 571"
    assert len(trial("negatives")) == 4 and len(trial("races")["irq"]) == 8
    assert (
        len(trial("power")) == 2
        and len(trial("uart")) == 11
        and len(trial("finite")) == 4
    )
    table(
        "runs",
        "case seed E0 HALT running native_cutoff physical_frames service_slots first_gap min_gap max_gap uart_tx uart_rx spi_full spi_partial i2c_stops error_hex native_prefix_sha256 isolation_sha256",
        rows,
    )
    table(
        "queues",
        "case lane accepted pulled tx_hex pushed returned rx_hex pc osr_hex isr_hex",
        lanes,
    )
    table("leads", "case lane empty refill pull lead", refills)
    totals = {
        "cases": len(rows),
        "running_edges": sum(r[4] for r in rows),
        "native_edges_including_boot": sum(r[5] for r in rows) + 1504,
        "frames_with_drain": sum(r[6] for r in rows),
        "service_slots": sum(r[7] for r in rows),
        "target_edges": sum(trial(x + "-wires")["target_edges"] for x in labels),
        "minimum_refill_lead": min(x[-1] for x in refills if x[-1] is not None),
        "refills": len(refills),
    }
    save("totals", totals)
    print("PASS", totals)


if __name__ == "__main__":
    main()
