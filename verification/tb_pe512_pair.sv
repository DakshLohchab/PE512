`timescale 1ns/1ps
// Four-state startup, cancellation and restart, independent of the CSV driver.
module tb_pe512_pair #(parameter bit BANK_ID = 0);
    logic clk, rst_n = 0, ena = 1, run = 0, halt = 0;
    logic host_req = 0, host_write = 0;
    logic [1:0] mask = 1, offer = 0;
    logic [7:0] host_addr = 0;
    logic [15:0] host_wdata = 0;
    localparam logic [2:0] OWNER = BANK_ID ? 3'd3 : 3'd1;

    pe512_pair_fixture #(.BANK_ID(BANK_ID)) dut (
        .clk(clk), .rst_n(rst_n), .ena(ena), .run(run), .halt(halt), .raw(1'b0),
        .mask(mask), .offer(offer), .poll(2'd0), .flush(2'd0),
        .div(32'h01000100), .wait_max(32'h00030000), .jp(10'd0),
        .tx_data(32'h12345678), .owner(OWNER), .host_req(host_req),
        .host_write(host_write), .host_addr(host_addr), .host_wdata(host_wdata)
    );

    initial begin
        clk = 0;
        forever #8.333 clk = ~clk;
    end
    initial #20000 $fatal(1, "pair watchdog");

    task automatic step;
        @(posedge clk);
        @(negedge clk);
    endtask

    task automatic write_word(input logic [7:0] addr, input logic [15:0] data);
        host_req = 1;
        host_write = 1;
        host_addr = addr;
        host_wdata = data;
        step();
        host_req = 0;
        host_write = 0;
    endtask

    task automatic prime;
        run = 1;
        #1;
        assert ({dut.mem_en,dut.slot_valid,dut.slot,dut.commit} === '0)
            else $fatal(1,"stale effect on RUN");
        step();
        run = 0;
        #1;
        assert ({dut.running,dut.mem_en,dut.mem_we,dut.mem_addr,dut.slot_valid,dut.tx}
                === {2'b11,1'b0,8'd0,2'b0}) else $fatal(1,"fresh prime");
    endtask

    task automatic cancel(input integer kind);
        halt = kind == 0;
        rst_n = kind != 1;
        ena = kind != 2;
        #1;
        assert ({dut.host_valid,dut.mem_en,dut.mem_we,dut.slot_valid,dut.slot,
                 dut.tick,dut.attempt,dut.commit,dut.stop_evt,dut.pin_write,
                 dut.pull_req,dut.push_req,dut.offered,dut.polled,dut.pulled,dut.pushed} === '0)
            else $fatal(1,"effects during cancellation");
        step();
        halt = 0;
        rst_n = 1;
        ena = 1;
        #1;
        assert ({dut.running,dut.enabled,dut.age,dut.blocked,dut.tx,dut.mem_en,
                 dut.slot_valid,dut.host_valid} === '0) else $fatal(1,"cancelled tag returned");
    endtask

    initial begin
        step();
        rst_n = 1;
        write_word(0,16'h8125);
        write_word(1,16'h8005);
        write_word(2,16'h1000);
        prime();
        step();
        step();
        #1;
        assert (dut.slot_valid === 1 && dut.slot_lane === {BANK_ID,1'b1} &&
                dut.slot_word === 16'hxxxx && dut.slot === 2 &&
                {dut.attempt,dut.tick,dut.commit,dut.pin_write,dut.stop_evt,
                 dut.push_req,dut.pull_req,dut.block_evt,dut.successor_pc} === '0)
            else $fatal(1,"disabled X word was consumed");
        step();
        assert (dut.tx === 1 && dut.error === 0) else $fatal(1,"X affected neighbor");
        cancel(0);
        write_word(128,16'h5080);
        write_word(129,16'h0001);
        mask = 3;
        $dumpfile("pair.vcd");
        $dumpvars(1,dut);
        prime();
        for (integer e=1; e<=10; e=e+1) begin
            #1;
            if (e==8)
                assert ({dut.slot_word,dut.mem_addr,dut.successor_pc} === {16'h1000,8'd128,7'd0})
                    else $fatal(1,"E8 jump");
            step();
            assert (dut.tx === ((e>=2 && e<6) || e==10)) else $fatal(1,"TX E%0d",e);
            if (e>=7)
                assert (dut.error === (BANK_ID ? 16'h2200 : 16'h0880))
                    else $fatal(1,"timeout mask");
        end
        $dumpoff;
        cancel(0);
        for (integer k=0; k<3; k=k+1) begin
            host_req = 1;
            step();
            host_req = 0;
            cancel(k);
            for (integer phase=1; phase<=5; phase=phase+1) begin
                offer = 3;
                step();
                offer = 0;
                prime();
                repeat (phase-1) step();
                cancel(k);
                assert (dut.tx_count === (k==0 ? 6'b001001 : 6'd0))
                    else $fatal(1,"queue retention");
                prime();
                step();
                #1;
                assert (dut.slot_valid === 1 && dut.slot_lane === {BANK_ID,1'b0} &&
                        dut.slot_pc === 0 && dut.slot_word === 16'h8125)
                    else $fatal(1,"restart");
                cancel(1);
            end
        end
        $display("PASS native bank=%0d cancellations=15",BANK_ID);
        $finish;
    end
endmodule
