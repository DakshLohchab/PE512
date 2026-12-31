"""Independent decoder. No project imports. One row per rising core edge, little endian.
Control events give exact 120 MHz drive times. MISO sample is at rise minus 3q.
"""

import itertools
import struct
from random import Random


def data(ms, seed):
    r = Random(seed)

    def take(n, b=8):
        return [r.getrandbits(b) for _ in range(n)]

    u = [0, 255, 85, 170] + take(ms * 13 + 16)
    i = take(ms * 12 + 16)
    t = [x << 8 for _ in range(ms * 3 + 8) for x in [160, *take(2), 161]]
    return [u, [], take(ms * 66 + 32, 16), t], [
        [],
        [170, 85, 255, 0] + take(ms * 13 + 16),
        take(ms * 66 + 32, 16),
        i,
    ]


def frames(pins, drives):
    ui = pins[0::5].translate(bytes(i & 7 for i in range(256)))
    n = last = w = r = start = half = 0
    old = 4
    prev = 1
    result = []
    for q, v in struct.iter_unpack("<IB", drives):
        j = (q + 1) // 2 - 1
        assert q > prev and ui[(prev - 1) // 2 : j] == bytes([old]) * (
            j - (prev - 1) // 2
        ), ("drive", q)
        if (old ^ v) & 4:
            if v & 4:
                assert n == 32 and q - last == 16 and old & 1 == 0
                result.append(((q + 1) // 2 + 2, w, r, start, half))
            else:
                assert pins[((q - 1) // 2 - 1) * 5 + 2] & 2, ("READY", q)
                start = last = q
                w = r = n = 0
                half = None
        elif not v & 4 and (old ^ v) & 1:
            if not n:
                assert q - start == 16
            elif half is None:
                half = q - last
                assert half in (15, 60)
            else:
                assert q - last == half
            last = q
            if v & 1:
                assert prev == q - 3
                w = 2 * w + (v >> 1 & 1)
                r = 2 * r + (pins[5 * ((q - 3) // 2 - 1) + 2] & 1)
                n += 1
        prev, old = q, v
    assert old == 4 and all(v == 4 for v in ui[(prev - 1) // 2 :])
    return result


def host(fs, src):
    # Each request's result is reconstructed from the next physical frame.
    assert fs[0][2] == 0 and fs[-1][1] == 0
    ram = {}
    cfg = {}
    tx = [[] for _ in range(4)]
    rx = [[] for _ in range(4)]
    start = end = None
    reads = set()
    config_reads = set()
    slots = []
    for k, ((e, w, _, q, h), (_, _, resp, _, _)) in enumerate(itertools.pairwise(fs)):
        op, t, a, d = w >> 28, w >> 24 & 15, w >> 16 & 255, w & 65535
        assert (resp >> 24 & 15) == t, ("shifted response", k, hex(resp))
        if resp >> 28:
            assert k == 1 and op == 7 and resp == 0x62000000
            continue
        if op != 13:
            assert (resp >> 16) & 255 == a
            if op not in (2, 4, 12):
                assert resp & 65535 == 0
        if start is None and op != 7:
            assert h == 60
        else:
            assert h == 15
        if op in (1, 11):
            ram[op, a] = d
        if op in (2, 12):
            assert ram[op - 1, a] == resp & 65535
            assert (op - 1, a) not in reads
            reads.add((op - 1, a))
        if op == 3:
            cfg[a] = d
        if op == 4 and a in cfg:
            config_reads.add(a)
        if op == 4:
            assert resp & 65535 == (32 if k == 2 else cfg.get(a, 0))
        if op == 5:
            tx[a].append(d)
        if op == 7:
            assert d == 15 and start is None and len(ram) == len(reads) == 512
            assert config_reads == set(cfg) and len(cfg) == 12
            assert list(map(len, tx)) == [4, 0, 4, 4]
            assert tx == [x[:4] for x in src]
            start = e
        elif op == 8:
            end = e
        elif start is not None:
            assert op in (0, 13) and end is None
            slots.append((e, w, resp))
    assert start and end and end - slots[-1][0] == 540
    # Build slot n using report n-3 and the two already reserved words.
    free = [0] * 4
    last_nop = -24
    grants = []
    gaps = []
    for n, (e, w, r) in enumerate(slots):
        gap = e - (slots[n - 1][0] if n else start)
        gaps.append(gap)
        assert 540 <= gap <= 570
        if n >= 3:
            _, req, rep = slots[n - 3]
            if req >> 28 == 13:
                lane = req >> 20 & 3
                reserved = sum(
                    x >> 28 == 13 and x >> 20 & 3 == lane and bool(x & 0x800000)
                    for _, x, _ in slots[n - 2 : n]
                )
                credit = rep >> 19 & 7
                assert reserved <= credit <= 4, ("stale credit", n, credit, reserved)
                free[lane] = credit - reserved
        assert w >> 24 & 15 == n % 16
        if w >> 28 == 0:
            assert w & 0xFFFFFF == 0 and r == w and n - last_nop >= 24
            last_nop = n
            continue
        t, l = [(2, 2), (0, 1), (2, 2), (2, 2), (3, 3), (2, 2)][n % 6]
        assert (w >> 20 & 3, w >> 18 & 3) == (t, l) and w & 0x400000 and not w & 0x30000
        offer = bool(w & 0x800000)
        assert offer == bool(free[t] and len(tx[t]) < len(src[t])), ("stale credit", n)
        assert offer == bool(r & 0x800000) and not r & 0x70000
        if offer:
            assert (w & 65535) == src[t][len(tx[t])]
            tx[t].append(w & 65535)
            free[t] -= 1
        else:
            assert not w & 65535
        if r & 0x400000:
            rx[l].append(r & 65535)
        else:
            assert not r & 65535
        grants.append((e, t, offer, l, bool(r & 0x400000), r >> 19 & 7))
    return start, end, tx, rx, gaps, grants


def uart(stream):
    result = []
    starts = []
    i = 1
    while i < len(stream):
        if stream[i - 1] and not stream[i]:
            last = round(i + 9.5 * 60000000 / 115200)
            if last >= len(stream):
                break
            bits = [stream[round(i + (k + 0.5) * 60000000 / 115200)] for k in range(10)]
            assert (bits[0], bits[9]) == (0, 1), ("UART framing", i)
            result.append(sum(bits[k + 1] << k for k in range(8)))
            starts.append(i)
            i = last
        else:
            i += 1
    assert all(5207 <= b - a <= 5211 for a, b in itertools.pairwise(starts))
    return result


def spi(ui, uo, tx, rx):
    transitions = [i for i in range(1, len(uo)) if (uo[i] ^ uo[i - 1]) & 16]
    assert all(b - a == 30 for a, b in itertools.pairwise(transitions))
    assert all(not uo[i] & 64 for i in transitions)
    rises = transitions[::2]
    assert all(uo[i] & 16 for i in rises)
    assert all(b - a == 960 for a, b in zip(rises, rises[16:]))
    for k, i in enumerate(rises):
        assert uo[i] >> 5 & 1 == tx[k // 16] >> (15 - k % 16) & 1, (
            "SPI MOSI",
            k + 1,
            i,
        )
        assert ui[i] >> 4 & 1 == rx[k // 16] >> (15 - k % 16) & 1, (
            "SPI MISO",
            k + 1,
            i,
        )
    return rises


def i2c(events, check=True):
    # Events are absolute quanta and resolved SDA/SCL. Count each ACK explicitly.
    old = 3
    active = False
    low = last = stop = change = None
    times = {k: [] for k in ("low", "high", "setup", "period", "free", "sr_setup")}
    tokens = []
    sr = []
    bits = []
    for q, v in events:
        if (v ^ old) & 1:
            change = q
            if v & old & 2:
                if v & 1:
                    assert active and len(bits) == 1
                    tokens.append("P")
                    stop = q
                    active = False
                else:
                    if active:
                        assert len(bits) == 1
                        sr.append((last, q))
                        times["sr_setup"].append(q - last)
                    elif stop is not None:
                        times["free"].append(q - stop)
                    tokens.append("Sr" if active else "S")
                    active = True
                last = None
                bits = []
        if active and (old ^ v) & 2:
            if v & 2:
                if low is not None:
                    times["low"].append(q - low)
                if last is not None:
                    times["period"].append(q - last)
                if change is not None:
                    times["setup"].append(q - change)
                last = q
                bits.append(v & 1)
                if len(bits) == 9:
                    tokens.append(
                        (sum(x << (7 - k) for k, x in enumerate(bits[:8])), bits[8])
                    )
                    bits = []
            else:
                if last is not None:
                    times["high"].append(q - last)
                low = q
        old = v
    minima = {k: min(v) if v else None for k, v in times.items()}
    if check:
        for key, minimum in [
            ("low", 564),
            ("high", 480),
            ("period", 1200),
            ("setup", 30),
            ("free", 564),
            ("sr_setup", 564),
        ]:
            if times[key]:
                assert minima[key] >= minimum, (key, minima[key], minimum)
    return tokens, minima, sr, bits


def threshold(events):
    a, b = i2c(events)[2][0]
    result = []
    for delta in (563, 564):
        modified = [(a + delta if q == b else q, v) for q, v in events]
        assert all(y >= x for (x, _), (y, _) in itertools.pairwise(modified))
        try:
            _, mins, _, _ = i2c(modified)
        except AssertionError as err:
            assert err.args[0] == ("sr_setup", 563, 564), err
            result.append("rejected 563")
        else:
            assert delta == 564 and mins["sr_setup"] == 564
            result.append("accepted 564")
    assert len(result) == 2
    return result
