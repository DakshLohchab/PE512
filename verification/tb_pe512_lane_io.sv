`timescale 1ns/1ps
// One live lane. Odd-window samples are uninitialized and never eligible.
module tb_pe512_lane_io;
    logic clk = 0, rst_n = 0, run = 0, halt = 0, load = 0;
    logic [7:0] addr;
    logic [15:0] data;
    logic offer = 0, poll = 0, sample_bit = 0;
    wire running, slot_valid, mem_en, mem_we, unused_host_valid;
    wire [7:0] mem_addr, prime, unused_host_tag;
    wire [15:0] mem_rdata, mem_wdata, word, unused_host_word;
    wire [1:0] lane;
    wire [6:0] tag_pc, successor, pc;
    wire [7:0] x, y, frac, count;
    wire [15:0] osr, isr, age;
    wire [3:0] delay;
    wire enabled, blocked, done, fault, slot, tick, attempt, commit;
    wire block_evt, done_evt, fault_evt, timeout_evt, stop_evt, pin_write;
    wire [4:0] unused_pin_id;
    wire [1:0] unused_pin_mode;
    wire tx_empty, tx_full, rx_empty, rx_full, offered, polled;
    wire pull_req, push_req, pulled, pushed;
    wire [15:0] tx_head, rx_head, push_data;
    wire [2:0] tx_count, rx_count, tx_next, rx_next;

    wire slot_lane_even = lane == 2'd0;
    pe512_fetch_bank bank (
        .clk(clk), .rst_n(rst_n), .ena(1'b1), .run(run), .halt(halt),
        .successor_pc(slot_lane_even ? successor : 7'd0),
        .running(running), .prime_addr(prime),
        .host_req(load), .host_write(1'b1), .host_addr(addr), .host_wdata(data),
        .host_valid(unused_host_valid), .host_tag(unused_host_tag), .host_word(unused_host_word),
        .mem_en(mem_en), .mem_we(mem_we), .mem_addr(mem_addr), .mem_wdata(mem_wdata),
        .mem_rdata(mem_rdata), .slot_valid(slot_valid), .slot_lane(lane),
        .slot_pc(tag_pc), .slot_word(word)
    );
    pe512_fetch_memory store (
        .clk(clk), .en(mem_en), .we(mem_we), .addr(mem_addr),
        .wdata(mem_wdata), .rdata(mem_rdata)
    );
    pe512_fifo tx (
        .clk(clk), .rst_n(rst_n), .flush(1'b0), .write_req(offer),
        .write_data(16'h8123), .write_grant(offered), .read_req(pull_req),
        .read_grant(pulled), .head(tx_head), .empty(tx_empty), .full(tx_full),
        .count(tx_count), .next_count(tx_next)
    );
    pe512_fifo rx (
        .clk(clk), .rst_n(rst_n), .flush(1'b0), .write_req(push_req),
        .write_data(push_data), .write_grant(pushed), .read_req(poll),
        .read_grant(polled), .head(rx_head), .empty(rx_empty), .full(rx_full),
        .count(rx_count), .next_count(rx_next)
    );
    pe512_lane dut (
        .clk(clk), .rst_n(rst_n), .ena(1'b1), .run(run), .run_enable(1'b1), .halt(halt),
        .tag_valid(slot_valid), .tag_lane(lane), .tag_pc(tag_pc), .word(word),
        .successor_pc(successor), .div(16'h0100), .wait_max(16'd0),
        .direct_bit(sample_bit), .jp_bit(1'b0), .owner_ok(1'b1),
        .tx_available(!tx_empty), .tx_head(tx_head), .rx_room(!rx_full),
        .pull_req(pull_req), .push_req(push_req), .push_data(push_data),
        .pin_write(pin_write), .pin_id(unused_pin_id), .pin_mode(unused_pin_mode),
        .done_evt(done_evt), .fault_evt(fault_evt), .timeout_evt(timeout_evt),
        .stop_evt(stop_evt), .block_evt(block_evt), .slot(slot), .tick(tick),
        .attempt(attempt), .commit(commit), .pc(pc), .x(x), .y(y), .osr(osr), .isr(isr),
        .frac(frac), .count(count), .delay(delay), .age(age),
        .enabled(enabled), .blocked(blocked), .done(done), .fault(fault)
    );

    initial #2000 $fatal(1,"lane IO watchdog");
    // Expected received words in insertion order. Only one TX offer is made.
    logic [15:0] expected_rx [0:4];
    integer reads = 0, writes = 0;
    logic [2:0] tx_size = 0, rx_size = 0;
    integer e = 0;

    task automatic check_heads;
        assert ({tx_count,rx_count,tx_empty,tx_full,rx_empty,rx_full} ===
                {tx_size,rx_size,tx_size==0,tx_size==4,rx_size==0,rx_size==4})
            else $fatal(1,"E%0d FIFO occupancy",e);
        if (tx_size != 0) assert (tx_head === 16'h8123) else $fatal(1,"TX head");
        if (rx_size != 0) assert (rx_head === expected_rx[reads]) else $fatal(1,"RX order");
    endtask

    task automatic capture;
        assert (!(run && halt)) else $fatal(1,"RUN and HALT");
        if (rst_n) begin
            check_heads();
            assert ({offered,pulled,pushed,polled} ===
                    {offer && tx_size<4,pull_req && tx_size>0,push_req && rx_size<4,poll && rx_size>0})
                else $fatal(1,"E%0d old-status grants",e);
            assert ({pulled,pushed} === {pull_req && commit,push_req && commit})
                else $fatal(1,"grant mismatch");
            if (polled) reads = reads + 1;
            if (pushed) begin
                assert (writes < 5 && push_data === expected_rx[writes]) else $fatal(1,"ISR payload");
                writes = writes + 1;
            end
            tx_size = tx_size + {2'b0,offered} - {2'b0,pulled};
            rx_size = rx_size + {2'b0,pushed} - {2'b0,polled};
            assert ({tx_next,rx_next} === {tx_size,rx_size}) else $fatal(1,"FIFO next");
        end
        #7.333 clk = 1;
        #8.333 clk = 0;
        check_heads();
        assert ({fault,done,y,frac,count,delay,age} === '0 && enabled === running)
            else $fatal(1,"unexpected lane state");
    endtask

    task automatic program_word(input logic [7:0] a, input logic [15:0] w);
        addr = a;
        data = w;
        #1;
        assert ({mem_en,mem_we,mem_addr,mem_wdata} === {2'b11,a,w}) else $fatal(1,"load");
        capture();
    endtask

    initial begin
        $dumpfile("lane_io.vcd");
        $dumpvars(0,tb_pe512_lane_io);
        for (integer i=0; i<5; i++) expected_rx[i] = i[0] ? 16'h0000 : 16'h8000;
        #1;
        capture();
        rst_n = 1;
        load = 1;
        program_word(0,16'h1025);
        program_word(37,16'h605a);
        program_word(38,16'hb000);
        program_word(39,16'ha000);
        program_word(40,16'hc000);
        program_word(41,16'h1027);
        load = 0;
        run = 1;
        #1;
        capture();
        run = 0;
        for (e=1; e<=39; e++) begin
            offer = e==6;
            poll = e==36;
            sample_bit = e==10 || e==22 || e==34;
            #1;
            assert ({mem_en,mem_we,slot,tick,attempt} === {2'b10,{3{!e[0]}}} &&
                    {pin_write,stop_evt,done_evt,fault_evt,timeout_evt} === 0)
                else $fatal(1,"E%0d activity",e);
            assert ({pull_req,push_req} === {e==6 || e==8,e==12 || e==18 || e==24 || e==30 || e==36 || e==38})
                else $fatal(1,"E%0d requests",e);
            if (slot) begin
                assert (tag_pc === pc && mem_addr === 128 &&
                        {block_evt,commit} === {e==6 || e==36,e!=6 && e!=36})
                    else $fatal(1,"E%0d live slot",e);
                $display("E%0d tag=%0d word=%h next=%0d commit=%b block=%b pulls=%b/%b pushes=%b/%b",
                         e,tag_pc,word,successor,commit,block_evt,pull_req,pulled,push_req,pushed);
            end else assert ({commit,block_evt} === 0 && mem_addr === {1'b0,pc})
                else $fatal(1,"E%0d inactive neighbor",e);
            case (e)
                2: assert ({word,successor} === {16'h1025,7'd37}) else $fatal(1,"jump");
                3: assert (mem_addr === 37) else $fatal(1,"branch address");
                4: assert ({tag_pc,word} === {7'd37,16'h605a}) else $fatal(1,"return");
                6: assert (offered && !pulled && successor === 38) else $fatal(1,"empty collision");
                7: assert (mem_addr === 38 && blocked && osr === 0) else $fatal(1,"refetch");
                8: assert (pulled && tag_pc === 38 && word === 16'hb000) else $fatal(1,"PULL retry");
                36: assert (polled && !pushed && push_data === 16'h8000 && successor === 40)
                        else $fatal(1,"full collision");
                37: assert (mem_addr === 40 && blocked && isr === 16'h8000) else $fatal(1,"retain ISR");
                38: assert (pushed && push_data === 16'h8000) else $fatal(1,"PUSH retry");
                default: ;
            endcase
            capture();
            if (e>=4) assert (x === 8'h5a) else $fatal(1,"SETX");
            if (e>=8) assert (osr === 16'h8123) else $fatal(1,"PULL data");
            if (!e[0]) assert (prime === {1'b0,pc}) else $fatal(1,"same-edge feedback");
            if (e==38) assert (!blocked && isr === 0) else $fatal(1,"PUSH clear");
        end
        halt = 1;
        #1;
        capture();
        halt = 0;
        run = 1;
        #1;
        capture();
        run = 0;
        halt = 1;
        #1;
        capture();
        halt = 0;
        poll = 1;
        repeat (4) begin
            #1;
            capture();
        end
        assert (reads==5 && writes==5 && rx_empty) else $fatal(1,"drain");
        $display("PASS: live fetch and FIFO collisions");
        $finish;
    end
endmodule
