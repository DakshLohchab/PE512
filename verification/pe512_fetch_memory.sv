`timescale 1ns/1ps
// Verification only. The array and read output have no defined power-on value.
module pe512_fetch_memory (
    input  logic        clk,
    input  logic        en,
    input  logic        we,
    input  logic [7:0]  addr,
    input  logic [15:0] wdata,
    output logic [15:0] rdata
);
    logic [15:0] words [0:255];

    always_ff @(posedge clk) begin
        if (en) begin
            if (we)
                words[addr] <= wdata;
            else
                rdata <= words[addr];
        end
    end
endmodule
