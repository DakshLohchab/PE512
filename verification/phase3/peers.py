"""Cross-check recorded pins, regenerate all target inputs and run copied-trace faults."""

import gzip
import json
import struct
import sys

import wires
from live import world_at
from sim import OUT, ROOT, Pins, digest, pack, save, window


def regenerate(s, pins):
    world = world_at(s["ms"], s["seed"], s["start_q"], s["variant"])
    world.bus.cutoff = s["halt_cycle"] * 2
    prev = Pins(2, 0, 0)
    for e in range(s["start_q"] // 2 + 1, s["cutoff"] + 1):
        i = (e - 1) * 5
        ui, pad = world.inputs(2 * e, prev)
        assert (pins[i] & 248, pins[i + 1]) == (ui, pad), (
            "peer input",
            e,
            ui,
            pins[i] & 248,
            pad,
            pins[i + 1],
        )
        prev = Pins(*pins[i + 2 : i + 5])
        world.after(2 * e, prev)
    return world


def ownership(events, pins):
    old = 3
    owned = target = 0
    active = False
    for q, v in events:
        oe = pins[(q // 2 - 1) * 5 + 4] & 3
        if old & v & 2 and (v ^ old) & 1:
            read = active
            active = not v & 1
            n = 0
        if active and v & 2 and not old & 2:
            # After Sr, the address byte is still sent by the controller.
            # The extra rise immediately before Sr/P carries no byte.
            assert not oe & 2
            if n < 27:
                external = (n % 9 == 8) ^ (read and n >= 9)
                if external:
                    assert not oe & 1, (q, n, oe)
                    target += 1
                else:
                    assert (oe & 1) == 1 - (v & 1), (q, n, oe, v)
                    owned += 1
            n += 1
        old = v
    return owned, target


def grants_check(grants, state, start):
    for e, t, offer, l, pop, credit in grants:
        actions, _, _, _, counts = struct.unpack_from("<5I", state, (e - start) * 112)
        assert (actions >> 8 & 255) == (offer << t | pop << (4 + l)), ("grant", e)
        assert credit == 4 - (counts >> (3 * t) & 7), (
            "stale credit",
            e,
            credit,
            4 - (counts >> (3 * t) & 7),
        )


def negatives(pins, drives, s, fs, src, dst, rises, state):
    start = s["run_cycle"]
    log = {}

    def detect(name, e, edit, fn):
        try:
            fn()
        except AssertionError as ex:
            symptom = ex.args[0]
            assert symptom[0] == name, (name, symptom)
            log[name] = dict(
                first=symptom, edge=e, change=edit, **window("original", pins, 5, e)
            )
        else:
            raise AssertionError(("escaped", name))

    a = 5 * (start - 1)
    stop = 5 * (s["halt_cycle"] - 1)
    fault = bytearray(pins)
    fault[a + 5 * rises[0] + 2] ^= 32
    detect(
        "SPI MOSI",
        start + rises[0],
        "toggle UO5 at rising sample 1",
        lambda: wires.spi(fault[a:stop:5], fault[a + 2 : stop : 5], src[2], dst[2]),
    )
    e = next(
        e
        for e in range(start, s["halt_cycle"])
        if (pins[5 * (e - 1)] ^ pins[5 * (e - 2)]) & 16
    )
    fault = bytearray(pins)
    fault[5 * (e - 1)] ^= 16
    detect("peer input", e, "hold UI4 for one edge", lambda: regenerate(s, fault))
    assert log["peer input"]["first"][1] == e

    def replace(k, value):
        fault = bytearray(pins)
        _, _, reply, q, h = fs[k]
        for bit in range(32):
            j = ((q + 13 + 2 * h * bit) // 2 - 1) * 5 + 2
            fault[j] ^= ((reply ^ value) >> (31 - bit)) & 1
        return wires.frames(fault, drives)

    k = next(i for i, f in enumerate(fs) if f[0] == start)
    shifted = replace(k + 2, fs[k + 1][2])
    detect(
        "shifted response",
        fs[k + 2][0],
        {"frame": k + 2, "copy": k + 1},
        lambda: wires.host(shifted, src),
    )
    assert log["shifted response"]["first"][1] == k + 1
    previous = {}
    for i in range(k + 1, len(fs) - 2):
        lane = fs[i][1] >> 20 & 3
        credit = fs[i + 1][2] >> 19 & 7
        if lane in previous and credit != previous[lane][1] and i > k + 16:
            stale = previous[lane][1]
            bad = replace(i + 1, (fs[i + 1][2] & ~0x380000) | stale << 19)

            def check(bad=bad, i=i):
                entries = []
                for j in range(k + 1, i + 1):
                    e, w, *_ = bad[j]
                    rep = bad[j + 1][2]
                    entries.append(
                        (
                            e,
                            w >> 20 & 3,
                            bool(rep & 0x800000),
                            w >> 18 & 3,
                            bool(rep & 0x400000),
                            rep >> 19 & 7,
                        )
                    )
                grants_check(entries, state, start)

            detect(
                "stale credit",
                fs[i][0],
                {
                    "frame": i + 1,
                    "copy": previous[lane][0],
                    "old": credit,
                    "new": stale,
                },
                check,
            )
            assert log["stale credit"]["first"][1] == fs[i][0]
            break
        previous[lane] = (i + 1, credit)
    assert len(log) == 4
    save("negatives", log)


def verify(label):
    def get(suffix):
        return gzip.decompress((ROOT / f"{label}.{suffix}.gz").read_bytes())

    s = json.loads((OUT / (label + ".json")).read_text())
    pins, drives, state = map(get, ("pins", "drive", "state"))
    assert digest(pins) == s["pin_sha"]
    src, dst = wires.data(s["ms"], s["seed"])
    fs = wires.frames(pins, drives)
    base = fs[:-3] if label == "long" else fs
    start, end, tx, rx, gaps, grants = wires.host(base, src)
    assert (start, end, len(gaps), gaps[0]) == (
        s["run_cycle"],
        s["halt_cycle"],
        s["frames"],
        s["first_gap"],
    )
    assert [j for j, f in enumerate(base[-len(gaps) - 2 : -2]) if f[1] >> 28 == 0] == s[
        "nops"
    ]
    assert tx == [v[:n] for v, n in zip(src, s["tx_data"])] and rx == s["rx_data"]
    grants_check(grants, state, start)
    a = 5 * (start - 1)
    b = 5 * (end - 1)
    ui, uo = pins[a:b:5], pins[a + 2 : b : 5]
    mask = bytes(i >> 3 & 1 for i in range(256))
    out, inc = [wires.uart(x.translate(mask)) for x in (uo, ui)]
    assert (
        [len(out), len(inc)] == s["uart_bytes"]
        and out == tx[0][: len(out)]
        and inc == dst[1][: len(inc)]
    )
    rises = wires.spi(ui, uo, tx[2], dst[2])
    assert divmod(len(rises), 16) == (s["spi_words"], s["spi_partial_bits"])
    for lane, t in enumerate(s["trailing"]):
        assert len(tx[lane]) == t["accepted"] == t["pulled"] + len(t["tx"])
        assert tx[lane][t["pulled"] :] == t["tx"]
        assert t["returned"] == len(rx[lane]) == t["pushed"] - len(t["rx"])
        data = dst[lane][: t["pushed"]]
        assert rx[lane] + t["rx"] == ([x << 8 for x in data] if lane == 1 else data)
    if label == "540":
        negatives(pins, drives, s, fs, src, dst, rises, state)
    fresh = regenerate(s, pins)
    events = [x for x in fresh.bus.log if x[0] < 2 * end]
    tokens, mins, sr, bits = wires.i2c(events)
    assert (
        mins == s["i2c_min_q"]
        and [y - x for x, y in sr] == s["i2c_sr_setup_q"]
        and bits == s["i2c_partial"]
    )
    if s["variant"] == "nack":
        expected = ["S", (160, 0), (src[3][1] >> 8, 1), "P"]
    elif s["variant"] == "timeout":
        expected = ["S"]
    else:
        expected = []
        for i in range(len(dst[3]) // 2):
            x = src[3][4 * i : 4 * i + 4]
            if len(x) < 4:
                break
            expected.extend(
                [
                    "S",
                    (160, 0),
                    (x[1] >> 8, 0),
                    (x[2] >> 8, 0),
                    "Sr",
                    (161, 0),
                    (dst[3][2 * i], 0),
                    (dst[3][2 * i + 1], 1),
                    "P",
                ]
            )
    assert tokens == expected[: len(tokens)] and tokens.count("P") == s["i2c_stops"]
    owned = ownership(events, pins)
    timeline = json.dumps(
        {
            "uart": fresh.source.edges,
            "peers": fresh.peers,
            "resolved": fresh.bus.log,
            "drivers": fresh.bus.drive_log,
            "stretch": fresh.bus.target.stretches,
        },
        separators=(",", ":"),
    ).encode()
    pack(ROOT / (label + ".events.gz"), timeline)
    report = {
        "frames": len(fs),
        "uart": [len(out), len(inc)],
        "spi_samples": len(rises),
        "e0": start,
        "halt": end,
        "target_edges": s["cutoff"] - s["start_q"] // 2,
        "i2c_ownership": owned,
        "i2c_q": mins,
        "timeline": digest(timeline),
        "reports": len(grants),
        "gaps": [gaps[0], min(gaps), max(gaps)],
        "service_tx": sum(g[2] for g in grants),
        "service_rx": sum(g[4] for g in grants),
    }
    if label == "long":
        word = sum(
            (ui[i] >> 4 & 1) << (15 - j) for j, i in enumerate(rises[29984:30000])
        )
        assert (
            word == 0x95B8 and len(rx[2]) == 1874 and s["trailing"][2]["rx"] == [word]
        )
        assert [(f[1], f[2]) for f in fs[-3:]] == [
            (0x6B020000, 0),
            (0x6C020000, 0x0B0295B8),
            (0, 0x5C020000),
        ]
        report.update(word=hex(word), drain=fs[-3:], first_bit=29985, last_bit=30000)
    save(label + "-wires", report)
    print("PASS wires", label, report, flush=True)


if __name__ == "__main__":
    for group in sys.argv[1:]:
        if group == "short":
            labels = ["540", "570", "vary", "nop", "margin"]
        elif group in ("512", "2601", "4096"):
            labels = [group + "-" + v for v in ("normal", "stretch", "nack", "timeout")]
        else:
            labels = [group]
        for label in labels:
            verify(label)
