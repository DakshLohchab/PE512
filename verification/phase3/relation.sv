// Each pair has its own one-cycle ROM, identical even program, disjoint pins.
// In the second copy only the odd WAIT level changes. A registered, deliberately
// shared stall can be enabled for the sensitivity check.
module half(input clk,rst_n,run,sample,polarity,inject,
    output [39:0] observation, output timeout, jump, pin_event);
    wire [7:0] addr;
    wire en,wr,valid;
    reg [15:0] ret;
    wire [1:0] lane,commit,update,timed,slots,mode;
    wire [6:0] pc,next_pc;
    wire [4:0] pin_id;
    wire [13:0] pcs;
    reg stall;
    reg [3:0] progress;
    always @(posedge clk) begin
        stall<=rst_n && inject && timed[1];
        if(!rst_n || run) progress<=0;
        else if(commit[0]) progress<=progress+1;
        if(en) case(addr)
            8'h00: ret<=16'h1002; // JMP 2
            8'h02: ret<=16'h8025; // PIN 5 HIGH
            8'h03: ret<=16'h1000; // JMP 0
            8'h80: ret<={8'h50,polarity,7'd0};
            default: ret<=16'h0001;
        endcase
    end
    pe512_pair dut(.clk(clk),.rst_n(rst_n),.ena(!stall || !rst_n),
        .run(run),.halt(1'b0),.mask(2'b11),.div(32'h01000100),
        .wait_max(32'h00030000),.jp(10'b0),.samples({17'b0,sample}),
        .owners(39'h11),.host_req(1'b0),.host_write(1'b0),
        .host_addr(8'b0),.host_wdata(16'b0),.mem_en(en),.mem_we(wr),
        .mem_addr(addr),.mem_rdata(ret),.offer(2'b0),.poll(2'b0),
        .flush(2'b0),.tx_data(32'b0),.slot_valid(valid),.slot_lane(lane),
        .slot_pc(pc),.successor_pc(next_pc),.pc(pcs),.commit(commit),
        .slot(slots),.timeout_evt(timed),.pin_write(update),.pin_id(pin_id),.pin_mode(mode));
    assign timeout=timed[1];
    assign jump=commit[0] && pc==0 && next_pc==2;
    assign pin_event=update[0];
    assign observation={en,wr,en && !addr[7],(en && !addr[7])?addr[6:0]:7'd0,
        valid,valid && lane==0,slots[0],slots[0]?pc:7'd0,pcs[6:0],
        commit[0],update[0],update[0]?{pin_id,mode}:7'b0,progress};
endmodule

module relation(input clk,sample,inject,output good,witness,ta,tb,jump,pin_event,
                output [39:0] left,right);
    reg [4:0] age=0;
    reg saw_timeout=0,saw_branch=0,saw_update=0;
    wire rst_n=age!=0;
    wire run=age==1;
    wire jump_b,pin_b;
    half a(clk,rst_n,run,sample,1'b0,1'b0,left,ta,jump,pin_event);
    half b(clk,rst_n,run,sample,1'b1,inject,right,tb,jump_b,pin_b);
    always @(posedge clk) begin
        if(age!=31) age<=age+1;
        if(tb && !ta) saw_timeout<=1;
        if(jump && jump_b) saw_branch<=1;
        if(saw_timeout && pin_event && pin_b) saw_update<=1;
    end
    assign good=!rst_n || left==right;
    assign witness=saw_timeout && saw_branch && saw_update && jump && jump_b;
endmodule
