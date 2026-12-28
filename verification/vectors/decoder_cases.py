"""Independent PE-512 model vectors. Run as python -m verification.vectors.decoder_cases."""
from collections import Counter
from hashlib import sha256
from pe512.chip import Chip
from pe512.spec import VALID, base

class Probe(Chip):
    def _drive(self, p, mode):
        self.pin_event = (p, mode)
        super()._drive(p, mode)

def case(word, profile):
    c = Probe()
    c.pin_event = None
    l = c.lanes[0]
    l.enabled = True
    p = word & 31
    op = word >> 12
    b = base(0)
    l.pc = (127, 21, 62)[profile]
    l.x, l.y = ((1, 255), (0, 0), (7, 8))[profile]
    l.osr, l.isr = ((0x8000, 0x0041), (0x0001, 0x8100), (0xA55A, 0x4321))[profile]
    # JP uses input 10. Direct IN and WAIT use their encoded pin.
    c.cfg[b+1] = 10
    pins = (0, 0x3FFFF, 0x2AAAA)[profile]
    c.cfg[b+2] = 1 if profile == 2 else 0
    if 5 <= p <= 17 and profile != 2:
        c.owner[p] = 1
    if profile != 1:
        l.tx.append(0xBEEF)
    else:
        l.rx.extend([0, 1, 2, 3])
    inputs = dict(word=word, pc=l.pc, x=l.x, y=l.y, osr=l.osr, isr=l.isr,
                  direct_bit=(pins >> p) & 1, jp_bit=(pins >> 10) & 1,
                  owner_ok=int(profile != 2), tx_available=int(bool(l.tx)),
                  rx_room=int(len(l.rx) < 4), tx_head=0xBEEF if l.tx else 0,
                  timeout_if_miss=int(profile == 2))
    c._slot(0, l.pc, word, pins)
    assert c.attempt == 1
    assert sum(map(bool, (c.commit, l.blocked, l.fault))) == 1
    outputs = dict(legal=VALID[word], commit=int(bool(c.commit)), blocked=int(l.blocked),
                   fault=int(l.fault), done=int(l.done), timeout=(c.error >> 10) & 1,
                   pc_next=l.pc, x_next=l.x, y_next=l.y, osr_next=l.osr, isr_next=l.isr,
                   delay_next=l.delay, pull_req=int(bool(VALID[word]) and op == 11),
                   push_req=int(bool(VALID[word]) and op == 12),
                   pin_write=int(c.pin_event is not None))
    if c.pin_event is not None:
        outputs['pin_id'], outputs['pin_mode'] = c.pin_event
    if outputs['push_req']:
        outputs['push_data'] = inputs['isr']
        if c.commit:
            assert l.rx[-1] == inputs['isr']
    return inputs, outputs

def cases():
    for w, valid in enumerate(VALID):
        yield 0, *case(w, 0)
        if valid:
            yield 1, *case(w, 1)
            if w >> 12 in (5, 8, 9):
                yield 2, *case(w, 2)

if __name__ == "__main__":
    import json
    assert __debug__
    h = sha256()
    counts = Counter()
    for profile, stimulus, expected in cases():
        counts[profile] += 1
        for k in ("commit", "blocked", "fault", "timeout", "done", "pin_write"):
            counts[k] += expected[k]
        h.update((json.dumps([profile,stimulus,expected],sort_keys=True,separators=(",",":"))+"\n").encode("ascii"))
    print("legal",sum(VALID),"illegal",len(VALID)-sum(VALID))
    print("vectors",sum(counts[i] for i in range(3)),counts)
    print("digest",h.hexdigest())
