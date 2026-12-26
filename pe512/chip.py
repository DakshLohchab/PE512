"""One step is one 60 MHz rising edge. No protocol-specific lane behavior."""

from collections import deque
from dataclasses import dataclass, field
from typing import NamedTuple

from .spec import DEPTH, INPUTS, REGS, SIZE, VALID, Cmd, Status, base


class Pins(NamedTuple):
    uo_out: int
    uio_out: int
    uio_oe: int


@dataclass(slots=True)
class Lane:
    tx: deque = field(default_factory=deque)
    rx: deque = field(default_factory=deque)
    load: int = 0
    enabled: bool = False
    done: bool = False
    fault: bool = False
    blocked: bool = False
    pc: int = 0
    x: int = 0
    y: int = 0
    osr: int = 0
    isr: int = 0
    delay: int = 0
    frac: int = 0
    count: int = 0
    age: int = 0


class SRAM:
    def __init__(self):
        self.words = [None] * 256
        self.prime = None
        self.returned = None

    def invalidate(self):
        self.prime = self.returned = None

    def sample(self, lane, pc):
        self.returned = (
            lane,
            pc,
            self.words[pc if lane == -1 else (lane & 1) * SIZE + pc],
        )


class Chip:
    def __init__(self, *, reverse=False, debug=False):
        self.cycle = 0
        self.debug = debug
        self.order = (1, 0) if reverse else (0, 1)
        self.banks = (SRAM(), SRAM())
        self.events = []
        self.reset()

    def reset(self):
        for b in self.banks:
            b.invalidate()
        self.lanes = [Lane() for _ in range(4)]
        self.cfg = {a: r.reset for a, r in REGS.items()}
        self.owner = [0] * 18
        self.s1 = self.s2 = self.history = 4
        self.running = False
        self.fixed = self.out = self.oe = self.error = 0
        self.miso = self.reply = self.shift = self.length = 0
        self.active = False
        self.read_pending = None
        self.ready = True
        self.pins = Pins(2, 0, 0)
        self.phase = 0
        self.grant = None
        self.host_commit = None
        self.slot = self.tick = self.attempt = self.commit = 0

    def _stop(self, i):
        for pin in range(5, 18):
            if self.owner[pin] == i + 1:
                if pin < 10:
                    m = 1 << (pin - 5)
                    self.fixed = (self.fixed & ~m) | (self.cfg[3] & m)
                else:
                    self.oe &= ~(1 << (pin - 10))
                    self.out &= ~(1 << (pin - 10))

    def _fault(self, i, timeout=False):
        l = self.lanes[i]
        l.fault = True
        l.age = 0
        l.blocked = False
        self.error |= 1 << (6 + i)
        if timeout:
            self.error |= 1 << (10 + i)
        self._stop(i)
        if self.debug:
            self.events.append(("timeout" if timeout else "fault", i, l.pc))

    def _drive(self, p, mode):
        if p < 10:
            bit = 1 << (p - 5)
            self.fixed = (self.fixed & ~bit) | (bit if mode else 0)
        else:
            bit = 1 << (p - 10)
            od = self.cfg[2] & bit
            self.out = (self.out & ~bit) | (bit if mode == 1 and not od else 0)
            self.oe = (self.oe & ~bit) | (
                bit if mode == 0 or (mode == 1 and not od) else 0
            )

    def _slot(self, i, pc, w, inputs):
        l = self.lanes[i]
        bit = 1 << i
        self.slot |= bit
        if not l.enabled or l.done or l.fault:
            return
        if l.count:
            l.count -= 1
            return
        self.tick |= bit
        b = base(i)
        s = l.frac + self.cfg[b]
        l.frac = s & 255
        l.count = (s >> 8) - 1
        if l.delay:
            l.delay -= 1
            return
        self.attempt |= bit
        if self.debug:
            self.events.append(("attempt", i, pc, w))
        if w is None or not VALID[w]:
            self._fault(i)
            return
        op = w >> 12
        u = w & 255
        p = u & 31
        nxt = (pc + 1) & 127
        if op == 0:
            if u == 2:
                self._fault(i)
                return
            if u == 1:
                l.done = True
                self._stop(i)
        elif op == 1:
            nxt = u
        elif op == 2 and l.x:
            l.x -= 1
            nxt = u
        elif op == 3 and l.y:
            l.y -= 1
            nxt = u
        elif op in (4, 13):
            v = inputs >> self.cfg[b + 1] if op == 4 else l.osr
            if (v & 1) == u >> 7:
                nxt = u & 127
        elif op == 5:
            if ((inputs >> p) & 1) != u >> 7:
                l.blocked = True
                limit = self.cfg[b + 2]
                if limit:
                    l.age += 1
                    if l.age >= limit:
                        self._fault(i, True)
                return
            l.age = 0
        elif op == 6:
            l.x = u
        elif op == 7:
            l.y = u
        elif op in (8, 9):
            if self.owner[p] != i + 1:
                self._fault(i)
                return
            if op == 8:
                self._drive(p, u >> 5)
            elif u & 32:
                self._drive(p, l.osr >> 15)
                l.osr = (l.osr << 1) & 65535
            else:
                self._drive(p, l.osr & 1)
                l.osr >>= 1
        elif op == 10:
            sample = (inputs >> p) & 1
            l.isr = (
                ((l.isr << 1) & 65535) | sample
                if u & 32
                else (l.isr >> 1) | (sample << 15)
            )
        elif op == 11:
            if not l.tx:
                l.blocked = True
                return
            l.osr = l.tx.popleft()
        elif op == 12:
            if len(l.rx) == DEPTH:
                l.blocked = True
                return
            l.rx.append(l.isr)
            l.isr = 0
        elif op == 14:
            l.osr >>= 1
        l.pc = nxt
        l.blocked = False
        l.delay = (w >> 8) & 15
        self.commit |= bit
        if self.debug:
            self.events.append(("commit", i, pc, w))

    def _read(self, a):
        if a == 0:
            return 2 if self.running else 1
        if a == 1:
            return self.error
        if a < 16 or a % 8 < 3:
            return self.cfg[a]
        l = self.lanes[(a - 16) // 8]
        return (
            (l.load == SIZE)
            | l.enabled << 1
            | l.done << 2
            | l.fault << 3
            | l.blocked << 4,
            len(l.tx) | len(l.rx) << 4,
            l.load,
            l.pc,
            l.age,
        )[a % 8 - 3]

    def _config(self, a, d):
        if not REGS[a].mask or d & ~REGS[a].mask:
            return False
        if a >= 16:
            if a % 8 == 0 and d < 256:
                return False
            if a % 8 == 1 and d not in INPUTS:
                return False
        if 4 <= a <= 6:
            start = 5 + (a - 4) * 5
            owners = [(d >> (3 * j)) & 7 for j in range(min(5, 18 - start))]
            if max(owners) > 4:
                return False
            self.owner[start : start + len(owners)] = owners
        if a == 3:
            self.fixed = d
        self.cfg[a] = d
        return True

    def _respond(self, status, echo=0, data=0):
        if status:
            self.error |= 1 << (14 if status == 7 else status - 1)
        self.reply = status << 28 | echo | data

    def _request(self, w):
        # Decide grants from old queue heads and counts. Apply them after both slots.
        cmd = w >> 28
        echo = w & 0x0FFF0000
        a = w >> 16 & 255
        d = w & 65535
        bad = Status.FIELD
        if cmd == Cmd.XFER:
            t, r = (a >> 4) & 3, (a >> 2) & 3
            if a & 3 or (not a & 128 and d):
                self._respond(bad, echo & 0xF000000)
                return
            self.grant = (
                t,
                r,
                d,
                bool(a & 128 and len(self.lanes[t].tx) < DEPTH),
                bool(a & 64 and self.lanes[r].rx),
                echo & 0xF000000,
                cmd,
            )
            return
        if cmd in (Cmd.TX, Cmd.RX):
            if a >= 4 or (cmd == Cmd.RX and d):
                self._respond(bad, echo)
            elif cmd == Cmd.TX and len(self.lanes[a].tx) == DEPTH:
                self._respond(Status.FULL, echo)
            elif cmd == Cmd.RX and not self.lanes[a].rx:
                self._respond(Status.EMPTY, echo)
            else:
                self.grant = (a, a, d, cmd == Cmd.TX, cmd == Cmd.RX, echo, cmd)
            return
        if (
            cmd in (Cmd.WA, Cmd.WB, Cmd.RA, Cmd.RB, Cmd.WCFG, Cmd.RUN, Cmd.FLUSH)
            and self.running
        ):
            self._respond(Status.STATE, echo)
            return
        status = data = 0
        if cmd in (Cmd.WA, Cmd.WB):
            j = int(cmd == Cmd.WB)
            l = self.lanes[2 * j + (a >> 7)]
            if a % 128 and a % 128 != l.load:
                status = bad
            else:
                self.banks[j].words[a] = d
                l.load = a % 128 + 1
        elif cmd in (Cmd.RA, Cmd.RB):
            if d:
                status = bad
            else:
                bank = self.banks[int(cmd == Cmd.RB)]
                bank.sample(-1, a)
                self.read_pending = (bank, echo)
                return
        elif cmd in (Cmd.WCFG, Cmd.RCFG):
            if a not in REGS:
                status = bad
            elif cmd == Cmd.WCFG:
                if not self._config(a, d):
                    status = bad
            elif d:
                status = bad
            else:
                data = self._read(a)
        elif a:
            status = bad
        elif cmd in (Cmd.RUN, Cmd.FLUSH):
            if not 1 <= d <= 15:
                status = bad
            elif cmd == Cmd.FLUSH:
                for i, l in enumerate(self.lanes):
                    if d >> i & 1:
                        l.tx.clear()
                        l.rx.clear()
            elif any(d >> i & 1 and l.load != SIZE for i, l in enumerate(self.lanes)):
                status = Status.PARTIAL
            else:
                self.lanes = [
                    Lane(l.tx, l.rx, l.load, bool(d >> i & 1))
                    for i, l in enumerate(self.lanes)
                ]
                self.running = True
                self.fixed = self.cfg[3]
                self.out = self.oe = 0
                self.phase = 0
                for j, bank in enumerate(self.banks):
                    bank.prime = (j * 2, 0)
        elif cmd == Cmd.HALT and not d:
            self.running = False
            self.fixed = self.cfg[3]
            self.oe = self.out = 0
            for l in self.lanes:
                l.enabled = l.blocked = False
                l.age = 0
            for bank in self.banks:
                bank.invalidate()
        elif cmd == Cmd.CLEAR and d < 32768:
            self.error &= ~d
        elif cmd != Cmd.NOP or d:
            status = bad
        self._respond(status, echo, data)

    def _merge(self):
        t, r, d, tx, rx, echo, cmd = self.grant
        if tx:
            self.lanes[t].tx.append(d)
        value = self.lanes[r].rx.popleft() if rx else 0
        if cmd == Cmd.XFER:
            echo |= tx << 23 | rx << 22 | (DEPTH - len(self.lanes[t].tx)) << 19
        self._respond(0, echo, value)

    def _host(self, s, delta):
        if self.read_pending:
            bank, echo = self.read_pending
            _, _, data = bank.returned
            self._respond(Status.INTERNAL if data is None else 0, echo, data or 0)
            bank.returned = self.read_pending = None
        if delta & 4:
            if not s & 4:
                self.active = True
                self.length = self.shift = 0
                self.miso = self.reply >> 31
            elif self.active:
                self.active = False
                self.miso = 0
                self.host_commit = self.shift if self.length == 32 else -1
                if self.length != 32:
                    self._respond(Status.FRAME)
                else:
                    self._request(self.shift)
        elif self.active and delta & 1:
            if s & 1:
                self.length = min(33, self.length + 1)
                self.shift = ((self.shift << 1) | (s >> 1 & 1)) & 0xFFFFFFFF
            elif self.length < 32:
                self.miso = (self.reply >> (31 - self.length)) & 1
        self.ready = bool(s & 4 and not self.active and not self.read_pending)

    def step(self, ui_in=4, uio_in=0, rst_n=True, ena=True):
        """Sample raw bytes and return immutable pins. Events valid until next call."""
        self.cycle += 1
        self.events.clear()
        if not rst_n or not ena:
            self.reset()
            return self.pins
        s = self.s2
        delta = (self.history ^ s) & 7
        self.history = s
        self.s2 = self.s1
        self.s1 = (ui_in & 255) | ((uio_in & 255) << 8)
        self.grant = self.host_commit = None
        self.slot = self.tick = self.attempt = self.commit = 0
        was_running = self.running
        if delta or self.read_pending:
            self._host(s, delta)
        if was_running and self.running:
            inputs = ((s >> 3) & 31) | ((s >> 8) << 10)
            for j in self.order:
                bank = self.banks[j]
                tag = bank.returned
                bank.sample(*bank.prime)
                if tag:
                    self._slot(*tag, inputs)
                lane = 2 * j + 1 - self.phase
                bank.prime = (lane, self.lanes[lane].pc)
            self.phase ^= 1
        if self.grant:
            self._merge()
        a, b, c, d = self.lanes
        irq = bool(
            self.error
            or a.rx
            or b.rx
            or c.rx
            or d.rx
            or a.done
            or b.done
            or c.done
            or d.done
        )
        uo = self.fixed << 3 | irq << 2 | self.ready << 1 | self.miso
        old = self.pins
        if old.uo_out != uo or old.uio_out != self.out or old.uio_oe != self.oe:
            self.pins = Pins(uo, self.out, self.oe)
        return self.pins
