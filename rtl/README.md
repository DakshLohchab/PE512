# Phase 2.1 · pe512_fifo

This fixed queue holds four unsigned 16-bit words. Drive requests before a rising edge of the 60 MHz target clock `clk`. Sample combinational outputs before that edge. The occupancy `count` is three bits, with `empty` at 0 and `full` at 4. A consumer may use `head` only on `read_grant`. Storage is left untouched by reset and flush. Ignore the head while empty.

| Priority or requests | Old count C | write_grant | read_grant | next_count at this edge |
|---|---|---|---|---|
| rst_n low | any | 0 | 0 | 0 |
| flush high | any | 0 | 0 | 0 |
| Neither | any | 0 | 0 | C |
| write_req only | any | C < 4 | 0 | min(C+1,4) |
| read_req only | any | 0 | C > 0 | max(C−1,0) |
| Both | 0 | 1 | 0 | 1 |
| Both | 1–3 | 1 | 1 | C |
| Both | 4 | 0 | 1 | 3 |

Reset and flush are synchronous. They suppress grants immediately and clear both pointers and count at the edge. Otherwise only an accepted write stores `write_data` at the old tail and advances it. An accepted read consumes the old head. Each pointer wraps modulo four. The registered count after the edge equals the pre-edge `next_count`.

The [verification wrapper](../verification/pe512_fifo_xfer.sv) fixes the pair to TX0 and RX2. It assumes legal XFER words. Drive local flush without a host transaction. The wrapper registers the old RX head on a granted poll and TX credit from both grants at the accepting edge. A valid request with no flags still produces a reply. An idle edge clears reply_valid and holds the pending word. Lane requests do not depend on host validity. There is no SPI shifter here.

Run `make check-fifo` from the repository root. See [development instructions](../docs/systemverilog.md) and [Phase 2.1 verification](../docs/phase-2-1.md).
