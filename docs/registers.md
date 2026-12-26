# V4.1 registers

Hex fields. Mask applies to writes.

Address | Register | Mask | Reset | Meaning
---|---|---|---|---
00 | GLOBAL | RO | 0001 | 0 halted, 1 running
01 | ERROR | RO | 0000 | 0..5 status 1..6, 6..9 fault, 10..13 timeout, 14 internal
02 | OD | 00FF | 0000 | UIO open drain
03 | IDLE | 001F | 0000 | fixed output idle
04 | OWN0 | 7FFF | 0000 | pins 5..9, 3 bits each, 0 none or lane+1
05 | OWN1 | 7FFF | 0000 | pins 10..14
06 | OWN2 | 01FF | 0000 | pins 15..17
07 | VERSION | RO | 0401 | -
10 | L0_DIV | FFFF | 0100 | unsigned 8.8, minimum 0100
11 | L0_JP | 001F | 0000 | input pin
12 | L0_WAIT_MAX | FFFF | 0000 | miss limit, zero off
13 | L0_STATUS | RO | 0000 | 0 complete, 1 enabled, 2 done, 3 fault, 4 blocked
14 | L0_FIFO | RO | 0000 | 2:0 TX, 6:4 RX
15 | L0_LOAD | RO | 0000 | valid prefix length
16 | L0_PC | RO | 0000 | -
17 | L0_WAIT_AGE | RO | 0000 | -
18 | L1_DIV | FFFF | 0100 | unsigned 8.8, minimum 0100
19 | L1_JP | 001F | 0000 | input pin
1A | L1_WAIT_MAX | FFFF | 0000 | miss limit, zero off
1B | L1_STATUS | RO | 0000 | 0 complete, 1 enabled, 2 done, 3 fault, 4 blocked
1C | L1_FIFO | RO | 0000 | 2:0 TX, 6:4 RX
1D | L1_LOAD | RO | 0000 | valid prefix length
1E | L1_PC | RO | 0000 | -
1F | L1_WAIT_AGE | RO | 0000 | -
20 | L2_DIV | FFFF | 0100 | unsigned 8.8, minimum 0100
21 | L2_JP | 001F | 0000 | input pin
22 | L2_WAIT_MAX | FFFF | 0000 | miss limit, zero off
23 | L2_STATUS | RO | 0000 | 0 complete, 1 enabled, 2 done, 3 fault, 4 blocked
24 | L2_FIFO | RO | 0000 | 2:0 TX, 6:4 RX
25 | L2_LOAD | RO | 0000 | valid prefix length
26 | L2_PC | RO | 0000 | -
27 | L2_WAIT_AGE | RO | 0000 | -
28 | L3_DIV | FFFF | 0100 | unsigned 8.8, minimum 0100
29 | L3_JP | 001F | 0000 | input pin
2A | L3_WAIT_MAX | FFFF | 0000 | miss limit, zero off
2B | L3_STATUS | RO | 0000 | 0 complete, 1 enabled, 2 done, 3 fault, 4 blocked
2C | L3_FIFO | RO | 0000 | 2:0 TX, 6:4 RX
2D | L3_LOAD | RO | 0000 | valid prefix length
2E | L3_PC | RO | 0000 | -
2F | L3_WAIT_AGE | RO | 0000 | -
