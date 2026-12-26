; 16 ticks/bit, one stop including loop and next preamble
next: PULL
      SETX 7
      PIN TX LOW [15]
bit:  OUT TX RIGHT [14]
      DJX bit
      PIN TX HIGH [12]
      JMP next
