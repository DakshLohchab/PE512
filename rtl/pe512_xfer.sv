`timescale 1ns/1ps
// Decode only a complete command. Grant feedback goes to the reply, never requests.
module pe512_xfer (
    input logic valid,
    input logic [31:0] word,
    output wire other_valid, field_error, offer, poll,
    output wire [1:0] tx_lane, rx_lane,
    output wire [15:0] tx_data,
    input logic [3:0] offered, polled,
    input logic [2:0] tx_credit,
    input logic [15:0] rx_data,
    output wire [31:0] result
);
    wire xfer = valid && word[31:28] == 4'hd;
    wire bad = (|word[17:16]) || (!word[23] && (|word[15:0]));
    assign other_valid = valid && !xfer;
    assign field_error = xfer && bad;
    assign offer = xfer && !bad && word[23];
    assign poll = xfer && !bad && word[22];
    assign tx_lane = word[21:20];
    assign rx_lane = word[19:18];
    assign tx_data = word[15:0];
    assign result = bad ? {4'd3,word[27:24],24'd0} :
                    {4'd0,word[27:24],offered[tx_lane],polled[rx_lane],
                     tx_credit,3'd0,rx_data};
endmodule
