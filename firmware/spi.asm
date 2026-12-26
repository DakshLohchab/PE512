; Continuous packed mode 0, 15 ticks per half-clock
        PIN CS LOW
        PULL
        SETX 14
        JMP bit
bit:    OUT MOSI LEFT [9]
        PIN SCLK HIGH [3]
        IN MISO LEFT [10]
        PIN SCLK LOW [3]
        DJX bit
        OUT MOSI LEFT [9]
        PIN SCLK HIGH [3]
        IN MISO LEFT [10]
        PIN SCLK LOW
        PUSH
        PULL
        SETX 14
        JMP bit
