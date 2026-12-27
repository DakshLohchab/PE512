"""External management master. All communication uses raw pins."""

from random import Random

from .spec import DEPTH, HZ, Cmd, Status, frame, xfer


class StreamError(RuntimeError):
    pass


class TimingError(RuntimeError):
    pass


class Bus:
    """Time in 1/120 MHz units. Drive before sampling on ties."""

    def __init__(self, chip, world=None, observer=None):
        self.chip = chip
        self.world = world
        self.observe = observer
        self.q = 2 * chip.cycle
        self.ui = 4
        self.pins = chip.pins
        self.last_rise = None
        self.commits = []
        self.last_start = None
        self.tag = 0
        self.pending = 0
        self.frames = 0
        self.half = 60
        self.credit = 0

    def advance(self, to):
        if to < self.q:
            raise TimingError((self.q, to))
        chip = self.chip
        pins = self.pins
        ui = self.ui
        while chip.cycle < to // 2:
            if self.world:
                inputs, uio = self.world.inputs(2 * chip.cycle + 2, pins)
                pins = chip.step(ui | inputs, uio)
                self.world.after(2 * chip.cycle, pins)
            else:
                pins = chip.step(ui)
            if chip.host_commit is not None:
                self.commits.append(chip.cycle)
            if self.observe:
                self.observe(chip, pins, self)
        self.q = to
        self.pins = pins

    def drive(self, t, v):
        self.advance(t - 1)
        self.ui = v
        self.advance(t)

    def raw(self, w, *, bits=32, start=None):
        if start is None:
            start = self.q + 18
        if self.last_rise is not None and start - self.last_rise < 16:
            raise TimingError("CS recovery")
        self.advance(start - 1)
        if not self.pins.uo_out & 2:
            raise TimingError("READY deadline")
        self.last_start = start
        self.frames += 1
        self.drive(start, 0)
        value = 0
        t = start + 16
        for j in reversed(range(bits)):
            m = ((w >> j) & 1) << 1
            self.drive(t - 3, m)
            value = (value << 1) | (self.pins.uo_out & 1)
            self.drive(t, m | 1)
            self.drive(t + self.half, m)
            t += 2 * self.half
        self.last_rise = t - self.half + 16
        self.drive(self.last_rise, 4)
        self.advance(self.last_rise + 8)
        return value

    def exchange(self, w, **kw):
        prev = self.raw(w, **kw)
        if prev != self.pending:
            raise StreamError(
                f"frame {self.frames}: got {prev:08X}, expected {self.pending:08X}"
            )

    def issue(self, c, a=0, d=0, value=0, status=0):
        self.tag = (self.tag + 1) & 15
        self.exchange(frame(c, self.tag, a, d))
        self.pending = frame(status, self.tag, a, value)

    def flush(self):
        self.exchange(0)
        self.pending = 0

    def read(self, c, a=0):
        self.tag = (self.tag + 1) & 15
        self.exchange(frame(c, self.tag, a))
        reply = self.raw(0)
        self.pending = 0
        if reply >> 16 != self.tag << 8 | a:
            raise StreamError(hex(reply))
        return reply & 65535

    def transfer(self, t, r, word=None, poll=True, attempts=1):
        """Halted or running, bounded retries only for a direction still pending."""
        received = None
        for _ in range(attempts):
            self.tag = (self.tag + 1) & 15
            self.exchange(xfer(self.tag, t, r, word, poll))
            reply = self.raw(0)
            self.pending = 0
            if reply >> 24 != self.tag or reply & 0x70000:
                raise StreamError("invalid transfer reply")
            if reply & 0x800000:
                if word is None:
                    raise StreamError("unsolicited acceptance")
                word = None
            if reply & 0x400000:
                if not poll:
                    raise StreamError("unsolicited RX")
                received = reply & 65535
                poll = False
            if word is None and not poll:
                break
        return word is None, received

    def boot(self, programs, cfg, prefill, *, partial=True):
        """Boot from reset with checked, pipelined writes and readback."""
        self.pending = 0
        self.pins = self.chip.step(rst_n=False)
        self.q += 2
        self.half = 60
        if partial:
            self.issue(Cmd.WA, 0, 0)
            self.issue(Cmd.RUN, d=1, status=Status.PARTIAL)
            self.issue(Cmd.RCFG, 1, value=32)
            self.issue(Cmd.CLEAR, d=32)
        counts = [0, 0]
        for rd in (False, True):
            for i, prog in enumerate(programs):
                for pc, w in enumerate(prog.image):
                    a = i % 2 * 128 + pc
                    if rd:
                        self.issue(Cmd.RA if i < 2 else Cmd.RB, a, value=w)
                    else:
                        self.issue(Cmd.WA if i < 2 else Cmd.WB, a, w)
                    counts[rd] += 1
        for a, d in cfg.items():
            self.issue(Cmd.WCFG, a, d)
            self.issue(Cmd.RCFG, a, value=d)
        for i, values in prefill.items():
            for d in values:
                self.issue(Cmd.TX, i, d)
        self.issue(Cmd.RCFG, 1, value=0)
        self.flush()
        # Every pipelined reply has now been checked, including the last read.
        self.words_written, self.words_compared = counts
        self.half = 15


