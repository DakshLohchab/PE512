`timescale 1ns/1ps
module tb_controller;
    bit clk, rst_n, ena=1, cold=1;
    logic [7:0] ui_in=4, uio_in=0;
    wire [7:0] uo_out,uio_out,uio_oe;
    wire [3:0] commit;
    wire [1:0] mem_en,mem_we;
    controller_fixture f(.clk(clk),.rst_n(rst_n),.ena(ena),.cold(cold),
        .ui_in(ui_in),.uio_in(uio_in),.uo_out(uo_out),.uio_out(uio_out),.uio_oe(uio_oe),
        .commit(commit),.mem_en(mem_en),.mem_we(mem_we));
    bit guard_boot;
    always #8 clk=!clk;
    always @(posedge clk) if (guard_boot)
        assert (commit===0 && mem_en===mem_we) else $fatal(1,"unexpected fetch");
    task automatic send(input logic [31:0] cmd,expected,input logic irq);
        logic [31:0] received;
        ui_in=0;
        repeat(8) @(negedge clk);
        for(integer i=31;i>=0;i--) begin
            ui_in={5'd0,1'b0,cmd[i],1'b0};
            repeat(2) @(negedge clk);
            received[i]=uo_out[0];
            ui_in[0]=1;
            repeat(8) @(negedge clk);
            ui_in[0]=0;
            repeat(8) @(negedge clk);
        end
        repeat(8) @(negedge clk);
        ui_in=4;
        repeat(8) @(negedge clk);
        assert(received===expected) else $fatal(1,"cmd=%h expected=%h got=%h",cmd,expected,received);
        assert(uo_out[2:0]==={irq,2'b10}) else $fatal(1,"cmd=%h expected irq=%b got uo=%h",cmd,irq,uo_out);
    endtask
    initial begin
        $dumpfile("boot.vcd");
        $dumpvars(1,tb_controller);
        @(negedge clk);
        assert({uo_out,uio_out,uio_oe}===24'h020000) else $fatal(1,"reset");
        cold=0;
        rst_n=1;
        guard_boot=1;
        send(32'h11001234,0,0);
        send(32'h72000001,32'h01000000,1);
        send(32'h43010000,32'h62000000,1);
        send(32'ha4000020,32'h03010020,0);
        send(0,32'h04000000,0);
        $display("PASS partial boot");
        $finish;
    end
    initial #200000 $fatal(1,"timeout");
endmodule
