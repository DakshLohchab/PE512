`timescale 1ns/1ps
// Each physical pin has one owner. Both banks can update distinct pins at once.
module pe512_pins (
    input logic clk, rst_n, ena, run, halt, idle_write,
    input logic [4:0] idle, idle_data,
    input logic [7:0] od,
    input logic [38:0] owners,
    input logic [3:0] stop_evt, pin_write,
    input logic [9:0] pin_id,
    input logic [3:0] pin_mode,
    output logic [4:0] fixed,
    output logic [7:0] uio_out, uio_oe
);
    function automatic logic stopped(input logic [2:0] owner, input logic [3:0] stops);
        case (owner)
            3'd1: stopped = stops[0];
            3'd2: stopped = stops[1];
            3'd3: stopped = stops[2];
            3'd4: stopped = stops[3];
            default: stopped = 1'b0;
        endcase
    endfunction

    for (genvar i=0; i<13; i=i+1) begin : pins
        localparam logic [4:0] ID = 5'(i+5);
        wire stop = stopped(owners[3*i +: 3], stop_evt);
        wire write_a = (|pin_write[1:0]) && pin_id[4:0] == ID;
        wire write_b = (|pin_write[3:2]) && pin_id[9:5] == ID;
        wire [1:0] mode = write_a ? pin_mode[1:0] : pin_mode[3:2];
        if (i<5) begin : dedicated
            always_ff @(posedge clk) begin
                if (!rst_n || !ena) fixed[i] <= 1'b0;
                else if (run || halt) fixed[i] <= idle[i];
                else if (idle_write) fixed[i] <= idle_data[i];
                else if (stop) fixed[i] <= idle[i];
                else if (write_a || write_b) fixed[i] <= mode == 2'd1;
            end
        end else begin : bidirectional
            localparam integer J = i-5;
            wire drive_high = mode == 2'd1 && !od[J];
            always_ff @(posedge clk) begin
                if (!rst_n || !ena || run || halt || stop) begin
                    uio_out[J] <= 1'b0;
                    uio_oe[J] <= 1'b0;
                end else if (write_a || write_b) begin
                    uio_out[J] <= drive_high;
                    uio_oe[J] <= mode == 2'd0 || drive_high;
                end
            end
        end
    end
endmodule
