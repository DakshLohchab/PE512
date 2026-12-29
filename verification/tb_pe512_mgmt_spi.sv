`timescale 1ns/1ps
module tb_pe512_mgmt_spi;
    bit clk, rst_n;
    logic ena=1;
    logic [2:0] pins=4;
    wire miso, ready, frame_end, valid, frame_error, pending;
    wire [31:0] word;
    wire [31:0] response = word==32'h0a000000 ? 32'h81234567 : 32'd0;
    pe512_mgmt_spi dut (
        .clk(clk), .rst_n(rst_n), .ena(ena), .pins(pins), .miso(miso),
        .ready(ready), .frame_end(frame_end), .valid(valid), .word(word),
        .frame_error(frame_error), .response(response), .defer(1'b0),
        .return_valid(1'b0), .return_data(32'd0), .pending(pending)
    );
    always #8.333 clk = !clk;
    initial #20000 $fatal(1,"SPI watchdog");
    task automatic hold(input logic [2:0] raw);
        pins=raw;
        repeat (3) begin
            #1;
            assert ({frame_end,valid,frame_error,pending} === 0) else $fatal(1,"spurious end");
            @(negedge clk);
        end
    endtask
    task automatic send(input logic [31:0] w, input logic [31:0] expect_bits);
        hold(0);
        assert (ready===0 && miso===expect_bits[31]) else $fatal(1,"bit31 expected=%b observed=%b",expect_bits[31],miso);
        for (integer i=31;i>=0;i=i-1) begin
            hold({1'b0,w[i],1'b0});
            assert (miso===expect_bits[i]) else $fatal(1,"bit %0d",i);
            hold({1'b0,w[i],1'b1});
            hold({1'b0,w[i],1'b0});
        end
        pins=4;
        repeat (2) begin
            #1;
            assert (!frame_end && !ready && miso===expect_bits[0]) else $fatal(1,"early");
            @(negedge clk);
        end
        #1;
        assert (frame_end && valid && !frame_error && word===w && miso===expect_bits[0])
            else $fatal(1,"completion");
        @(negedge clk);
        assert (ready && !miso && !frame_end) else $fatal(1,"reply");
    endtask
    initial begin
        $dumpfile("transport.vcd");
        $dumpvars(0,tb_pe512_mgmt_spi);
        @(negedge clk);
        rst_n=1;
        hold(3'b1xx);
        hold(4);
        assert ({miso,ready}===2'b01) else $fatal(1,"inactive X");
        send(32'h0a000000,0);
        send(0,32'h81234567);
        $display("PASS tagged NOP and delayed bits 31 through 0");
        $finish;
    end
endmodule
