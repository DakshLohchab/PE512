`timescale 1ns/1ps
// Negative control only. Echo each command as success and discard all writes.
module controller_fixture(input clk,rst_n,ena,cold,input [7:0] ui_in,uio_in,
 output [7:0] uo_out,uio_out,uio_oe,output [3:0] commit,output [1:0] mem_en,mem_we);
    wire [31:0] word;
    assign {uo_out[7:2],uio_out,uio_oe,commit,mem_en,mem_we}=0;
    pe512_mgmt_spi spi(.clk(clk),.rst_n(rst_n),.ena(ena),.pins(ui_in[2:0]),
        .word(word),.response({4'b0,word[27:16],16'd0}),.miso(uo_out[0]),
        .ready(uo_out[1]),.defer(1'b0),.return_valid(1'b0),.return_data(32'd0));
endmodule
