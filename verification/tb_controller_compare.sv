`timescale 1ns/1ps
module tb_controller_compare;
    bit clk;
    logic rst_n,ena,cold;
    logic [7:0] ui_in,uio_in;
    wire [95:0] before_edge;
    wire [127:0] after_edge;
    wire [639:0] snapshot;
    controller_fixture fixture(.clk(clk),.rst_n(rst_n),.ena(ena),.cold(cold),
        .ui_in(ui_in),.uio_in(uio_in),.before_edge(before_edge),
        .after_edge(after_edge),.snapshot(snapshot));
    integer file,n,rc;
    logic [19:0] raw;
    logic [95:0] pre;
    logic [127:0] post;
    logic [639:0] regs;
    task automatic mismatch(input string field,input logic [31:0] expected,actual);
        $display("DIFF E%0d %s %08h %08h",n,field,expected,actual);
        $fatal(1,"functional mismatch");
    endtask
    initial begin
        file=$fopen("vectors.txt","r");
        n=0;
        while (!$feof(file)) begin
            rc=$fscanf(file,"%h %h %h %h\n",raw,pre,post,regs);
            if (rc!=4) $fatal(1,"row");
            n++;
            {cold,ena,rst_n,uio_in,ui_in}=raw[18:0];
            #7;
            if (rst_n && ena) begin
                if (before_edge[31:0]!==pre[31:0]) mismatch("actions",pre[31:0],before_edge[31:0]);
                if (before_edge[63:32]!==pre[63:32]) mismatch("control",pre[63:32],before_edge[63:32]);
                if (before_edge[95:64]!==pre[95:64]) mismatch("word",pre[95:64],before_edge[95:64]);
            end
            #1 clk=1;
            #1;
            if (after_edge[31:0]!==post[31:0]) mismatch("pins",post[31:0],after_edge[31:0]);
            if (after_edge[63:32]!==post[63:32]) mismatch("counts",post[63:32],after_edge[63:32]);
            if (after_edge[95:64]!==post[95:64]) mismatch("reply",post[95:64],after_edge[95:64]);
            if (after_edge[127:96]!==post[127:96]) mismatch("known",post[127:96],after_edge[127:96]);
            if (raw[19]) for(integer j=0;j<40;j++)
                if (snapshot[16*j +: 16]!==regs[16*j +: 16])
                    mismatch($sformatf("reg%0d",j),{16'd0,regs[16*j +: 16]},{16'd0,snapshot[16*j +: 16]});
            #7 clk=0;
        end
        $display("PASS %0d",n);
        $finish;
    end
endmodule
