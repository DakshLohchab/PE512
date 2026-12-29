"""Run in PE512 root. stdout is CSV. Optional path argument receives stimulus only."""
import csv
import hashlib
import io
from pathlib import Path
import sys

sys.path.insert(0, str(Path.cwd()))
from tests.test_core import fixture, simultaneous
from pe512.spec import PAD, Cmd, frame, base

if not __debug__:
    raise RuntimeError("enable Python assertions")

# Owners below are zero-based lane indices. An absent pin is unassigned.
def pin(p, mode):
    return 0x8000 + 32*mode + p

def make_cases():
    cases = []
    def add(name, programs, owners, mask=15, idle=0, od=0, limits=(0,)*4,
            div=(256,)*4, jp=(0,)*4, tx=None, halt=0, raw=lambda e:(0,0)):
        own = sum((i+1) << (3*(p-5)) for p,i in owners.items())
        cfg = {2:od,3:idle,4:own&32767,5:(own>>15)&32767,6:own>>30}
        for i in range(4):
            cfg.update({base(i):div[i],base(i)+1:jp[i],base(i)+2:limits[i]})
        images = [p+[PAD]*(128-len(p)) for p in programs]
        assert all(len(p)==128 for p in images)
        cases.append((name,images,mask,cfg,own,tx or {},halt,raw))
    fixed = {5:0,6:1,7:2,8:3}
    loops = [[pin(p,1),pin(p,0),0x1000] for p in fixed]
    for m in range(1,16):
        add(f"mask{m}",loops,fixed,mask=m)
    for i in range(4):
        j = i ^ 2
        progs = [[0x1000] for _ in range(4)]
        progs[i] = [pin(5+i,1),0xb000,0x9000+5+j]
        progs[j] = [0,0,pin(5+j,1),0x1003]
        add(f"denied{i}",progs,fixed,tx={i:0x8001})
    for p in range(10,18):
        q = 10 + (p-10+4)%8
        programs = [[pin(p,0),pin(p,1),pin(p,2),0x1000],
                    [0xa020+p,0x1000],
                    [pin(q,1),pin(q,0),pin(q,2),0x1000],
                    [0xa020+p,0x1000]]
        add(f"pad{p}",programs,{p:0,q:2},od=1<<(p-10),
            raw=lambda e,p=p:(0, (1<<(p-10)) if e>=6 else 0))
    for e0 in (4,5,6,99):
        add(f"stretch{e0}",[loops[0],[0x5080,1],loops[2],
            [0x508b,1]],fixed,limits=(0,3,0,3),od=2,
            raw=lambda e,e0=e0:(int(e>=e0),2*int(e>=e0)))
    add("release",[ [pin(5,0),pin(10,0),1],[0x1000],
                    [pin(7,1),pin(17,1),2],[0x1000]],
        {5:0,7:2,10:0,17:2},idle=1)
    add("halt",loops,fixed,idle=9,halt=6)
    add("mixed",loops,fixed,div=(256,384,512,257))
    add("unowned",[[pin(9,1)],[1],[pin(17,1)],[2]],{})
    add("samepin",[[pin(5,1)],[0x1000],[pin(5,0)],[0x1000]],{5:0})
    add("jp",[[0,0x4083,2,1] for _ in range(4)],{},
        jp=(0,4,10,17),raw=lambda e:(17,129))
    for p in range(5):
        add(f"input{p}",[[0xa020+p,0x1000] for _ in range(4)],{},
            raw=lambda e,p=p:(1<<p if 2<=e<=10 else 0,0))
    add("stop1",[[pin(10,0),2],[0x1000],[pin(17,0),pin(7,1),0x1002],
                 [0x1000]],{10:0,17:2,7:2},od=129)
    add("drive9",[[pin(9,1),pin(9,0),1],[pin(15,1),0x1001],
                  [pin(16,1),0x1001],[pin(17,1),0x1001]],
        {9:0,15:1,16:2,17:3},idle=16)
    return cases

