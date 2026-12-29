"""From repo root run python path/to/lane_cases.py > lane.csv with assertions on."""
import csv
import hashlib
import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
from pe512.spec import PAD, Cmd, frame, xfer
from tests.test_core import fixture, simultaneous

if not __debug__:
    raise RuntimeError("enable assertions")

rows = []
state = "enabled pc x y osr isr frac count delay age blocked done fault".split()


def case(name, prog, edges, div=256, limit=0, rise=999999, owner=1,
         tx=(), rx=(), actions=None, jp=999999):
    c = fixture({0: prog + [PAD]*(128-len(prog))},
                {16: div, 17: 10, 18: limit, 4: owner})
    c.lanes[0].tx.extend(tx)
    c.lanes[0].rx.extend(rx)
    for e in range(1, edges+1):
        l = c.lanes[0]
        tag = c.banks[0].returned
        valid = int(bool(tag and tag[0] == 0))
        w = tag[2] if valid else PAD
        if valid:
            assert tag[1] == l.pc
        act = (actions or {}).get(e, "step")
        if act in ("halt", "run", "offer", "poll"):
            s = 4  # simultaneous() injects synchronized CS rising
        else:
            s = c.s2
        pins = ((s >> 3) & 31) | ((s >> 8) << 10)
        row = dict(case=name, edge=e, action=act, div=div, limit=limit,
                   tag_valid=valid, pc_before=l.pc, word=w,
                   direct_bit=(pins >> (w & 31)) & 1, jp_bit=(pins >> 10) & 1,
                   owner_ok=int((w & 31) == 5 and owner == 1),
                   tx_available=int(bool(l.tx)), tx_head=l.tx[0] if l.tx else 0,
                   rx_room=int(len(l.rx)<4), isr_before=l.isr)
        if act in ("halt", "run"):
            req = frame(Cmd.HALT) if act == "halt" else frame(Cmd.RUN, data=1)
            assert simultaneous(c, req) >> 28 == 0
        elif act in ("offer", "poll"):
            req = xfer(0, 0, 3, 0x8001) if act == "offer" else xfer(0, 3, 0, 0)
            assert simultaneous(c, req) >> 28 == 0
        else:
            c.step(ui_in=4 | (8 if e >= rise else 0), uio_in=int(e >= jp),
                   rst_n=act != "reset", ena=act != "disable")
        l = c.lanes[0]
        for k in ("slot", "tick", "attempt", "commit"):
            row[k] = getattr(c,k) & 1
        row["timeout_evt"] = int(any(t[:2] == ("timeout",0) for t in c.events))
        row.update({k:int(getattr(l,k)) for k in state})
        rows.append(row)


case("fraction", [0x1000], 18, div=0x180)
case("carry", [0x1000], 1026, div=0xffff)
case("delay", [0x6f5a, 0x71ab, 1], 42)
case("last_match", [0x5780, 1], 26, limit=3, rise=4)
case("timeout", [0x5780, 1], 10, limit=3)
case("timeout_one", [0x5080], 6, limit=1)
case("unlimited", [0x5080, 1], 18, rise=10)
case("slow_wait", [0x5080], 48, div=0x0a00, limit=3)
case("empty", [0xb000, 0xd083, PAD, 0x9005, 1], 16, actions={2:"offer"})
case("full", [0, 0xa020, 0xc000, 1], 12, rise=1, rx=(4,5,6,7), actions={6:"poll"})
case("shift", [0xb000, 0xa020, 0xc000, 0x9025, 1], 14, rise=1, tx=(0x8001,))
case("denied", [0xb000, 0x9005], 10, owner=0, tx=(0x8001,))
case("illegal", [PAD], 6)
case("explicit", [2], 6)
case("halt_run", [0x6012, 0x5080, 1], 18, limit=4, actions={6:"halt",8:"run"})
case("reset", [0x6faa, 1], 8, actions={4:"reset"})
case("disable", [0x5080], 8, limit=3, actions={6:"disable"})
case("jump", [0x107f]+[PAD]*126+[0], 8)
case("jp", [0, 0x4083, PAD, 1], 10, jp=1)
case("blocked_count", [0xb000,1], 18, div=0x280, actions={4:"offer"})

bykey = {(r["case"],r["edge"]):r for r in rows}
assert len(bykey) == len(rows)
def at(name,e):
    return bykey[name,e]
def events(name,k):
    return [r["edge"] for r in rows if r["case"]==name and r[k]]
assert events("fraction","tick") == [2,4,8,10,14,16]
assert events("carry","tick") == [2,512,1024] and at("carry",512)["count"] == 255
assert events("delay","commit") == [2,34,38]
assert events("last_match","commit") == [6,22]
assert events("timeout","timeout_evt") == [6]
assert events("slow_wait","timeout_evt") == [42]
assert at("empty",2)["blocked"] and at("empty",4)["osr"] == 0x8001
assert at("full",6)["blocked"] and at("full",6)["isr"] == 1
assert at("full",8)["commit"] and at("full",8)["isr"] == 0
assert at("shift",4)["isr"] == 1 and at("shift",8)["osr"] == 2
assert at("denied",4)["fault"] and at("denied",4)["osr"] == 0x8001
assert at("halt_run",6)["x"] == 18 and at("halt_run",8)["x"] == 0
assert at("jump",4)["pc"] == 0 and at("jp",6)["done"]
assert at("blocked_count",4)["blocked"] and at("blocked_count",6)["commit"]
buf = io.StringIO()
wr = csv.DictWriter(buf, fieldnames=list(rows[0]), lineterminator="\n")
wr.writeheader()
wr.writerows(rows)
data=buf.getvalue().encode("ascii")
print(len(rows), "rows", hashlib.sha256(data).hexdigest(), file=sys.stderr)
sys.stdout.buffer.write(data)
