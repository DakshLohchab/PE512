`timescale 1ns/1ps
// One bank, two fixed windows. See docs/phase-2-2.md for edge timing.
module pe512_fetch_bank #(
    parameter bit BANK_ID = 1'b0
) (
    input  logic        clk,
    input  logic        rst_n,
    input  logic        ena,
    input  logic        run,
    input  logic        halt,
    input  logic [6:0]  successor_pc,
    output logic        running,
    output logic [7:0]  prime_addr,

    input  logic        host_req,
    input  logic        host_write,
    input  logic [7:0]  host_addr,
    input  logic [15:0] host_wdata,
    output wire         host_valid,
    output wire  [7:0]  host_tag,
    output wire  [15:0] host_word,

    output wire         mem_en,
    output wire         mem_we,
    output wire  [7:0]  mem_addr,
    output wire  [15:0] mem_wdata,
    input  logic [15:0] mem_rdata,

    output wire         slot_valid,
    output wire  [1:0]  slot_lane,
    output wire  [6:0]  slot_pc,
    output wire  [15:0] slot_word
);
    logic fetch_pending, host_pending;
    logic [7:0] read_tag;

    wire clear = !rst_n || !ena || halt;
    wire fetch = !clear && running;
    wire access_host = !clear && !running && !run && host_req;

    assign mem_en    = fetch || access_host;
    assign mem_we    = access_host && host_write;
    assign mem_addr  = running ? prime_addr : host_addr;
    assign mem_wdata = host_wdata;

    // The synchronous memory already holds the previous request's data.
    assign slot_valid = !clear && fetch_pending;
    assign slot_lane  = {BANK_ID, read_tag[7]};
    assign slot_pc    = read_tag[6:0];
    assign slot_word  = mem_rdata;
    assign host_valid = !clear && host_pending;
    assign host_tag   = read_tag;
    assign host_word  = mem_rdata;

    always_ff @(posedge clk) begin
        fetch_pending <= fetch;
        host_pending  <= access_host && !host_write;
        if (mem_en && !mem_we)
            read_tag <= mem_addr;

        if (clear) begin
            running <= 1'b0;
            prime_addr <= 8'd0;
        end else if (!running && run) begin
            running <= 1'b1;
            prime_addr <= 8'd0;
        end else if (running) begin
            // E1 has no returning lane. Prime odd PC zero internally.
            prime_addr <= {~prime_addr[7], fetch_pending ? successor_pc : 7'd0};
        end
    end
endmodule
