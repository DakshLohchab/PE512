`timescale 1ns/1ps
// Verification fixture only. Assume a legal TX0/RX2 XFER at each valid edge.
module pe512_fifo_xfer (
    input  logic        clk,
    input  logic        rst_n,
    input  logic        flush_tx,
    input  logic        flush_rx,

    input  logic        xfer_valid,
    input  logic [31:0] request,
    input  logic        pull_req,
    input  logic        push_req,
    input  logic [15:0] push_data,

    output wire         tx_accepted,
    output wire         rx_valid,
    output wire         pull_accepted,
    output wire         push_accepted,
    output wire  [15:0] tx_head,
    output wire  [15:0] rx_head,
    output wire  [2:0]  tx_count,
    output wire  [2:0]  rx_count,
    output wire  [2:0]  tx_next_count,
    output wire  [2:0]  rx_next_count,
    output wire         tx_empty,
    output wire         tx_full,
    output wire         rx_empty,
    output wire         rx_full,

    output logic        reply_valid,
    output logic [31:0] reply
);
    // Opcode and address were checked upstream. They never enter the reply.
    wire [9:0] unused_header = {request[31:28], request[21:16]};
    wire [2:0] free_tx_after = 3'd4 - tx_next_count;

    pe512_fifo tx0 (
        .clk(clk),
        .rst_n(rst_n),
        .flush(flush_tx),
        .write_req(xfer_valid && request[23]),
        .write_data(request[15:0]),
        .write_grant(tx_accepted),
        .read_req(pull_req),
        .read_grant(pull_accepted),
        .head(tx_head),
        .empty(tx_empty),
        .full(tx_full),
        .count(tx_count),
        .next_count(tx_next_count)
    );

    pe512_fifo rx2 (
        .clk(clk),
        .rst_n(rst_n),
        .flush(flush_rx),
        .write_req(push_req),
        .write_data(push_data),
        .write_grant(push_accepted),
        .read_req(xfer_valid && request[22]),
        .read_grant(rx_valid),
        .head(rx_head),
        .empty(rx_empty),
        .full(rx_full),
        .count(rx_count),
        .next_count(rx_next_count)
    );

    // Register pre-edge grants and RX data with the post-transfer TX credit.
    always_ff @(posedge clk) begin
        if (!rst_n) begin
            reply_valid <= 1'b0;
            reply <= 32'd0;
        end else begin
            reply_valid <= xfer_valid;
            if (xfer_valid) begin
                reply <= {4'h0, request[27:24], tx_accepted, rx_valid,
                          free_tx_after, 3'b000, rx_valid ? rx_head : 16'h0000};
            end
        end
    end
endmodule
