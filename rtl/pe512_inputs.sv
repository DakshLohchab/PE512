`timescale 1ns/1ps
// Only protocol pins enter this domain here. Management inputs are separate.
module pe512_inputs (
    input logic clk, rst_n, ena,
    input logic [4:0] fixed_in,
    input logic [7:0] pad_in,
    output wire [17:0] samples
);
    (* async_reg = "true" *) logic [12:0] stage1, stage2;
    always_ff @(posedge clk) begin
        if (!rst_n || !ena) begin
            stage1 <= 13'd0;
            stage2 <= 13'd0;
        end else begin
            stage1 <= {pad_in, fixed_in};
            stage2 <= stage1;
        end
    end
    assign samples = {stage2[12:5], 5'd0, stage2[4:0]};
endmodule
