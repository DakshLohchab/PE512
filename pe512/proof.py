"""Abstract service experiment, intentionally independent of chip and host."""

from collections import deque


def service(
    *,
    slots=2000,
    gap=570,
    depth=4,
    latency=3,
    pattern="SUSSIS",
    offset=0,
    packing=16,
    nop=0,
    phase=1,
):
    free = dict.fromkeys("SUI", 0)
    tx = dict.fromkeys("SUI", depth)
    rx = dict.fromkeys("SUI", 0)
    demand = dict.fromkeys("SUI", phase)
    spacing = {"S": 60 * packing, "U": 5100, "I": 5340}
    reports = {}
    window = deque(maxlen=18)

    def result(reason=None):
        return {
            "frames": n + 1,
            "reason": reason,
            "trace": list(window) if reason else [],
            "rotation": offset,
            "phase": phase,
        }

    for n in range(slots):
        t = (n + 1) * gap
        p = pattern[(n + offset) % len(pattern)]
        if nop and n % nop == 0:
            p = "-"
        if n - latency in reports:
            lane, credit, _ = reports.pop(n - latency)
            free[lane] = credit - sum(
                k == lane and sent for k, _, sent in reports.values()
            )
            assert free[lane] >= 0
        # Resolve demand on a slot boundary from the same pre-edge snapshot.
        on = []
        for k in "SUI":
            while demand[k] <= t:
                window.append((demand[k], k, "demand", tx[k], rx[k]))
                if not tx[k]:
                    return result(k + " TX empty")
                if rx[k] == 4:
                    return result(k + " RX full")
                if demand[k] == t:
                    on.append(k)
                else:
                    tx[k] -= 1
                    rx[k] += 1
                demand[k] += spacing[k]
        if p != "-":
            send = int(free[p] > 0)
            assert not send or tx[p] < depth
            tx[p] += send
            rx[p] -= int(rx[p] > 0)
            free[p] -= send
            window.append((t, p, "XFER", send, tx[p], rx[p]))
        else:
            window.append((t, p, "NOP"))
        for k in on:
            tx[k] -= 1
            rx[k] += 1
        if p != "-":
            reports[n] = p, depth - tx[p], send
    return result()


def controls():
    r = {}
    for label, kw in [
        ("late", {"latency": 5}),
        ("shallow", {"depth": 2}),
        ("slow", {"gap": 650}),
        ("schedule", {"pattern": "SUSI"}),
        ("unpacked", {"packing": 8}),
        ("nops", {"nop": 3}),
    ]:
        for off in [1] if label == "late" else range(len(kw.get("pattern", "SUSSIS"))):
            v = service(offset=off, **kw)
            if v["reason"]:
                break
        assert v["reason"], label
        r[label] = v
    r["projected"] = {
        f"{g}.{lane}": projected(lane, g, period)
        for g in (540, 570)
        for lane, period in zip("SUI", (960, 5100, 5340), strict=False)
    }
    r["baseline"] = service(slots=360000, gap=570)
    assert not r["baseline"]["reason"]
    r["legal_nops"] = service(slots=10000, nop=24)
    assert not r["legal_nops"]["reason"]
    r["separate"] = {
        "spi_commands_per_s": 125000,
        "available_per_s": 60000000 / 540,
        "deficit_per_s": 125000 - 60000000 / 540,
    }
    return r


def projected(lane, gap, spacing):
    """Exhaust the synchronous-period projection for one pair at a fixed gap.

    State merges only when schedule position, demand phase, both queue
    occupancies, usable credit and the three outstanding reports agree.
    No substitutions. Demand and response traffic are paired in this proof.
    """
    assert spacing > gap
    empty = ((-1, 0),) * 3
    work = [
        (slot, dt, 4, 0, 0, empty) for slot in range(6) for dt in range(1, spacing + 1)
    ]
    seen = set()
    while work:
        node = work.pop()
        if node in seen:
            continue
        seen.add(node)
        slot, dt, tx, rx, credit, pipe = node
        (reported, _), *pending = pipe
        if reported >= 0:
            credit = reported - sum(sent for _, sent in pending)
        assert 0 <= credit <= 4 - tx, node
        if dt <= gap:
            assert tx and rx < 4, node
            if dt < gap:
                tx -= 1
                rx += 1
        selected = "SUSSIS"[slot] == lane
        send = int(selected and credit > 0)
        tx += send
        credit -= send
        rx -= int(selected and rx > 0)
        if dt == gap:
            tx -= 1
            rx += 1
        pending.append((4 - tx if selected else -1, send))
        work.append(
            (
                (slot + 1) % 6,
                (dt - gap - 1) % spacing + 1,
                tx,
                rx,
                credit,
                tuple(pending),
            )
        )
    return {"states": len(seen), "transitions": len(seen), "initial": spacing * 6}
