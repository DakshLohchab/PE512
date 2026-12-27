"""Run with Python 3.11+ from PE512 repository root. Stdlib only."""
from pathlib import Path
from itertools import product
from copy import deepcopy
import csv
import sys

sys.path.insert(0, str(Path.cwd()))
from pe512.spec import xfer
from tests.test_core import fixture, simultaneous

def as_words(words):
    return " ".join(f"{w:04X}" for w in words)

def generate():
    # Host writes TX0 and polls RX2. Either lane can issue its own action.
    for reverse in (False,True):
        for pull,push in product(range(2),repeat=2):
            src={0:"PULL" if pull else "NOP",2:"PUSH" if push else "NOP"}
            c0=fixture(src,reverse=reverse)
            c0.step()  # E1 after RUN. The next edge is the first even-lane slot.
            for t,r,offer,poll in product(range(5),range(5),range(2),range(2)):
                c=deepcopy(c0)
                tx=list(range(0x1101,0x1101+t))
                rx=list(range(0x2201,0x2201+r))
                q0,q2=c.lanes[0],c.lanes[2]
                q0.tx.extend(tx)
                q2.rx.extend(rx)
                q2.isr=0x5AC3
                tag=4
                word=0xBEEF if offer else 0
                request=xfer(tag,0,2,word if offer else None,bool(poll))
                reply=simultaneous(c,request)
                # Independent queue equations, all grants use pre-edge counts.
                a,b,u,v=map(int,(offer and t<4, poll and r>0, pull and t>0, push and r<4))
                after_t=tx[u:]+([word] if a else [])
                after_r=rx[b:]+([0x5AC3] if v else [])
                ret=rx[0] if b else 0
                osr=tx[0] if u else 0
                free=4-len(after_t)
                expected=(tag<<24)|(a<<23)|(b<<22)|(free<<19)|ret
                assert list(q0.tx)==after_t and list(q2.rx)==after_r
                assert reply==expected and c.error==0 and q0.osr==osr
                assert q0.blocked==(pull and not u) and q2.blocked==(push and not v)
                assert q2.isr==(0 if v else 0x5AC3)
                yield dict(tx_before=t,rx_before=r,host_offer=offer,host_poll=poll,
                    lane0_pull=pull,lane2_push=push,tx_initial_hex=as_words(tx),
                    rx_initial_hex=as_words(rx),request_hex=f"{request:08X}",
                    tx_accepted=a,rx_valid=b,pull_accepted=u,push_accepted=v,
                    tx_after=len(after_t),rx_after=len(after_r),tx_free_after=free,
                    osr0_after_hex=f"{osr:04X}",rx_return_hex=f"{ret:04X}",
                    tx_final_hex=as_words(after_t),rx_final_hex=as_words(after_r),
                    expected_reply_hex=f"{expected:08X}")

if __name__=="__main__":
    if not __debug__: raise RuntimeError("Assertions must be enabled")
    rows=list(generate())
    assert len(rows)==800 and rows[:400]==rows[400:]
    with Path("fifo_xfer.csv").open("w",encoding="utf-8",newline="") as out:
        w=csv.DictWriter(out,fieldnames=["case"]+list(rows[0]))
        w.writeheader()
        for i,row in enumerate(rows[:400],1): w.writerow(dict(case=i,**row))
    print("PASS: 400 distinct simultaneous-edge cases, repeated in reverse bank order.")
