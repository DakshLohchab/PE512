`timescale 1ns/1ps
// Toolchain fixture only. Capture one byte on each enabled rising edge.
module smoke_reg (
    input logic clk, rst_n, enable,
    input logic [7:0] data,
    output logic [7:0] result
);
    always_ff @(posedge clk) begin
        if (!rst_n) result <= '0;
        else if (enable) result <= data;
    end
endmodule
