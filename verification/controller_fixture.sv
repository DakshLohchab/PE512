`timescale 1ns/1ps
// Passive outputs for the native checker. No injection ports.
module controller_fixture(
    input logic clk,rst_n,ena,cold,
    input logic [7:0] ui_in,uio_in,
    output wire [7:0] uo_out,uio_out,uio_oe,
    output wire [3:0] commit,
    output wire [1:0] mem_en,mem_we,
    output wire [31:0] pulses,
    output wire [95:0] before_edge,
    output wire [127:0] after_edge,
    output wire [63:0] osr, isr, tx_head, rx_head,
    output wire [639:0] snapshot
);
    wire [31:0] known, mem_wdata;
    wire [15:0] mem_addr;
    wire [31:0] mem_rdata;
    pe512_controller d(.*);
    pe512_known retention(.*);
    for(genvar b=0;b<2;b++) begin : banks
        pe512_fetch_memory ram(.clk(clk),.en(mem_en[b]),.we(mem_we[b]),
            .addr(mem_addr[8*b +: 8]),.wdata(mem_wdata[16*b +: 16]),.rdata(mem_rdata[16*b +: 16]));
    end
    for(genvar j=0;j<40;j++) begin : observe
        assign snapshot[16*j +: 16]=d.regs[j<8 ? j : j+8];
    end
    assign tx_head=d.tx_head;
    assign rx_head=d.rx_head;
    assign osr=d.core.unused_osr;
    assign isr=d.core.unused_isr;
    assign commit=d.commit;
    assign pulses={d.stop_evt,d.pin_write,d.block_evt,d.done_evt,d.timeout_evt,d.fault_evt,d.attempt,d.tick};
    assign before_edge={
        d.valid ? d.word : 32'd0,
        d.rx_data,d.flush,mem_we,mem_en,d.host_valid,d.defer,d.poll,d.offer,d.halt,d.run,d.valid,d.frame_end,
        d.push_req,d.pull_req,d.pushed,d.pulled,d.polled,d.offered,d.commit,d.slot};
    assign after_edge={known,d.spi.reply,8'd0,d.rx_count,d.tx_count,
        d.pending,d.running[0],d.spi.count,uio_oe,uio_out,uo_out};
    always @(posedge clk) if (rst_n && ena) begin
        assert(d.running[0]==d.running[1]) else $fatal(1,"bank split");
        assert(!((d.legacy_tx || d.legacy_rx) && (d.x_offer || d.x_poll))) else $fatal(1,"arbitration");
        assert(d.host_valid==d.pending && d.returned==d.pending) else $fatal(1,"read return");
        if (|mem_we) begin
            assert(!d.running[0] && d.valid && (d.op==1 || d.op==11) &&
                mem_we==(d.op==11 ? 2 : 1) && mem_addr[8*d.host_bank +: 8]==d.addr &&
                (d.offset==0 || d.offset==d.loaded[8*d.window +: 8])) else $fatal(1,"write eligibility");
        end
    end
endmodule
