`timescale 1ns/1ps
// Verification fixture. Low slices are A, high slices B. Host traffic is one-hot.
module pe512_fetch_pair (
    input  logic        clk,
    input  logic        rst_n,
    input  logic        ena,
    input  logic        run,
    input  logic        halt,
    input  logic [3:0]  mask,
    input  logic [13:0] successor_pc,
    input  logic        host_req,
    input  logic        host_bank,
    input  logic        host_write,
    input  logic [7:0]  host_addr,
    input  logic [15:0] host_wdata,

    output wire  [1:0]  running,
    output wire  [15:0] prime_addr,
    output wire  [1:0]  mem_en,
    output wire  [1:0]  mem_we,
    output wire  [15:0] mem_addr,
    output wire  [31:0] mem_wdata,
    output wire  [1:0]  slot_valid,
    output wire  [3:0]  slot_lane,
    output wire  [13:0] slot_pc,
    output wire  [31:0] slot_word,
    output wire  [1:0]  allowed,
    output wire  [1:0]  host_valid,
    output wire  [15:0] host_tag,
    output wire  [31:0] host_word
);
    logic [3:0] active_mask;
    always_ff @(posedge clk) begin
        if (!rst_n || !ena || halt)
            active_mask <= 4'd0;
        else if (run && !running[0])
            active_mask <= mask;
    end

    for (genvar j = 0; j < 2; j++) begin : banks
        localparam bit ID = (j == 1);
        wire [15:0] rdata;
        assign allowed[j] = slot_valid[j] && active_mask[slot_lane[2*j +: 2]];

        pe512_fetch_bank #(.BANK_ID(ID)) scheduler (
            .clk(clk), .rst_n(rst_n), .ena(ena), .run(run), .halt(halt),
            .successor_pc(successor_pc[7*j +: 7]),
            .running(running[j]), .prime_addr(prime_addr[8*j +: 8]),
            .host_req(host_req && host_bank == ID),
            .host_write(host_write), .host_addr(host_addr), .host_wdata(host_wdata),
            .host_valid(host_valid[j]), .host_tag(host_tag[8*j +: 8]),
            .host_word(host_word[16*j +: 16]),
            .mem_en(mem_en[j]), .mem_we(mem_we[j]), .mem_addr(mem_addr[8*j +: 8]),
            .mem_wdata(mem_wdata[16*j +: 16]), .mem_rdata(rdata),
            .slot_valid(slot_valid[j]), .slot_lane(slot_lane[2*j +: 2]),
            .slot_pc(slot_pc[7*j +: 7]), .slot_word(slot_word[16*j +: 16])
        );

        pe512_fetch_memory memory (
            .clk(clk), .en(mem_en[j]), .we(mem_we[j]), .addr(mem_addr[8*j +: 8]),
            .wdata(mem_wdata[16*j +: 16]), .rdata(rdata)
        );
    end
endmodule
