// Binary raw-pin trace runner. The simulator receives only external inputs.
#include "Vcontroller_fixture.h"
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <deque>
int main(int argc,char **argv) {
    Verilated::commandArgs(argc,argv);
    Vcontroller_fixture dut;
    uint32_t raw, row[8];
    unsigned edges=0;
    std::deque<uint16_t> tx[4],rx[4];
    while (fread(&raw,4,1,stdin)==1) {
        if (++edges>12000000) return 2;
        dut.clk=0;
        dut.ui_in=raw&255;
        dut.uio_in=(raw>>8)&255;
        dut.rst_n=(raw>>16)&1;
        dut.ena=(raw>>17)&1;
        dut.cold=(raw>>18)&1;
        dut.eval();
        for(int i=0;i<3;i++) row[i]=dut.before_edge[i];
        // Independent old-head check. No bypass and no same-edge space borrowing.
        const uint64_t isr=dut.isr, heads=dut.tx_head, received=dut.rx_head;
        row[7]=dut.pulses;
        dut.clk=1;
        dut.eval();
        for(int i=0;i<4;i++) row[i+3]=dut.after_edge[i];
        for(unsigned i=0;i<4;i++) {
            const unsigned a=row[0]>>i;
            if (!dut.rst_n || !dut.ena || ((row[1]>>(12+i))&1)) {
                tx[i].clear();
                rx[i].clear();
            }
            if (((a&256) && tx[i].size()==4) || ((a&(1<<20)) && rx[i].size()==4)) return 5;
            if(a&(1<<16)) {
                if(tx[i].empty() || tx[i].front()!=uint16_t(heads>>(16*i)) ||
                   tx[i].front()!=uint16_t(dut.osr>>(16*i))) return 6;
                tx[i].pop_front();
            }
            if(a&(1<<12)) {
                if(rx[i].empty() || rx[i].front()!=uint16_t(received>>(16*i)) ||
                   rx[i].front()!=(row[1]>>16)) return 7;
                rx[i].pop_front();
            }
            if(a&256) tx[i].push_back(uint16_t(row[2]));
            if(a&(1<<20)) rx[i].push_back(uint16_t(isr>>(16*i)));
            if(tx[i].size()!=((row[4]>>(3*i))&7) ||
               rx[i].size()!=((row[4]>>(12+3*i))&7)) return 8;
        }
        if(fwrite(row,4,8,stdout)!=8) return 3;
        if(fwrite(&dut.snapshot[0],4,20,stdout)!=20) return 4;
    }
    dut.final();
    return !edges || ferror(stdin) || fflush(stdout);
}
