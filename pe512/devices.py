"""External devices and passive decoders. All times here are 120 MHz quanta."""

from .spec import QHZ


def resolve(out, oe, low=0, high=0, pull=0):
    zeros = (oe & ~out) | low
    ones = (oe & out) | high
    if zeros & ones:
        raise ValueError(f"contention: {zeros & ones:02x}")
    return (ones | pull) & ~zeros & 255, ~(zeros | ones | pull) & 255


class UARTSource:
    def __init__(self, data=(), start=100, baud=115200, bad=()):
        self.edges = []
        level = 1
        for i, x in enumerate(data):
            for k, v in enumerate(
                [0] + [(x >> j) & 1 for j in range(8)] + [int(i not in bad)]
            ):
                if v != level:
                    self.edges.append((start + (10 * i + k) * QHZ // baud, v))
                    level = v
        self.index = 0
        self.level = 1
        self.next = self.edges[0][0] if self.edges else 1 << 62

    def at(self, q):
        while q >= self.next:
            self.level = self.edges[self.index][1]
            self.index += 1
            self.next = (
                self.edges[self.index][0] if self.index < len(self.edges) else 1 << 62
            )
        return self.level


class UARTMonitor:
    def __init__(self, baud=115200):
        self.baud = baud
        self.starts = []
        self.words = []
        self.errors = []
        self.edges = []
        self.level = 1
        self.center = 1 << 62

    def sample(self, q, level):
        if self.level != level:
            self.edges.append((q, level))
            if self.center == 1 << 62 and not level:
                self.starts.append(q)
                self.center = q + QHZ // (2 * self.baud)
                self.k = -1
                self.data = 0
            self.level = level
        if q >= self.center:
            if self.k == -1 and level:
                raise AssertionError(f"false UART start {q}")
            if self.k == 8:
                if not level:
                    self.errors.append(q)
                self.words.append(self.data)
                self.center = 1 << 62
            else:
                if self.k >= 0:
                    self.data |= level << self.k
                self.k += 1
                self.center = self.starts[-1] + (3 + 2 * self.k) * QHZ // (
                    2 * self.baud
                )


class SPITarget:
    def __init__(self, data=(), mode=0, loopback=False):
        self.data = data
        self.mode = mode
        self.loopback = loopback
        self.n = 0
        self.value = 0
        self.clk = mode >> 1
        self.cs = 1

    def update(self, clk, mosi, cs):
        if self.loopback:
            return mosi
        if not cs:
            if (
                self.cs
                and not self.mode & 1
                or clk != self.clk
                and clk == (self.mode >> 1) ^ (self.mode & 1)
            ):
                self.launch()
        else:
            self.value = 0
        self.clk, self.cs = clk, cs
        return self.value

    def launch(self):
        if self.n // 16 < len(self.data):
            self.value = (self.data[self.n // 16] >> (15 - self.n % 16)) & 1
        else:
            self.value = 0
        self.n += 1


class SPIMonitor:
    def __init__(self, mode=0):
        self.idle = mode >> 1
        self.phase = mode & 1
        self.prev = (self.idle, 0, 1, 0)
        self.edges = []
        self.selected = []
        self.tx = []
        self.rx = []
        self.partial = self.a = self.b = 0
        self.last_data = -1

    def sample(self, q, clk, mosi, cs, miso):
        c, m, s, r = self.prev
        if s != cs:
            self.selected.append((q, cs))
            assert clk == self.idle, ("CS polarity", q)
        if m != mosi or r != miso:
            self.last_data = q
        if c != clk and not cs:
            if self.edges and self.edges[-1][0] > self.selected[-1][0]:
                assert q - self.edges[-1][0] == 60, ("SPI half", q, self.edges[-1])
            self.edges.append((q, clk))
            if (clk != self.idle) != self.phase:
                assert self.last_data < q, ("SPI setup", q)
                self.a = (self.a << 1) | mosi
                self.b = (self.b << 1) | miso
                self.partial += 1
                if self.partial == 16:
                    self.tx.append(self.a)
                    self.rx.append(self.b)
                    self.a = self.b = self.partial = 0
        self.prev = clk, mosi, cs, miso


class I2CTarget:
    """Advance at physical bus edges. ACK and data change only while clock low."""

    def __init__(
        self, data=(), address=0x50, nack=-1, stretch=0, stuck=False, stretch_on=9
    ):
        self.data = data
        self.address = address
        self.nack = nack
        self.stretch = stretch
        self.stuck = stuck
        self.stretch_on = stretch_on
        self.low = False
        self.until = 0
        self.active = False
        self.byte_index = self.read_index = 0
        self.n = 0
        self.stretches = []
        self.reading = False

    def release_clock(self, q):
        if (
            self.active
            and self.n + 1 == self.stretch_on
            and (self.stretch or self.stuck)
        ):
            self.until = q + self.stretch if not self.stuck else 1 << 62
            self.stretches.append(q)

    def edge(self, q, old, line):
        if (old ^ line) & 1 and line & 2:
            self.active = not line & 1
            self.first = True
            self.reading = False
            self.n = self.v = 0
            self.low = False
            return
        if not self.active:
            return
        if not old & 2 and line & 2:
            self.v = (self.v << 1) | (line & 1)
            self.n += 1
        if old & 2 and not line & 2:
            if self.n == 9:
                if self.first:
                    self.reading = bool(self.v & 2 and self.v & 1 == 0)
                    self.first = False
                elif self.reading:
                    self.read_index += 1
                    if self.v & 1:
                        self.reading = False
                self.n = self.v = 0
                self.byte_index += 1
            if self.n == 8:
                self.low = (
                    not self.reading
                    and self.nack != self.byte_index
                    and (not self.first or self.v >> 1 == self.address)
                )
            elif self.reading:
                d = (
                    self.data[self.read_index]
                    if self.read_index < len(self.data)
                    else 255
                )
                self.low = not (d >> (7 - self.n) & 1)
            else:
                self.low = False


class I2CMonitor:
    """Passive bus parser. Extra SCL rise before Sr or P is not a data byte."""

    def __init__(self):
        self.events = []
        self.bytes = []
        self.bits = []
        self.low = []
        self.high = []
        self.setup = []
        self.free = []
        self.period = []
        self.sr_setup = []
        self.active = False
        self.prev = 3
        self.fall = self.rise = self.sda = self.stop = None

    def sample(self, q, line):
        old = self.prev
        self.prev = line
        if (old ^ line) & 1:
            self.sda = q
            if old & line & 2:
                if self.active:
                    assert len(self.bits) == 1, (
                        "SDA unstable or malformed boundary",
                        q,
                        self.bits,
                    )
                self.bits = []
                if line & 1:
                    assert self.active
                    self.events.append((q, "P"))
                    self.active = False
                    self.stop = q
                else:
                    if self.active:
                        assert self.rise is not None
                        self.sr_setup.append(q - self.rise)
                    self.events.append((q, "Sr" if self.active else "S"))
                    if not self.active and self.stop is not None:
                        self.free.append(q - self.stop)
                    self.active = True
                self.rise = None
        if (old ^ line) & 2 and self.active:
            if line & 2:
                if self.fall is not None:
                    self.low.append(q - self.fall)
                if self.sda is not None:
                    self.setup.append(q - self.sda)
                if self.rise is not None:
                    self.period.append(q - self.rise)
                self.rise = q
                self.bits.append(line & 1)
                if len(self.bits) == 9:
                    d = sum(v << (7 - i) for i, v in enumerate(self.bits[:8]))
                    self.bytes.append((d, self.bits[8]))
                    self.events.append(
                        (q, f"{d:02X} " + ("NACK" if self.bits[8] else "ACK"))
                    )
                    self.bits = []
            else:
                if self.rise is not None:
                    self.high.append(q - self.rise)
                self.fall = q

    def verify(self):
        for name, a, limit in [
            ("low", self.low, 564),
            ("high", self.high, 480),
            ("setup", self.setup, 30),
            ("free", self.free, 564),
            ("period", self.period, 1200),
            ("repeated START setup", self.sr_setup, 564),
        ]:
            if a:
                assert min(a) >= limit, (name, min(a), limit)


class I2CBus:
    def __init__(self, target, rise=0):
        self.target = target
        self.monitor = I2CMonitor()
        self.rise = rise
        self.oe = 0
        self.line = 3
        self.pending = [None, None]
        self.now = 0
        self.log = []
        self.drive_log = []
        self.cutoff = 1 << 62

    def update(self, q, oe):
        if self.oe & 2 and not oe & 2:
            self.target.release_clock(q)
        self.oe = oe
        for _ in range(4):
            drive = oe | int(self.target.low) | (2 if q < self.target.until else 0)
            line = self.line
            for k in (0, 1):
                mask = 1 << k
                if drive & mask:
                    self.pending[k] = None
                    line &= ~mask
                elif not line & mask:
                    if self.pending[k] is None:
                        self.pending[k] = q + self.rise
                    if q >= self.pending[k]:
                        line |= mask
                        self.pending[k] = None
            if line == self.line:
                break
            old, self.line = self.line, line
            self.log.append((q, line))
            if q < self.cutoff:
                self.monitor.sample(q, line)
            self.target.edge(q, old, line)
        self.now = q

    def advance(self, q):
        # Visit odd-quantum release events before the next rising edge.
        if (
            self.target.until > self.now
            or self.pending[0] != None
            or self.pending[1] != None
        ):
            for t in range(self.now + 1, q + 1):
                self.update(t, self.oe)
        self.now = q


class World:
    def __init__(self, uart=None, spi=None, i2c=None, *, rise=0):
        self.source = uart or UARTSource()
        self.uart = UARTMonitor()
        self.uart_in = UARTMonitor()
        self.target = spi or SPITarget()
        self.spi = SPIMonitor(self.target.mode)
        self.bus = I2CBus(i2c or I2CTarget(), rise)
        self.i2c = self.bus.monitor
        self.miso = 0
        self.prev = None
        self.peers = []
        self.last_peer = None

    def inputs(self, q, pins):
        self.bus.advance(q)
        rx = self.source.at(q)
        if q < self.bus.cutoff:
            self.uart_in.sample(q, rx)
        return rx << 3 | self.miso << 4, self.bus.line

    def after(self, q, p):
        tx = p.uo_out >> 3 & 1
        if q < self.bus.cutoff:
            self.uart.sample(q, tx)
        fixed = p.uo_out >> 3
        if self.prev != fixed:
            clk, mosi, cs = fixed >> 1 & 1, fixed >> 2 & 1, fixed >> 3 & 1
            self.miso = self.target.update(clk, mosi, cs)
            self.spi.sample(q, clk, mosi, cs, self.miso)
            self.prev = fixed
        peer = (fixed, p.uio_oe & 252, p.uio_out & 252, self.miso, self.source.level)
        if peer != self.last_peer:
            self.peers.append((q, peer))
            self.last_peer = peer
        assert not p.uio_oe & p.uio_out & 3, "active high on OD"
        if self.bus.oe != p.uio_oe & 3:
            self.bus.update(q, p.uio_oe & 3)
            self.bus.drive_log.append((q, p.uio_out, p.uio_oe, self.bus.line))
