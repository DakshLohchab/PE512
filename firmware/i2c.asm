; 20 cycles/tick, standard mode. TX words left aligned A0 D0 D1 A1.
; Y counts remaining write octets. JP always SDA. WAIT_MAX 64.
again: WAIT SCL 1
       WAIT SDA 1 [14]
       PIN SDA LOW [14]  ; START
       SETY 2
write: PIN SCL LOW
       PULL
       SETX 7
wbit:  OUT SDA LEFT [13]
       PIN SCL RELEASE
       WAIT SCL 1 [12]
       PIN SCL LOW
       DJX wbit
       PIN SDA RELEASE [13]
       PIN SCL RELEASE
       WAIT SCL 1
       JP error 1 [12]
       DJY write
       PIN SCL LOW [1]
       PIN SDA RELEASE [13]
       PIN SCL RELEASE
       WAIT SCL 1 [12]
       PIN SDA LOW [13] ; repeated START
       PIN SCL LOW
       PULL
       SETX 7
addr:  OUT SDA LEFT [13]
       PIN SCL RELEASE
       WAIT SCL 1 [12]
       PIN SCL LOW
       DJX addr
       PIN SDA RELEASE [13]
       PIN SCL RELEASE
       WAIT SCL 1
       JP error 1 [12]
       PIN SCL LOW
       SETY 1
read:  SETX 7
       PIN SDA RELEASE
rbit:  NOP [13]
       PIN SCL RELEASE
       WAIT SCL 1 [5]
       IN SDA LEFT [6]
       PIN SCL LOW
       DJX rbit
       PUSH
       DJY ack
       PIN SDA RELEASE [12] ; controller NACK
       PIN SCL RELEASE
       WAIT SCL 1 [13]
       PIN SCL LOW
       PIN SDA LOW [14]
       PIN SCL RELEASE
       WAIT SCL 1 [12]
       PIN SDA RELEASE ; STOP
       JMP again
ack:   PIN SDA LOW [12]
       PIN SCL RELEASE
       WAIT SCL 1 [13]
       PIN SCL LOW
       JMP read
error: PIN SCL LOW
       PIN SDA LOW [14]
       PIN SCL RELEASE
       WAIT SCL 1 [12]
       PIN SDA RELEASE
       FAULT
