`timescale 1ns/1ps
// Stimulus is only raw pins, boot configuration, physical writes and controls.
// Single mixed trace row = settled pre-edge events followed by post-edge state.
module tb_pe512_spi;
    bit clk;
    logic rst_n, ena, boot_run, seed_reply, bank, load, irq_in;
    logic [7:0] ui_in, uio_in, address;
    logic [15:0] data;
    logic [3:0] mask;
    logic [63:0] div, wait_max;
    logic [19:0] jp;
    logic [38:0] owners;
    logic [7:0] od;
    logic [4:0] idle;
    logic idle_write;
    pe512_spi_fixture d(
        .clk(clk),.rst_n(rst_n),.ena(ena),.ui_in(ui_in),.uio_in(uio_in),
        .boot_run(boot_run),.seed_reply(seed_reply),.irq_in(irq_in),.load(load),
        .bank(bank),.address(address),.data(data),.mask(mask),.div(div),.jp(jp),
        .wait_max(wait_max),.owners(owners),.od(od),.idle(idle),.idle_data(idle),
        .idle_write(idle_write),.flush(4'd0)
    );
    integer inputs, outputs, n, rc;
    logic [20:0] stimulus;
    logic [15:0] image [0:511];
    wire [31:0] request_word = d.valid ? d.word : 32'd0;
    wire [15:0] pop_word = |d.pulled ?
        (d.pulled[0] ? d.tx_head[15:0] : d.pulled[1] ? d.tx_head[31:16] :
         d.pulled[2] ? d.tx_head[47:32] : d.tx_head[63:48]) : 16'd0;
    task automatic cycle;
        #8.333 clk = 1;
        #8.333 clk = 0;
    endtask
    initial begin
        inputs=$fopen("stim.hex","r");
        outputs=$fopen("trace.txt","w");
        rc=$fscanf(inputs,"%h %h %h %h %h %h %h %d",mask,div,wait_max,jp,owners,od,idle,n);
        if (rc!=8 || n<1 || n>500000) $fatal(1,"bad stimulus");
        $readmemh("image.hex",image);
        {rst_n,ena,boot_run,seed_reply,irq_in,load,idle_write}=7'b0100000;
        ui_in=4;
        uio_in=0;
        bank=0;
        address=0;
        data=0;
        cycle();
        rst_n=1;
        idle_write=1;
        cycle();
        idle_write=0;
        load=1;
        for (integer i=0;i<512;i=i+1) begin
            {bank,address}=i[8:0];
            data=image[i];
            cycle();
        end
        load=0;
        for (integer j=0;j<n;j=j+1) begin
            if ($fscanf(inputs,"%h",stimulus)!=1) $fatal(1,"missing row");
            {rst_n,ena,boot_run,seed_reply,irq_in,uio_in,ui_in}=stimulus[20:0];
            #7;
            $fwrite(outputs,"%h %h %h %h %h %h %h %h %h %h %h %h %h %h %h %h %h %h %h %h ",
                {d.frame_end,d.valid,d.frame_error,d.field_error},request_word,
                d.slot,d.commit,d.attempt,d.offered,d.polled,d.pulled,d.pushed,
                d.dut.core.rx_data,d.dut.core.tx_credit,pop_word,d.mem_en,d.mem_addr,
                d.successor_pc,d.dut.core.unused_slot_word,d.pin_write,d.error_events,d.pull_req,d.push_req);
            #1.333 clk=1;
            #1;
            $fdisplay(outputs,"%h %h %h %h %h %h %h %h %h %h %h %h %h",
                d.dut.spi.active,d.dut.spi.count,d.uo_out,d.dut.spi.reply,d.pending,
                d.error,d.tx_count,d.rx_count,d.uio_out,d.uio_oe,d.pc,
                d.dut.core.unused_osr,d.dut.core.unused_isr);
            #7.333 clk=0;
        end
        $fclose(outputs);
        $display("PASS replay rows=%0d",n);
        $finish;
    end
    initial #10000000 $fatal(1,"watchdog");
endmodule
