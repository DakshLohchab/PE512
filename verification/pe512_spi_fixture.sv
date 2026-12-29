`timescale 1ns/1ps
// Verification only. The boot port is used while halted, never to inject XFER.
module pe512_spi_fixture (
    output wire frame_end, valid, other_valid, frame_error, field_error, pending,
    output wire [31:0] word,
    input logic clk, rst_n, ena, boot_run, seed_reply, irq_in,
    input logic [3:0] mask, flush,
    input logic [63:0] div, wait_max,
    input logic [19:0] jp,
    input logic [38:0] owners,
    input logic [7:0] od, ui_in, uio_in,
    input logic [4:0] idle, idle_data,
    input logic idle_write,
    output wire [7:0] uo_out, uio_out, uio_oe,

    input logic load, bank,
    input logic [7:0] address,
    input logic [15:0] data,
    output wire host_valid, reply_bank,
    output wire [7:0] host_tag,
    output wire [15:0] host_word,
    output wire [1:0] mem_en, mem_we,
    output wire [15:0] mem_addr,
    output wire [31:0] mem_wdata,
    output logic [15:0] error,

    output wire [3:0] offered, polled, pulled, pushed,
    output wire [63:0] tx_head, rx_head,
    output wire [11:0] tx_count, rx_count, tx_next, rx_next,
    output wire [2:0] tx_credit,
    output wire [15:0] rx_data,

    output wire [1:0] running,
    output wire [3:0] enabled, blocked, done, fault, slot, tick, attempt, commit,
    output wire [3:0] stop_evt, fault_evt, timeout_evt, block_evt, done_evt,
    output wire [3:0] pull_req, push_req, pin_write,
    output wire [27:0] pc,
    output wire [63:0] age,
    output wire [15:0] error_events,
    output wire [13:0] successor_pc
);
    wire [31:0] mem_rdata;
    wire [3:0] op = word[31:28];
    wire read_req = other_valid && (op == 2 || op == 12);
    wire run = boot_run || (other_valid && op == 7);
    wire halt = other_valid && op == 8;
    wire [31:0] response = seed_reply ? 32'h80000001 : {4'd0, word[27:16],16'd0};
    logic [11:0] metadata;
    wire [31:0] return_data = {4'd0, metadata, host_word};
    wire [15:0] errors = error_events | {13'd0,field_error,1'b0,frame_error};

    pe512_managed_core dut (
        .host_req(load || read_req), .host_write(load),
        .host_bank(load ? bank : op == 12), .host_addr(load ? address : word[23:16]),
        .host_wdata(data), .mask(boot_run ? mask : word[3:0]),
        .defer(read_req), .return_valid(host_valid), .*
    );
    for (genvar b=0; b<2; b=b+1) begin : memories
        localparam integer B = b;
        pe512_fetch_memory memory (
            .clk(clk), .en(mem_en[B]), .we(mem_we[B]), .addr(mem_addr[8*B +: 8]),
            .wdata(mem_wdata[16*B +: 16]), .rdata(mem_rdata[16*B +: 16])
        );
    end
    always_ff @(posedge clk) begin
        if (!rst_n || !ena) begin
            error <= 0;
            metadata <= 0;
        end else begin
            error <= error | errors;
            if (read_req) metadata <= word[27:16];
        end
    end
    always @(posedge clk) begin
        if (rst_n && ena) begin
            assert (!(frame_error && valid) && (frame_error || valid) == frame_end)
                else $fatal(1,"frame classification");
            assert (slot == 0 || slot == 5 || slot == 10) else $fatal(1,"slot");
            if (host_valid) assert (pending && host_tag == metadata[7:0])
                else $fatal(1,"read metadata");
        end
    end
endmodule
