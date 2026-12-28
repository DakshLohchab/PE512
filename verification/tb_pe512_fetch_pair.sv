`timescale 1ns/1ps
module tb_pe512_fetch_pair;
    logic clk, rst_n = 0, ena = 1, run = 0, halt = 0;
    logic host_req = 0, host_bank = 0, host_write = 0;
    logic [7:0] host_addr = 0;
    logic [15:0] host_wdata = 0;
    logic [13:0] successor_pc = 0;
    wire [1:0] running, mem_en, mem_we, slot_valid, allowed, host_valid;
    wire [3:0] slot_lane;
    wire [13:0] slot_pc;
    wire [15:0] prime_addr, mem_addr, host_tag;
    wire [31:0] mem_wdata, slot_word, host_word;

    pe512_fetch_pair dut (
        .clk(clk), .rst_n(rst_n), .ena(ena), .run(run), .halt(halt), .mask(4'hf),
        .host_req(host_req), .host_bank(host_bank), .host_write(host_write),
        .host_addr(host_addr), .host_wdata(host_wdata), .successor_pc(successor_pc),
        .running(running), .prime_addr(prime_addr), .mem_en(mem_en), .mem_we(mem_we),
        .mem_addr(mem_addr), .mem_wdata(mem_wdata), .slot_valid(slot_valid),
        .slot_lane(slot_lane), .slot_pc(slot_pc), .slot_word(slot_word),
        .allowed(allowed), .host_valid(host_valid), .host_tag(host_tag), .host_word(host_word)
    );

    initial begin
        clk = 0;
        forever #8.333 clk = ~clk;
    end
    initial #2000 $fatal(1, "native fetch watchdog");

    task automatic write_word(input logic bank, input logic [7:0] addr,
                              input logic [15:0] data);
        @(negedge clk);
        rst_n = 1;
        host_req = 1;
        host_write = 1;
        host_bank = bank;
        host_addr = addr;
        host_wdata = data;
        #1;
        assert (mem_en === (2'b01 << bank) && mem_we === mem_en &&
                mem_addr[8*bank +: 8] === addr && mem_wdata[16*bank +: 16] === data &&
                {host_valid, slot_valid} === 4'b0) else $fatal(1, "host write bank=%b addr=%d", bank, addr);
        @(posedge clk);
    endtask

    task automatic read_word(input logic bank, input logic [7:0] addr,
                             input logic [15:0] expected);
        @(negedge clk);
        host_bank = bank;
        host_addr = addr;
        host_req = 1;
        host_write = 0;
        #1;
        assert (mem_en === (2'b01 << bank) && mem_we === 0 &&
                mem_addr[8*bank +: 8] === addr && host_valid === 0)
            else $fatal(1, "host sample bank=%b addr=%d", bank, addr);
        @(negedge clk);
        host_req = 0;
        #1;
        assert (mem_en === 0 && host_valid === (2'b01 << bank) &&
                host_tag[8*bank +: 8] === addr && host_word[16*bank +: 16] === expected)
            else $fatal(1, "host return bank=%b addr=%d", bank, addr);
    endtask

    // Both ports run together. Compare the old return before the consuming edge.
    task automatic step(input integer n, input logic [13:0] decision,
                        input logic [15:0] sample, input logic [3:0] lanes,
                        input logic [13:0] pcs, input logic [31:0] words,
                        input logic [15:0] prime);
        logic [1:0] fetch, consume;
        @(negedge clk);
        host_req = 0;
        host_write = 0;
        run = n == 0;
        halt = n == 6;
        successor_pc = decision;
        fetch = run || halt ? 2'b00 : 2'b11;
        consume = n >= 2 && !halt ? 2'b11 : 2'b00;
        #1;
        assert ({mem_en,mem_we,slot_valid,allowed,host_valid} ===
                {fetch,2'b00,consume,consume,2'b00}) else $fatal(1, "E%0d control", n);
        if (fetch != 0)
            assert (mem_addr === sample) else $fatal(1, "E%0d address expected=%h got=%h", n, sample, mem_addr);
        if (consume != 0)
            assert ({slot_lane,slot_pc,slot_word} === {lanes,pcs,words})
                else $fatal(1, "E%0d slot expected=%h/%h/%h got=%h/%h/%h",
                            n, lanes, pcs, words, slot_lane, slot_pc, slot_word);
        $display("E%0d en=%b addr=%h valid=%b lanes=%h words=%h", n, mem_en, mem_addr, slot_valid, slot_lane, slot_word);
        @(posedge clk);
        #1;
        assert (running === (halt ? 2'b00 : 2'b11)) else $fatal(1, "E%0d running", n);
        if (!halt)
            assert (prime_addr === prime) else $fatal(1, "E%0d prime expected=%h got=%h", n, prime, prime_addr);
    endtask

    initial begin
        $dumpfile("fetch.vcd");
        $dumpvars(0, tb_pe512_fetch_pair);
        write_word(0, 0, 16'h1025);
        write_word(0, 128, 16'hb000);
        write_word(0, 37, 16'h605a);
        write_word(1, 0, 16'h0100);
        write_word(1, 128, 16'h107f);
        write_word(1, 255, 16'h70c3);
        read_word(0, 0, 16'h1025);
        read_word(1, 255, 16'h70c3);
        step(0, 0, 0, 0, 0, 0, 0);
        step(1, '1, 0, 0, 0, 0, 16'h8080);
        step(2, 37, 16'h8080, 4'b1000, 0, 32'h01001025, 16'h0025);
        step(3, {7'd127,7'd0}, 16'h0025, 4'b1101, 0, 32'h107fb000, 16'hff80);
        step(4, {7'd1,7'd38}, 16'hff80, 4'b1000, 37, 32'h0100605a, 16'h0126);
        step(5, 0, 16'h0126, 4'b1101, {7'd127,7'd0}, 32'h70c3b000, 16'h8080);
        step(6, 0, 0, 0, 0, 0, 0);
        step(0, 0, 0, 0, 0, 0, 0);
        step(1, '1, 0, 0, 0, 0, 16'h8080);
        step(2, 37, 16'h8080, 4'b1000, 0, 32'h01001025, 16'h0025);
        $display("PASS: native fetch pair");
        $finish;
    end
endmodule
