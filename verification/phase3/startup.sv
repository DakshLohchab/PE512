`timescale 1ns/1ps
// Only fixture boundary differs between modes. No internal writes or forces.
module startup;
    bit clk, rst_n, ena=1, creation=1;
    logic [7:0] ui=4;
    wire [7:0] uo, data, oe;
    integer policy, frames=0;
    wire cold = policy==0 ? creation : policy==1 ? 1'b0 : (!rst_n || !ena);
    controller_fixture dut(.clk(clk),.rst_n(rst_n),.ena(ena),.cold(cold),
        .ui_in(ui),.uio_in(8'h00),.uo_out(uo),.uio_out(data),.uio_oe(oe));
    always #8 clk=!clk;
    always @(negedge clk) if ($time>16) begin
        if ({data,oe,uo[7:3],dut.commit} !== 25'b0)
            $fatal(1,"unintended output or commit frame=%d",frames);
    end
    task automatic restart(input bit disable_only);
        ui=4; rst_n=disable_only; ena=!disable_only;
        repeat(4) @(negedge clk);
        creation=0; rst_n=1; ena=1;
        repeat(8) @(negedge clk);
        if (uo!==2 || dut.d.pending!==0) $fatal(1,"cancellation/reset");
    endtask
    task automatic send(input logic [31:0] cmd, expected, input integer cancel);
        logic [31:0] reply;
        bit read_cmd;
        read_cmd=cmd[31:28]==2 || cmd[31:28]==12;
        if (uo[1]!==1) $fatal(1,"not ready at %d",frames);
        ui=0;
        repeat(8) @(negedge clk);
        for(integer k=31;k>=0;k--) begin
            ui={6'b0,cmd[k],1'b0};
            repeat(2) @(negedge clk);
            reply[k]=uo[0];
            ui[0]=1; repeat(8) @(negedge clk);
            ui[0]=0; repeat(8) @(negedge clk);
        end
        repeat(8) @(negedge clk);
        ui=4; repeat(3) @(negedge clk);
        if(dut.d.pending!==read_cmd || uo[1]===read_cmd || $isunknown(uo[1]))
            $fatal(1,"E0 pending/ready frame=%d cmd=%h uo=%h",frames,cmd,uo);
        if (cancel!=0) restart(cancel==2);
        else begin
            @(negedge clk);
            if (dut.d.pending!==0 || uo[1]!==1) $fatal(1,"E1 read return");
            repeat(8) @(negedge clk);
        end
        if(frames<10) $display("mode=%d frame=%d cmd=%h MISO=%h known=%h IRQ=%b",policy,frames,cmd,reply,dut.known,uo[2]);
        if(policy==1 && frames==1) begin
            if (!$isunknown(dut.known) || !$isunknown(reply[31:28]) ||
                !$isunknown(reply[15:0]) || !$isunknown(uo[2]) ||
                reply[27:16]!==12'h100) $fatal(1,"negative control escaped");
        end else if(reply!==expected)
            $fatal(1,"frame=%d cmd=%h expected=%h received=%h",frames,cmd,expected,reply);
        frames++;
    endtask
    task automatic read_window(input integer lane,idx, input logic [15:0] value,input bit bad);
        logic [7:0] addr;
        addr=idx+(lane%2)*128;
        send({lane<2?4'h2:4'hc,4'he,addr,16'b0},0,0);
        send(0,{bad?4'h7:4'h0,4'he,addr,value},0);
    endtask
    initial begin
        if(!$value$plusargs("MODE=%d",policy)) $fatal(1,"MODE");
        $dumpfile("reset.vcd"); $dumpvars(0,clk,rst_n,ena,cold,ui,uo,dut.known,dut.d.pending);
        restart(0);
        send(32'h21000000,0,0);
        send(0,32'h71000000,0);
        if(policy==1) begin
            $display("PASS observed uninitialized KNOWN, reply and IRQ");
            $finish;
        end
        if(uo[2]!==1 || dut.known!==0) $fatal(1,"unwritten");
        send(32'h1300a55a,0,0);
        send(32'h24000000,32'h03000000,0);
        send(0,32'h0400a55a,0);
        restart(0);
        send(32'h25000000,0,0);
        send(0,policy==2?32'h75000000:32'h0500a55a,0);
        restart(1);
        send(32'h26000000,0,0);
        send(0,policy==2?32'h76000000:32'h0600a55a,0);
        $dumpoff;
        for(integer j=1;j<=2;j++) begin
            send(32'h21000000,0,j);
            send(0,0,0);
            ui=0;
            repeat(13) begin
                repeat(8) @(negedge clk); ui=3;
                repeat(8) @(negedge clk); ui=0;
            end
            restart(j==2);
            send(0,0,0);
            if (dut.d.loaded!==0 || dut.d.errors!==0) $fatal(1,"interrupted frame");
        end
        if(policy==2) begin
            for(integer l=0;l<4;l++) begin
                reg [7:0] addr;
                reg [3:0] op;
                op=l<2?1:11;
                for(integer i=0;i<128;i++) begin
                    addr=(l%2)*128+i;
                    send({op,4'h3,addr,8'hbb,addr},0,0);
                    send(0,{8'h03,addr,16'b0},0);
                    if(i==1) read_window(l,2,0,1);
                end
                read_window(l,127,{8'hbb,addr},0);
                addr=(l%2)*128;
                send({op,4'h4,addr,16'h7788},0,0);
                send(0,{8'h04,addr,16'b0},0);
                addr=addr+2;
                send({op,4'h5,addr,16'hdead},0,0);
                send(0,{8'h35,addr,16'b0},0);
                read_window(l,0,16'h7788,0);
                read_window(l,2,{8'hbb,addr},0);
                read_window(l,127,{8'hbb,addr[7],7'h7f},0);
            end
            if(dut.known!==32'h80808080 || dut.d.loaded!==32'h01010101) $fatal(1,"prefix");
            send(32'h7100000f,0,0);
            send(0,32'h61000000,0);
            restart(0);
            for(integer l=0;l<4;l++) read_window(l,127,0,1);
        end
        $display("PASS startup mode=%0d frames=%0d",policy,frames);
        $finish;
    end
    initial #15000000 $fatal(1,"watchdog");
endmodule