SCHEDULE = "SUSSIS"
PAIRS = {"S": (2, 2), "U": (0, 1), "I": (3, 3)}


class Scheduler:
    """An absolute frame index binds reports to a single outstanding reservation."""

    def __init__(self, sources, previous=0):
        self.sources = sources
        self.initial = previous
        self.next = [4, 0, 4, 4]
        self.rx = [[] for _ in range(4)]
        self.free = [0] * 4
        self.sent = {}
        self.received = -2
        self.stopped = False
        self.last_nop = -24
        self.last_built = -1

    def fail(self, msg):
        self.stopped = True
        raise StreamError(msg)

    def build(self, n, nop=False):
        if (
            self.stopped
            or n != self.last_built + 1
            or (n >= 3 and self.received != n - 3)
        ):
            self.fail("reservation sequence")
        self.last_built = n
        t, r = PAIRS[SCHEDULE[n % 6]]
        if nop:
            if n - self.last_nop < 24:
                self.fail("substitution spacing")
            self.last_nop = n
            req = frame(0, n % 16)
            self.sent[n] = None
            return req
        word = None
        if self.free[t] and self.next[t] < len(self.sources[t]):
            word = self.sources[t][self.next[t]]
            self.next[t] += 1
            self.free[t] -= 1
        self.sent[n] = (t, r, word is not None)
        return xfer(n % 16, t, r, word)

    def receive(self, n, reply):
        if self.stopped or n != self.received + 1:
            self.fail("stale report")
        if n == -1:
            if reply != self.initial:
                self.fail("missing RUN reply")
        else:
            if reply >> 24 != n % 16:
                self.fail(f"status or tag mismatch {n} {reply:08X}")
            if n not in self.sent:
                self.fail("report without reservation")
            s = self.sent.pop(n)
            if not s:
                if reply & 0xFFFFFF:
                    self.fail("bad NOP")
            else:
                t, r, valid = s
                if bool(reply & 0x800000) != valid:
                    self.fail("unexpected TX result")
                if reply & 0x70000 or not reply & 0x400000 and reply & 65535:
                    self.fail("invalid XFER reply")
                if reply & 0x400000:
                    self.rx[r].append(reply & 65535)
                reported = reply >> 19 & 7
                reserved = sum(
                    bool(v and v[0] == t and v[2])
                    for k, v in self.sent.items()
                    if n < k <= n + 2
                )
                if not reserved <= reported <= DEPTH:
                    self.fail("credit inconsistency")
                self.free[t] = reported - reserved
        self.received = n

    def resynchronize(self, bus, programs, cfg, sources):
        """Start a new epoch. Never blindly replay a partially granted old frame."""
        if not self.stopped:
            raise StreamError("stream is still live")
        bus.pending = 0
        bus.world = None
        bus.observe = None
        bus.boot(programs, cfg, {i: sources[i][:4] for i in (0, 2, 3)})
        bus.issue(Cmd.RUN, d=15)
        return Scheduler(sources, bus.pending)

    def run(self, bus, ms, gap=540, seed=512, nops=()):
        rng = Random(seed)
        start = bus.last_start
        elapsed = 0
        # Predict synchronized CS from the external waveform, independent of device state.
        self.e0 = (bus.last_rise + 1) // 2 + 2
        self.gaps = []
        current = self.build(0, 0 in nops)
        n = 0
        while True:
            g = rng.randint(540, 570) if gap == "vary" else gap
            start += 2 * g
            # Reserve n+1 before shifting in report n-1. No same-frame credit use.
            elapsed += g
            end = elapsed >= ms * (HZ // 1000)
            if not end:
                following = self.build(n + 1, n + 1 in nops)
            bus.credit = sum(x << (3 * i) for i, x in enumerate(self.free))
            reply = bus.raw(current, start=start)
            self.gaps.append(bus.commits[-1] - bus.commits[-2])
            if self.gaps[-1] != g or not 0 < g <= 570:
                self.stopped = True
                raise TimingError(f"commit gap {self.gaps[-1]}")
            self.receive(n - 1, reply)
            if end:
                break
            current = following
            n += 1
        self.frames = n + 1
        self.last = self.e0 + elapsed
        # HALT shifts final stream report. A trailing NOP acknowledges HALT.
        if bus.world:
            bus.world.bus.cutoff = 2 * (self.last + 540)
        self.receive(n, bus.raw(frame(Cmd.HALT, 15), start=start + 1080))
        self.halt = bus.commits[-1]
        if bus.raw(0) != frame(0, 15):
            self.fail("HALT response")
        bus.pending = 0
        if self.sent:
            self.fail("pending reports")
