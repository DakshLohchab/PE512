`timescale 1ns/1ps
// All pulses and word are pre-edge intents. Only registered outputs drive pins.
module pe512_mgmt_spi (
    input logic clk, rst_n, ena,
    input logic [2:0] pins,
    output logic miso, ready,
    output wire frame_end, valid, frame_error,
    output logic [31:0] word,
    input logic [31:0] response,
    input logic defer, return_valid,
    input logic [31:0] return_data,
    output logic pending
);
    (* async_reg = "true" *) logic [2:0] stage1, stage2;
    logic last_cs, last_sclk, active;
    logic [5:0] count;
    logic [31:0] reply;
    wire cs = stage2[2];
    wire sclk = stage2[0];
    wire change = cs != last_cs;
    assign frame_end = rst_n && ena && active && change && cs;
    assign valid = frame_end && count == 6'd32;
    assign frame_error = frame_end && count != 6'd32;
    wire waiting = (pending && !return_valid) || (valid && defer);

    always_ff @(posedge clk) begin
        if (!rst_n || !ena) begin
            stage1 <= 3'b100;
            stage2 <= 3'b100;
            last_cs <= 1'b1;
            last_sclk <= 1'b0;
            active <= 1'b0;
            count <= 6'd0;
            word <= 32'd0;
            miso <= 1'b0;
            ready <= 1'b1;
            pending <= 1'b0;
            reply <= 32'd0;
        end else begin
            stage1 <= pins;
            stage2 <= stage1;
            last_cs <= cs;
            last_sclk <= sclk;
            pending <= waiting;
            ready <= cs && !waiting;
            if (frame_error)
                reply <= 32'h10000000;
            else if (valid && !defer)
                reply <= response;
            else if (pending && return_valid)
                reply <= return_data;

            if (change) begin
                active <= !cs;
                if (!cs) begin
                    count <= 6'd0;
                    word <= 32'd0;
                    miso <= reply[31];
                end else miso <= 1'b0;
            end else if (active && sclk != last_sclk) begin
                if (sclk) begin
                    word <= {word[30:0],stage2[1]};
                    if (count < 6'd33) count <= count + 6'd1;
                end else if (count < 6'd32) begin
                    miso <= reply[5'd31-count[4:0]];
                end
            end
        end
    end
endmodule
