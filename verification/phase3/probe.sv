`timescale 1ns/1ps
// Only the lifetime policy is selectable. All other extra ports observe the fixture.
module probe(
    input logic clk, rst_n, ena, creation, candidate,
    input logic [7:0] ui_in, uio_in,
    output wire [7:0] uo_out,uio_out,uio_oe,
    output wire [95:0] before_edge,
    output wire [127:0] after_edge,
    output wire [639:0] snapshot,
    output wire [31:0] pulses, tags, known,
    output wire [63:0] isr,osr,tx_head,rx_head,
    output wire [15:0] delays, addresses, sample_word,
    output wire [27:0] pcs,
    output wire [3:0] commit,
    output wire [1:0] mem_en,mem_we,
    output wire [31:0] instructions
);
    wire cold = candidate ? (!rst_n || !ena) : creation;
    controller_fixture f(.*);
    assign tags={2'd0,f.d.core.host_tag,f.d.core.reply_bank,f.d.core.host_valid,
        f.d.core.unused_slot_valid,f.d.core.unused_slot_lane,f.d.core.unused_slot_pc};
    assign addresses=f.mem_addr;
    assign instructions=f.d.core.unused_slot_word;
    assign delays=f.d.core.unused_delay;
    assign pcs=f.d.pc;
    assign known=f.known;
    assign sample_word=f.banks[0].ram.words[0];
endmodule
