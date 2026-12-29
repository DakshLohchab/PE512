"""Run in the PE512 root using the project Python. Emit ASCII CSV on stdout."""
import csv
import hashlib
import io
from pathlib import Path
import sys

sys.path.insert(0, str(Path.cwd()))
from pe512.asm import firmware
from pe512.spec import base, Cmd, frame
from tests.test_core import fixture, simultaneous

if not __debug__:
    raise RuntimeError("Assertions required")

# raw rise edge (0 = never), HALT edge (0 = none), even DIV, odd DIV, WAIT_MAX
cases = [
    (0, 0, 256, 256, 3), (5, 0, 256, 256, 3),
    (6, 0, 256, 256, 3), (4, 0, 256, 256, 3),
    (0, 7, 256, 256, 3), (0, 10, 256, 256, 3),
    (0, 0, 384, 512, 3), (0, 0, 256, 256, 0),
    (0, 0, 256, 256, 1),
]


def run(reverse):
    rows = []
    for bank in range(2):
        lo = 2*bank
        hi = lo+1
        for case, (rise, halt, de, do, limit) in enumerate(cases):
            c = fixture({lo:firmware("phase0").image, hi:"WAIT 0 1\nDONE"},
                        {4:lo+1, base(lo):de, base(hi):do, base(hi)+2:limit},
                        reverse=reverse)
            changes = []
            for edge in range(1,20):
                raw = int(bool(rise and edge >= rise))
                stop = int(edge == halt)
                b = c.banks[bank]
                addr = 128*(b.prime[0] & 1)+b.prime[1] if c.running and not stop else -1
                tag = b.returned if c.running and not stop else None
                old = c.fixed & 1
                sample = (c.s2 >> 3) & 1
                if stop:
                    assert simultaneous(c,frame(Cmd.HALT)) >> 28 == 0
                else:
                    c.step(4 | (raw << 3))
                a, d = c.lanes[lo:hi+1]
                if (c.fixed & 1) != old:
                    changes.append(edge)
                r = dict(bank=bank,case=case,edge=edge,raw=raw,halt=stop,
                         div_even=de,div_odd=do,limit=limit,sample=sample,
                         mem_addr=addr,tag_lane=tag[0] if tag else -1,
                         tag_pc=tag[1] if tag else -1,word=tag[2] if tag else -1)
                for k in ("slot","tick","attempt","commit"):
                    r[k] = (getattr(c,k) >> lo) & 3
                r.update(tx=c.fixed&1,error=c.error)
                for k, lane in (("even",a),("odd",d)):
                    for field in ("pc","frac","count","delay","age","enabled",
                                  "blocked","done","fault"):
                        r[k+"_"+field] = int(getattr(lane,field))
                rows.append(r)
                if edge == 7 and case in (0,1,2,3):
                    win = case in (1,3)
                    assert c.error == (0 if win else 0x440 << hi)
                    assert (d.pc,d.age,d.fault,d.blocked) == (int(win),0,not win,False)
                if stop:
                    assert not (a.enabled or d.enabled or c.slot or c.commit or c.fixed)
            if case in (0,1,2,3,7,8):
                assert changes == [2,6,10,14,18]
            if case == 4:
                assert not c.error
            if case == 5:
                assert changes == [2,6] and c.error == 0x440 << hi
    return rows


rows = run(False)
assert len(rows) == 342 and rows == run(True)
buf = io.StringIO()
out = csv.DictWriter(buf, fieldnames=list(rows[0]), lineterminator="\n")
out.writeheader()
out.writerows(rows)
data = buf.getvalue().encode("ascii")
print(len(rows),hashlib.sha256(data).hexdigest(),file=sys.stderr)
sys.stdout.buffer.write(data)
