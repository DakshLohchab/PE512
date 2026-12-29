`timescale 1ns/1ps
// Native four-state controls and long-limit checks on the last lane ID.
module tb_pe512_lane;
    logic clk = 0, rst_n = 0, ena = 1, run = 0, run_enable = 1, halt = 0;
    logic [1:0] tag_lane = 3;
    logic [15:0] word, wait_max = 0;
    logic direct_bit = 0;
    wire [6:0] pc, successor_pc;
    wire [7:0] x, y, frac, count;
    wire [15:0] osr, isr, age, unused_push_data;
    wire [3:0] delay;
    wire enabled, blocked, done, fault, slot, tick, attempt, commit;
    wire block_evt, done_evt, fault_evt, timeout_evt, stop_evt;
    wire pull_req, push_req, pin_write;
    wire [4:0] unused_pin_id;
    wire [1:0] unused_pin_mode;
    wire [10:0] effects = {tick,attempt,commit,block_evt,done_evt,fault_evt,
                           timeout_evt,stop_evt,pull_req,push_req,pin_write};
    wire [94:0] state_bits = {pc,x,y,osr,isr,frac,count,delay,age,blocked,done,fault,enabled};

    pe512_lane #(.LANE_ID(2'd3)) dut (
        .clk(clk), .rst_n(rst_n), .ena(ena), .run(run), .run_enable(run_enable), .halt(halt),
        .tag_valid(1'b1), .tag_lane(tag_lane), .tag_pc(pc), .word(word),
        .successor_pc(successor_pc), .div(16'h0100), .wait_max(wait_max),
        .direct_bit(direct_bit), .jp_bit(1'b0), .owner_ok(1'b1),
        .tx_available(1'b1), .tx_head(16'h8123), .rx_room(1'b1),
        .pull_req(pull_req), .push_req(push_req), .push_data(unused_push_data),
        .pin_write(pin_write), .pin_id(unused_pin_id), .pin_mode(unused_pin_mode),
        .done_evt(done_evt), .fault_evt(fault_evt), .timeout_evt(timeout_evt),
        .stop_evt(stop_evt), .block_evt(block_evt), .slot(slot), .tick(tick),
        .attempt(attempt), .commit(commit), .pc(pc), .x(x), .y(y), .osr(osr), .isr(isr),
        .frac(frac), .count(count), .delay(delay), .age(age),
        .enabled(enabled), .blocked(blocked), .done(done), .fault(fault)
    );

    initial #10000000 $fatal(1,"lane watchdog");

    task automatic capture;
        assert (!(run && halt)) else $fatal(1,"simultaneous RUN and HALT");
        assert ((^{effects,slot,successor_pc}) !== 1'bx || !rst_n) else $fatal(1,"unknown intent");
        #7.333 clk = 1;
        #8.333 clk = 0;
        assert ((^state_bits) !== 1'bx) else $fatal(1,"unknown state");
    endtask

    task automatic quiet(input logic scheduled);
        #1;
        assert ({slot,effects} === {scheduled,11'd0}) else $fatal(1,"inactive side effect");
        if (rst_n) assert (successor_pc === pc) else $fatal(1,"inactive successor");
        capture();
    endtask

    task automatic restart;
        tag_lane = 3;
        run = 1;
        word = 'x;
        quiet(0);
        run = 0;
        assert (state_bits === {94'd0,run_enable}) else $fatal(1,"RUN initialization");
    endtask

    task automatic cancel(input logic [15:0] instruction);
        restart();
        word = instruction;
        halt = 1;
        quiet(0);
        halt = 0;
        assert (state_bits === 0) else $fatal(1,"cancellation %h",instruction);
    endtask

    task automatic long_wait(input logic [15:0] limit, input integer tries,
                             input logic match_last);
        logic hit, expire;
        wait_max = limit;
        restart();
        word = 16'h5080;
        for (integer i=1; i<=tries; i++) begin
            tag_lane = 2;
            quiet(0);
            tag_lane = 3;
            hit = match_last && i == tries;
            direct_bit = hit;
            expire = !hit && limit != 0 && i == {16'd0,limit};
            #1;
            assert ({slot,effects,successor_pc} ===
                    {3'b111,hit,!hit && !expire,1'b0,expire,expire,expire,3'b000,6'd0,hit})
                else $fatal(1,"limit=%d attempt=%d effects=%b",limit,i,effects);
            capture();
            assert ({age,blocked,fault,done,enabled,pc} ===
                    {(hit || expire || limit == 0) ? 16'd0 : i[15:0],
                     !hit && !expire,expire,2'b01,6'd0,hit})
                else $fatal(1,"limit=%d attempt=%d age=%d",limit,i,age);
        end
        $display("WAIT limit=%0d attempts=%0d match=%b fault=%b age=%0d",limit,tries,match_last,fault,age);
        direct_bit = 0;
        if (fault) begin
            word = 'x;
            quiet(1);
            assert (fault && enabled) else $fatal(1,"fault not sticky");
        end
    endtask

    initial begin
        if (!$test$plusargs("long_wait")) begin
            $dumpfile("lane.vcd");
            $dumpvars(0,tb_pe512_lane);
        end
        word = 'x;
        quiet(0);
        rst_n = 1;
        if ($test$plusargs("long_wait")) begin
            long_wait(65535,65535,1);
            long_wait(65535,65535,0);
            long_wait(0,65537,0);
            long_wait(1,1,1);
            long_wait(1,1,0);
            $display("PASS: WAIT boundaries");
        end else begin
            restart();
            word = 16'h6f5a;
            #1;
            assert (commit && successor_pc === 1) else $fatal(1,"SETX");
            capture();
            assert (delay === 15 && x === 8'h5a) else $fatal(1,"delay not loaded");
            halt = 1;
            word = 'x;
            quiet(0);
            halt = 0;
            assert (!enabled && delay === 15 && x === 8'h5a && pc === 1) else $fatal(1,"HALT hold");
            run_enable = 0;
            restart();
            quiet(1);
            run_enable = 1;
            for (integer k=0; k<2; k++) begin
                restart();
                word = 16'h6f42;
                #1;
                capture();
                rst_n = k == 0;
                ena = k != 0;
                word = 'x;
                quiet(0);
                assert (state_bits === 0) else $fatal(1,"clear during delay");
                rst_n = 1;
                ena = 1;
            end
            wait_max = 1;
            cancel(16'h8025);
            cancel(16'hb000);
            cancel(16'hc000);
            cancel(16'h0002);
            cancel(16'h5080);
            restart();
            word = 16'h0f01;
            #1;
            assert (commit && done_evt && stop_evt) else $fatal(1,"DONE pulse");
            capture();
            word = 'x;
            quiet(1);
            halt = 1;
            quiet(0);
            halt = 0;
            assert (!enabled && done && delay === 15 && pc === 1) else $fatal(1,"sticky DONE");
            restart();
            $display("PASS: lane control priority and X suppression");
        end
        $finish;
    end
endmodule
