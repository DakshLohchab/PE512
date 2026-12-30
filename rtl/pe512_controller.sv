`timescale 1ns/1ps
// Logical chip. The memory ports and retained prefix lengths are internal
// connections to the two single-port memories, not additional chip pins.
module pe512_controller (
    input logic clk, rst_n, ena,
    input logic [7:0] ui_in, uio_in,
    output wire [7:0] uo_out, uio_out, uio_oe,
    input logic [31:0] known, mem_rdata,
    output wire [1:0] mem_en, mem_we,
    output wire [15:0] mem_addr,
    output wire [31:0] mem_wdata
);
    wire [31:0] word, result;
    wire miso, ready, frame_end, valid, frame_error, field_error, pending, other_valid;
    wire [3:0] op = word[31:28];
    wire [7:0] addr = word[23:16];
    wire [15:0] data = word[15:0];
    wire [3:0] mask = data[3:0];
    wire [1:0] running;
    wire [3:0] enabled, blocked, done, fault, offered, polled;
    wire [11:0] tx_count, rx_count;
    wire [27:0] pc;
    wire [63:0] age;
    wire [15:0] error_events, rx_data;
    wire [2:0] tx_credit;
    wire [7:0] core_uo;
    logic [7:0] od;
    logic [4:0] idle;
    logic [38:0] owners;
    logic [63:0] div, wait_max;
    logic [19:0] jp;
    logic [31:0] loaded;
    logic [14:0] errors;
    wire [3:0] complete;
    wire irq = (|errors) || (|done) || (|rx_count);
    assign uo_out = {core_uo[7:3],irq,ready,miso};

    // The read mux observes live pre-edge state. Only writable fields have storage.
    wire [15:0] regs [0:47];
    assign regs[0] = running[0] ? 16'd2 : 16'd1;
    assign regs[1] = {1'b0,errors};
    assign regs[2] = {8'd0,od};
    assign regs[3] = {11'd0,idle};
    assign regs[4] = {1'b0,owners[14:0]};
    assign regs[5] = {1'b0,owners[29:15]};
    assign regs[6] = {7'd0,owners[38:30]};
    assign regs[7] = 16'h0401;
    for (genvar k=8;k<16;k++) begin : reserved
        assign regs[k]=0;
    end
    for (genvar i=0;i<4;i++) begin : lanes
        localparam integer B = 16+8*i;
        assign complete[i] = loaded[8*i +: 8]==8'd128;
        assign regs[B] = div[16*i +: 16];
        assign regs[B+1] = {11'd0,jp[5*i +: 5]};
        assign regs[B+2] = wait_max[16*i +: 16];
        assign regs[B+3] = {11'd0,blocked[i],fault[i],done[i],enabled[i],complete[i]};
        assign regs[B+4] = {9'd0,rx_count[3*i +: 3],1'b0,tx_count[3*i +: 3]};
        assign regs[B+5] = {8'd0,loaded[8*i +: 8]};
        assign regs[B+6] = {9'd0,pc[7*i +: 7]};
        assign regs[B+7] = age[16*i +: 16];
    end
    wire [1:0] cfg_lane = {addr[5],addr[3]};
    wire lane_reg = addr>=16 && addr<48;
    wire readable = addr<8 || lane_reg;
    wire [15:0] read_value = readable ? regs[addr[5:0]] : 16'd0;
    wire [4:0] owner_ok;
    for (genvar j=0;j<5;j++) begin : check_owner
        assign owner_ok[j]=data[3*j +: 3]<=4;
    end
    logic writable;
    always @* begin
        case (addr)
            2: writable = data<=255;
            3: writable = data<=31;
            4,5: writable = !data[15] && (&owner_ok);
            6: writable = data<=511 && (&owner_ok);
            default: writable = lane_reg && ((addr[2:0]==0 && data>=256) ||
                (addr[2:0]==1 && (data<=4 || (data>=10 && data<=17))) || addr[2:0]==2);
        endcase
    end

    wire host_bank = op==11 || op==12;
    wire [1:0] window = {host_bank,addr[7]};
    wire [7:0] offset = {1'b0,addr[6:0]};
    wire sequential = offset==0 || offset==loaded[8*window +: 8];
    wire mask_ok = addr==0 && data>=1 && data<=15;
    wire halted_only = op==1 || op==2 || op==3 || op==7 || op==9 || op==11 || op==12;
    wire denied = halted_only && running[0];
    logic operands_ok;
    always @* begin
        case (op)
            0,8: operands_ok = addr==0 && data==0;
            1,11: operands_ok = sequential;
            2,12: operands_ok = data==0;
            3: operands_ok = writable;
            4: operands_ok = readable && data==0;
            5: operands_ok = addr<4;
            6: operands_ok = addr<4 && data==0;
            7,9: operands_ok = mask_ok;
            10: operands_ok = addr==0 && !data[15];
            default: operands_ok = 0;
        endcase
    end
    wire accepted = other_valid && !denied && operands_ok;
    wire partial = |(mask & ~complete);
    wire run = other_valid && !running[0] && mask_ok && op==7 && !partial;
    wire halt = other_valid && op==8 && addr==0 && data==0;
    wire [3:0] flush = other_valid && !running[0] && mask_ok && op==9 ? mask : 4'd0;
    wire [14:0] clear_mask = accepted && op==10 ? data[14:0] : 15'd0;
    wire cfg_write = accepted && op==3;
    wire idle_write = other_valid && !running[0] && op==3 && addr==3 && data<=31;
    wire [4:0] idle_data = data[4:0];
    wire host_write = other_valid && !running[0] && sequential && (op==1 || op==11);
    wire defer = other_valid && !running[0] && data==0 && (op==2 || op==12);
    wire host_req = host_write || defer;
    wire [7:0] host_addr = addr;
    wire [15:0] host_wdata = data;
    wire host_valid, reply_bank;
    wire [7:0] host_tag;
    wire [15:0] host_word;
    logic [11:0] metadata;
    logic read_known, read_bank;
    wire returned = pending && host_valid && reply_bank==read_bank && host_tag==metadata[7:0];
    wire [31:0] return_data = {read_known ? 4'd0 : 4'd7,metadata,read_known ? host_word : 16'd0};

    // Legacy commands and D share one arbitration boundary. Admission never
    // feeds a request. Both legacy status bits come from actual grants.
    wire legacy_tx = other_valid && op==5 && addr<4;
    wire legacy_rx = other_valid && op==6 && addr<4 && data==0;
    wire x_offer, x_poll;
    wire [1:0] xt, xr;
    wire [15:0] tx_data;
    wire offer = legacy_tx || x_offer;
    wire poll = legacy_rx || x_poll;
    wire [1:0] tx_lane = legacy_tx ? addr[1:0] : xt;
    wire [1:0] rx_lane = legacy_rx ? addr[1:0] : xr;
    logic [3:0] status;
    always @* begin
        if (denied) status=2;
        else if (!operands_ok) status=3;
        else if (op==5 && !offered[tx_lane]) status=4;
        else if (op==6 && !polled[rx_lane]) status=5;
        else if (op==7 && partial) status=6;
        else status=0;
    end
    wire [15:0] payload = status!=0 ? 16'd0 : op==4 ? read_value : op==6 ? rx_data : 16'd0;
    wire [31:0] response = other_valid ? {status,word[27:16],payload} : result;
    wire [14:0] command_error = other_valid && status!=0 ? 15'd1 << (status-1'b1) : 15'd0;
    wire [14:0] events = error_events[14:0] | command_error |
        {returned && !read_known,11'd0,field_error,1'b0,frame_error};
    always_ff @(posedge clk) begin
        if (!rst_n || !ena) begin
            od<=0;
            idle<=0;
            owners<=0;
            div<={4{16'h0100}};
            jp<=0;
            wait_max<=0;
            loaded<=0;
            metadata<=0;
            read_known<=0;
            read_bank<=0;
            errors<=0;
        end else begin
            errors <= (errors & ~clear_mask) | events;
            if (host_write) loaded[8*window +: 8] <= offset + 8'd1;
            if (defer) begin
                metadata <= word[27:16];
                read_known <= offset < known[8*window +: 8];
                read_bank <= host_bank;
            end
            if (cfg_write) begin
                case (addr)
                    2: od<=data[7:0];
                    3: idle<=idle_data;
                    4: owners[14:0]<=data[14:0];
                    5: owners[29:15]<=data[14:0];
                    6: owners[38:30]<=data[8:0];
                    default: begin
                        if (addr[2:0]==0) div[16*cfg_lane +: 16]<=data;
                        if (addr[2:0]==1) jp[5*cfg_lane +: 5]<=data[4:0];
                        if (addr[2:0]==2) wait_max[16*cfg_lane +: 16]<=data;
                    end
                endcase
            end
        end
    end
    pe512_mgmt_spi spi(.clk(clk),.rst_n(rst_n),.ena(ena),.pins(ui_in[2:0]),
        .miso(miso),.ready(ready),.frame_end(frame_end),.valid(valid),.word(word),
        .frame_error(frame_error),.response(response),.defer(defer),
        .pending(pending),.return_valid(returned),.return_data(return_data));
    pe512_xfer transfer(.valid(valid),.word(word),.other_valid(other_valid),
        .field_error(field_error),.offer(x_offer),.poll(x_poll),.tx_lane(xt),.rx_lane(xr),
        .tx_data(tx_data),.offered(offered),.polled(polled),.tx_credit(tx_credit),
        .rx_data(rx_data),.result(result));
    wire [3:0] pulled,pushed,slot,tick,attempt,commit,stop_evt,fault_evt,timeout_evt,
               block_evt,done_evt,pull_req,push_req,pin_write;
    wire [63:0] tx_head,rx_head;
    wire [11:0] tx_next,rx_next;
    wire [13:0] successor_pc;
    pe512_core core(.uo_out(core_uo),.*);
    wire unused_trace = ^{frame_end,core_uo[2:0],error_events[15],running[1],
        pulled,pushed,slot,tick,attempt,commit,stop_evt,fault_evt,timeout_evt,
        block_evt,done_evt,pull_req,push_req,pin_write,tx_head,rx_head,tx_next,rx_next,successor_pc};
endmodule
