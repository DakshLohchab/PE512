`timescale 1ns/1ps
module smoke_tb;
    logic clk, rst_n, enable;
    logic [7:0] data, result;
    smoke_reg dut (.*);

    task automatic check(input logic [7:0] expected);
        #5 clk = 1;
        #1 assert (result === expected)
            else $fatal(1, "expected %h, got %h", expected, result);
        #4 clk = 0;
    endtask

    initial begin
        $dumpfile("smoke.vcd");
        $dumpvars(0, smoke_tb);
        clk = 0;
        rst_n = 0;
        enable = 1;
        data = 8'h55;
        check(0);
        rst_n = 1;
        check(8'h55);
        enable = 0;
        data = 8'haa;
        check(8'h55);
        enable = 1;
        check(8'haa);
        $display("PASS: SystemVerilog register smoke test");
        $finish;
    end
endmodule
