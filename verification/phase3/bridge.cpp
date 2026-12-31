// Small shared library. No state initialization by the testbench.
#include "Vprobe.h"
#include <cstdint>
#include <cstring>
#include <deque>
#include <memory>
#include <algorithm>

struct Simulation {
    VerilatedContext context;
    std::unique_ptr<Vprobe> top;
    explicit Simulation(int seed) {
        context.threads(1);
        context.randSeed(seed);
        context.randReset(seed ? 2 : 0);
        top = std::make_unique<Vprobe>(&context);
    }
    void drive(uint32_t raw) {
        auto &d=*top;
        d.clk=0;
        d.ui_in=raw&255;
        d.uio_in=(raw>>8)&255;
        d.rst_n=raw>>16&1;
        d.ena=raw>>17&1;
        d.creation=raw>>18&1;
        d.candidate=raw>>20&1;
        d.eval();
    }
};
extern "C" Simulation *create_sim(int seed) { return new Simulation(seed); }
extern "C" void close_sim(Simulation *s) { s->top->final(); delete s; }
extern "C" uint64_t tick(Simulation *s,uint32_t raw) {
    auto &d=*s->top;
    s->drive(raw);
    const uint32_t ctrl=d.before_edge[1];
    d.clk=1;
    d.eval();
    return (uint64_t(d.known)<<32) | (uint32_t(ctrl&15)<<24) |
           (d.after_edge[0]&0xffffff);
}
// Pre-reset sample, with clock held low, for checking random initialization only.
extern "C" uint64_t initial_state(Simulation *s) {
    s->drive(4);
    return uint64_t(s->top->known)<<16 | s->top->sample_word;
}
// Repack actual data in the historical schema, check all 112 bytes and
// emit extra pre/post fields. Return a 1-based first divergent edge.
extern "C" int replay(const uint32_t *raw, const uint8_t *gold, int n, int lo,
                      uint8_t *pins, uint8_t *extra, uint32_t *first) {
    Simulation s(0);
    auto &d=*s.top;
    std::deque<uint16_t> tx[4],rx[4];
    int failure=0;
    for(int i=0;i<n;i++) {
        s.drive(raw[i]);
        uint32_t row[28];
        std::copy_n(&d.before_edge[0],3,row);
        row[7]=d.pulses;
        const uint64_t isr=d.isr,heads=d.tx_head,received=d.rx_head;
        const uint32_t tags=d.tags,words=d.instructions,pcs=d.pcs;
        const uint16_t addr=d.addresses;
        d.clk=1;
        d.eval();
        std::copy_n(&d.after_edge[0],4,row+3);
        std::copy_n(&d.snapshot[0],20,row+8);
        for(int l=0;l<4;l++) {
            const uint32_t a=row[0]>>l;
            if(!d.rst_n || !d.ena || ((row[1]>>(12+l))&1)) {
                tx[l].clear();rx[l].clear();
            }
            if(((a&256)&&tx[l].size()==4)||((a&(1<<20))&&rx[l].size()==4)) return -(i+1);
            if(a&(1<<16)) {
                if(tx[l].empty()||tx[l].front()!=uint16_t(heads>>(16*l))||
                   tx[l].front()!=uint16_t(d.osr>>(16*l))) return -(i+1);
                tx[l].pop_front();
            }
            if(a&(1<<12)) {
                if(rx[l].empty()||rx[l].front()!=uint16_t(received>>(16*l))||
                   rx[l].front()!=(row[1]>>16)) return -(i+1);
                rx[l].pop_front();
            }
            if(a&256) tx[l].push_back(uint16_t(row[2]));
            if(a&(1<<20)) rx[l].push_back(uint16_t(isr>>(16*l)));
            if(tx[l].size()!=((row[4]>>(3*l))&7)||rx[l].size()!=((row[4]>>(12+3*l))&7)) return -(i+1);
        }
        if(!failure && std::memcmp(gold+i*112,row,112)) {
            failure=i+1;std::memcpy(first,row,112);
        }
        auto p=pins+5*i;
        p[0]=raw[i]; p[1]=raw[i]>>8;
        p[2]=d.uo_out; p[3]=d.uio_out; p[4]=d.uio_oe;
        if(i>=lo) {
            uint32_t probes[9]={pcs,tags,words,uint32_t(addr)|(uint32_t(d.delays)<<16),
                uint32_t(d.osr),uint32_t(d.osr>>32),uint32_t(d.isr),uint32_t(d.isr>>32),row[0]};
            std::memcpy(extra+36*(i-lo),probes,36);
        }
        if(failure && i>=failure+31) break;
    }
    d.final();
    return failure;
}
