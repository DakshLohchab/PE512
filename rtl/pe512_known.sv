`timescale 1ns/1ps
// Retention-domain metadata. cold must coincide with physical memory creation.
// Logical reset and deselection do not invalidate retained words.
module pe512_known (
    input logic clk, cold,
    input logic [1:0] mem_we,
    input logic [15:0] mem_addr,
    output logic [31:0] known
);
    for (genvar i=0;i<4;i++) begin : windows
        wire [7:0] addr = mem_addr[8*(i/2) +: 8];
        wire [7:0] length = {1'b0,addr[6:0]} + 8'd1;
        always_ff @(posedge clk) begin
            if (cold) known[8*i +: 8] <= 0;
            else if (mem_we[i/2] && addr[7]==(i%2==1) && length>known[8*i +: 8])
                known[8*i +: 8] <= length;
        end
    end
endmodule
