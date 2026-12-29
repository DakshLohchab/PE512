`timescale 1ns/1ps
// Two selected queues in isolation. Exercise even the combinations of
// local requests that a single instruction slot cannot issue together.
module tb_pe512_xfer;
    bit clk, rst_n, valid, fill_t, fill_r, pull, push;
    logic [31:0] word;
    wire [31:0] result;
    wire other_valid, field_error, offer, poll, tw, tr, rw, rr;
    wire [1:0] tx_lane, rx_lane;
    wire [15:0] tx_data, th, rh;
    wire [2:0] tc, rc, tn, rn;
    wire [2:0] tx_credit = 3'd4-tn;
    wire [15:0] rx_data = rr ? rh : 16'd0;
    wire [3:0] offered = {3'd0,tw} << tx_lane;
    wire [3:0] polled = {3'd0,rr} << rx_lane;
    logic [15:0] seed;
    pe512_xfer dut (.*);
    pe512_fifo tx(.clk(clk),.rst_n(rst_n),.flush(1'b0),
        .write_req(fill_t || offer),.write_data(fill_t ? seed : tx_data),
        .write_grant(tw),.read_req(pull),.read_grant(tr),.head(th),
        .empty(),.full(),.count(tc),.next_count(tn));
    pe512_fifo rx(.clk(clk),.rst_n(rst_n),.flush(1'b0),
        .write_req(fill_r || push),.write_data(seed+16'h1000),
        .write_grant(rw),.read_req(poll),.read_grant(rr),.head(rh),
        .empty(),.full(),.count(rc),.next_count(rn));
    task automatic cycle;
        #2 clk=1;
        #2 clk=0;
    endtask
    integer n=0, a, b, dt, dr;
    bit ok_t,ok_r,get_t,put_r;
    logic [31:0] expected;
    initial begin
        for (integer pair=0;pair<16;pair++)
        for (integer flags=0;flags<4;flags++)
        for (a=0;a<=4;a++)
        for (b=0;b<=4;b++)
        for (integer local_req=0;local_req<4;local_req++) begin
            rst_n=0;
            valid=0;
            {pull,push}=0;
            cycle();
            rst_n=1;
            for (integer j=0;j<4;j++) begin
                seed=16'h1111+j[15:0];
                fill_t=j<a;
                fill_r=j<b;
                cycle();
            end
            {fill_t,fill_r}=0;
            {pull,push}=local_req[1:0];
            word={8'hda,flags[1:0],pair[3:0],2'b00,flags[1]?16'hbeef:16'd0};
            valid=1;
            #1;
            ok_t=flags[1] && a<4;
            ok_r=flags[0] && b>0;
            get_t=pull && a>0;
            put_r=push && b<4;
            dt=a+ok_t-get_t;
            dr=b+put_r-ok_r;
            expected={8'h0a,ok_t,ok_r,3'd4-dt[2:0],3'd0,ok_r?16'h2111:16'd0};
            assert ({other_valid,field_error,offer,poll,tx_lane,rx_lane,tx_data}
                === {2'd0,flags[1:0],pair[3:0],word[15:0]}) else $fatal(1,"decode %0d",n);
            assert ({tw,rr,tr,rw,tn,rn,result} === {ok_t,ok_r,get_t,put_r,dt[2:0],dr[2:0],expected})
                else $fatal(1,"row %0d req %h t/r %0d/%0d local %b expected %h observed %h",n,word,a,b,local_req,expected,result);
            if (get_t) assert (th===16'h1111) else $fatal(1,"old TX");
            cycle();
            assert (tc===dt[2:0] && rc===dr[2:0]) else $fatal(1,"counts");
            if (dt>0) assert (th===(a>get_t ? 16'h1111+get_t : 16'hbeef)) else $fatal(1,"TX order");
            if (dr>0) assert (rh===(b>ok_r ? 16'h2111+ok_r : 16'h2114)) else $fatal(1,"RX order");
            n=n+1;
        end
        $display("PASS grant table %0d",n);
        $finish;
    end
endmodule
