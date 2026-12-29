`timescale 1ns/1ps
// Decoded control remains external. The responder must act on other_valid
// before the same core edge, or defer a read until return_valid.
module pe512_managed_core (
    input logic irq_in, defer, return_valid,
    input logic [31:0] response, return_data,
    output wire frame_end, valid, other_valid, frame_error, field_error, pending,
    output wire [31:0] word,
    input logic clk, rst_n, ena, run, halt,
    input logic [3:0] mask, flush,
    input logic [63:0] div, wait_max,
    input logic [19:0] jp,
    input logic [38:0] owners,
    input logic [7:0] od, ui_in, uio_in,
    input logic [4:0] idle, idle_data,
    input logic idle_write,
    output wire [7:0] uo_out, uio_out, uio_oe,

    input logic host_req, host_write, host_bank,
    input logic [7:0] host_addr,
    input logic [15:0] host_wdata,
    output wire host_valid, reply_bank,
    output wire [7:0] host_tag,
    output wire [15:0] host_word,
    output wire [1:0] mem_en, mem_we,
    output wire [15:0] mem_addr,
    output wire [31:0] mem_wdata,
    input logic [31:0] mem_rdata,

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
    wire miso, ready, offer, poll;
    wire [1:0] tx_lane, rx_lane;
    wire [15:0] tx_data;
    wire [31:0] result;
    wire [7:0] core_uo;
    wire [2:0] unused_reserved = core_uo[2:0];

    pe512_mgmt_spi spi (
        .clk(clk), .rst_n(rst_n), .ena(ena), .pins(ui_in[2:0]),
        .miso(miso), .ready(ready), .frame_end(frame_end), .valid(valid),
        .frame_error(frame_error), .word(word), .pending(pending),
        .response(other_valid ? response : result), .defer(other_valid && defer),
        .return_valid(return_valid), .return_data(return_data)
    );
    pe512_xfer transfer (
        .valid(valid), .word(word), .other_valid(other_valid), .field_error(field_error),
        .offer(offer), .poll(poll), .tx_lane(tx_lane), .rx_lane(rx_lane),
        .tx_data(tx_data), .offered(offered), .polled(polled),
        .tx_credit(tx_credit), .rx_data(rx_data), .result(result)
    );
    // Identically named ports preserve the complete core boundary.
    pe512_core core (.uo_out(core_uo), .*);
    assign uo_out = {core_uo[7:3],irq_in,ready,miso};
endmodule