def pack(xs,width):
    return sum(x<<(width*i) for i,x in enumerate(xs))

def run(reverse):
    rows,stim=[],[]
    for number,(name,images,mask,cfg,own,tx,halt,raw) in enumerate(make_cases()):
        c=fixture({i:images[i] for i in range(4) if mask>>i&1},cfg,reverse)
        for i,v in tx.items():
            c.lanes[i].tx.append(v)
        buses=[pack([cfg[base(i)+j] for i in range(4)],w)
               for j,w in enumerate((16,5,16))]
        stim.append([number,mask,own,cfg[2],cfg[3],*buses,sum(1<<i for i in tx),
                     pack([tx.get(i,0) for i in range(4)],16)])
        stim.extend([[p[a] for p in images] for a in range(128)])
        for e in range(1,25):
            fixed_in,uio=raw(e)
            # Apply a simple external line model before sampling this edge.
            uio=(uio & ~c.oe) | (c.out & c.oe)
            ui=4|(fixed_in<<3)
            stop=int(e==halt)
            stim.append([ui,uio,stop])
            if stop:
                assert ui==4 and uio==0 and c.s2==4
                assert simultaneous(c,frame(Cmd.HALT))>>28==0
            else:
                c.step(ui,uio)
            def events(kind):
                return sum(1<<v[1] for v in c.events if v[0]==kind)
            writes=sum(1<<v[1] for v in c.events if v[0]=="commit" and v[3]>>12 in (8,9))
            r=dict(case=number,edge=e,ui_in=ui,uio_in=uio,halt=stop,
                   slot=c.slot,tick=c.tick,attempt=c.attempt,commit=c.commit,
                   pin_write=writes,fault_evt=events("fault")|events("timeout"),
                   timeout_evt=events("timeout"),fixed=c.fixed,uio_out=c.out,
                   uio_oe=c.oe,error=c.error)
            for k in ("pc","osr","isr","age","blocked","done","fault"):
                for i,l in enumerate(c.lanes):
                    r[k+str(i)]=int(getattr(l,k))
            assert not (cfg[2] & c.out)
            rows.append(r)
    return rows,stim

rows,stim=run(False)
assert (rows,stim)==run(True)
names=[case[0] for case in make_cases()]
index={(names[r["case"]],r["edge"]):r for r in rows}
assert index["stop1",4]["uio_oe"]==128 and index["stop1",4]["fixed"]==4
assert index["drive9",4]["fixed"]==0 and index["drive9",6]["fixed"]==16
assert index["drive9",3]["uio_oe"]==224
assert index["mask15",2]["pin_write"]==5 and index["mask15",3]["pin_write"]==10
assert index["stretch5",7]["error"]==0 and index["stretch6",7]["error"]==(0x0880 | 0x2200)
assert index["samepin",2]["fixed"]==1 and index["samepin",2]["error"]==0x100
assert index["release",6]["fixed"]==1 and index["release",6]["uio_oe"]==0
assert index["halt",6]["fixed"]==9 and index["halt",6]["slot"]==0
for i in range(4):
    e=6+(i&1)
    r=index[f"denied{i}",e]
    assert r["osr"+str(i)]==0x8001 and r["fault_evt"]==1<<i
    assert r["fixed"]==1<<(i^2)
buf=io.StringIO()
writer=csv.DictWriter(buf,fieldnames=list(rows[0]),lineterminator="\n")
writer.writeheader()
writer.writerows(rows)
data=buf.getvalue().encode("ascii")
if len(sys.argv)>1:
    with open(sys.argv[1],"w",encoding="ascii") as f:
        for group in stim:
            print(*(format(x,"x") for x in group),file=f)
print(len(names),len(rows),len(rows[0]),hashlib.sha256(data).hexdigest(),file=sys.stderr)
sys.stdout.buffer.write(data)
