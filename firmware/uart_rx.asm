; JP = RX. Verify start then sample data at ticks 24..136.
start: WAIT RX 0 [7]
       JP start 1 [14]
       SETX 7
bit:   IN RX RIGHT [14]
       DJX bit
       JP good 1
       FAULT
good:  PUSH
       JMP start
