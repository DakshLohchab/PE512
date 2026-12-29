`timescale 1ns/1ps
// Four-state smoke test, independent of the Python scoreboard.
module tb_pe512_core;
    bit clk, rst_n, run, halt, host_req;
    logic [8:0] address;
    logic [15:0] word;
    logic [3:0] mask;
    pe512_core_fixture dut (
        .clk(clk), .rst_n(rst_n), .ena(1'b1), .run(run), .halt(halt),
        .mask(mask), .div({4{16'h0100}}), .jp(20'd0),
        .wait_max({4{16'd3}}), .owners(39'hc1), .idle(5'd0), .od(8'd0),
        .idle_write(1'b0), .idle_data(5'd0), .ui_in(8'd4), .uio_in(8'd0),
        .host_req(host_req), .host_write(1'b1), .host_bank(address[8]),
        .host_addr(address[7:0]), .host_wdata(word), .flush(4'd0),
        .offer(1'b0), .poll(1'b0), .tx_lane(2'd0), .rx_lane(2'd0), .tx_data(16'd0)
    );
    always #8.333 clk = !clk;
    initial #4000 $fatal(1,"watchdog");
    task automatic write_word(input logic [8:0] a, input logic [15:0] w);
        address = a;
        word = w;
        host_req = 1;
        @(negedge clk);
        host_req = 0;
    endtask
    initial begin
        @(negedge clk);
        rst_n = 1;
        write_word(0,16'h8025);
        write_word(256,16'h8027);
        mask = 5;
        run = 1;
        @(negedge clk);
        run = 0;
        repeat (2) @(negedge clk);
        assert (dut.uo_out[7:3] === 5'h05)
            else $fatal(1,"E2 fixed expected=05 observed=%02h",dut.uo_out[7:3]);
        assert (dut.core.unused_slot_word === 32'hxxxxxxxx && dut.slot === 4'ha &&
                {dut.tick,dut.attempt,dut.commit,dut.pin_write,dut.error_events,
                 dut.pull_req,dut.push_req,dut.stop_evt} === '0)
            else $fatal(1,"inactive X return consumed");
        @(negedge clk);
        halt = 1;
        @(negedge clk);
        halt = 0;
        for (integer i=0;i<2;i=i+1) begin
            write_word({i[0],8'd0},i==0 ? 16'h8125 : 16'h8127);
            write_word({i[0],8'd1},i==0 ? 16'h8005 : 16'h8007);
            write_word({i[0],8'd2},16'h1000);
            write_word({i[0],8'd128},16'h5080);
        end
        mask = 15;
        $dumpfile("core.vcd");
        $dumpvars(1,dut);
        $dumpvars(1,dut.core);
        run = 1;
        @(negedge clk);
        run = 0;
        for (integer e=1;e<=10;e=e+1) begin
            #1;
            if (e==7) assert (dut.error_events === 16'h2a80) else $fatal(1,"timeouts");
            if (e==8) assert (dut.core.unused_slot_word === 32'h10001000 &&
                              dut.successor_pc === 0) else $fatal(1,"JMP");
            if (e==9) assert (dut.mem_addr === 0 && dut.mem_en === 3) else $fatal(1,"read");
            @(negedge clk);
            assert (dut.uo_out[7:3] === ((e>=2 && e<6) || e==10 ? 5'd5 : 5'd0))
                else $fatal(1,"TX edge %0d",e);
        end
        $display("PASS native dual write, inactive X, timeout and jump");
        $finish;
    end
endmodule
