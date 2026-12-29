`timescale 1ns/1ps
// One physical port. Low slices belong to the even lane.
// run, halt and flush are accepted commands. The local mask may be zero.
module pe512_pair #(
    parameter bit BANK_ID = 1'b0
) (
    input  logic clk, rst_n, ena, run, halt,
    input  logic [1:0] mask,
    input  logic [31:0] div, wait_max,
    input  logic [9:0] jp,
    input  logic [17:0] samples,
    input  logic [38:0] owners, // three bits per output, pin 5 first, global ID + 1
    output wire running,

    input  logic host_req, host_write,
    input  logic [7:0] host_addr,
    input  logic [15:0] host_wdata,
    output wire host_valid,
    output wire [7:0] host_tag,
    output wire [15:0] host_word,
    output wire mem_en, mem_we,
    output wire [7:0] mem_addr,
    output wire [15:0] mem_wdata,
    input  logic [15:0] mem_rdata,

    input  logic [1:0] offer, poll, flush,
    input  logic [31:0] tx_data,
    output wire [1:0] offered, polled, pulled, pushed,
    output wire [31:0] tx_head, rx_head,
    output wire [5:0] tx_count, rx_count, tx_next, rx_next,

    output wire [1:0] pin_write, pin_owner, pin_mode,
    output wire [4:0] pin_id,
    output wire [1:0] stop_evt, done_evt, fault_evt, timeout_evt, block_evt,
    output wire [1:0] enabled, blocked, done, fault,
    output wire [13:0] pc,
    output wire [31:0] age,

    // Trace outputs. The parent may leave unused state unconnected.
    output wire [7:0] prime_addr,
    output wire slot_valid,
    output wire [1:0] slot_lane,
    output wire [6:0] slot_pc, successor_pc,
    output wire [15:0] slot_word,
    output wire [1:0] slot, tick, attempt, commit, pull_req, push_req,
    output wire [31:0] push_data, osr, isr,
    output wire [15:0] x, y, frac, count,
    output wire [7:0] delay
);
    wire [6:0] next_pc [0:1];
    wire [1:0] modes [0:1];
    wire [4:0] pins [0:1];

    // The current request targets the opposite window. Only the returning
    // instruction can supply the low seven bits of the next prime.
    wire returning_odd = slot_lane[0];
    assign successor_pc = !slot_valid ? 7'd0 : next_pc[returning_odd];
    assign pin_owner = slot_lane;
    assign pin_id = pins[returning_odd];
    assign pin_mode = modes[returning_odd];

    pe512_fetch_bank #(.BANK_ID(BANK_ID)) bank (
        .clk(clk), .rst_n(rst_n), .ena(ena), .run(run), .halt(halt),
        .successor_pc(successor_pc), .running(running), .prime_addr(prime_addr),
        .host_req(host_req), .host_write(host_write), .host_addr(host_addr),
        .host_wdata(host_wdata), .host_valid(host_valid), .host_tag(host_tag),
        .host_word(host_word), .mem_en(mem_en), .mem_we(mem_we),
        .mem_addr(mem_addr), .mem_wdata(mem_wdata), .mem_rdata(mem_rdata),
        .slot_valid(slot_valid), .slot_lane(slot_lane), .slot_pc(slot_pc),
        .slot_word(slot_word)
    );

    // Decode only the address of a legal access. Pad both selectors so even
    // an unused raw index cannot address outside a vector.
    wire legal;
    wire [3:0] opcode, unused_delay;
    wire [7:0] unused_operand;
    wire [4:0] index;
    pe512_decode access (
        .word(slot_word), .legal(legal), .opcode(opcode), .pin_id(index),
        .operand(unused_operand), .delay_field(unused_delay)
    );
    wire [31:0] inputs_padded = {14'd0, samples};
    wire [95:0] owner_table = {42'd0, owners, 15'd0};
    wire use_pin = slot_valid && legal;
    wire direct_bit = use_pin && (opcode == 4'h5 || opcode == 4'ha) &&
                      inputs_padded[index];
    wire [2:0] owner = use_pin && (opcode == 4'h8 || opcode == 4'h9) ?
                       owner_table[3*index +: 3] : 3'd0;

    for (genvar i = 0; i < 2; i = i+1) begin : lanes
        localparam logic [1:0] ID = {BANK_ID, i[0]};
        wire tx_empty, rx_full, unused_tx_full, unused_rx_empty;
        wire clear = flush[i] && !running && !run && !halt;
        wire queues_live = rst_n && ena;
        wire host_live = !halt && !run;
        wire jp_bit = use_pin && opcode == 4'h4 && inputs_padded[jp[5*i +: 5]];

        pe512_fifo tx (
            .clk(clk), .rst_n(queues_live), .flush(clear),
            .write_req(offer[i] && host_live), .write_data(tx_data[16*i +: 16]),
            .write_grant(offered[i]), .read_req(pull_req[i]), .read_grant(pulled[i]),
            .head(tx_head[16*i +: 16]), .empty(tx_empty), .full(unused_tx_full),
            .count(tx_count[3*i +: 3]), .next_count(tx_next[3*i +: 3])
        );
        pe512_fifo rx (
            .clk(clk), .rst_n(queues_live), .flush(clear),
            .write_req(push_req[i]), .write_data(push_data[16*i +: 16]),
            .write_grant(pushed[i]), .read_req(poll[i] && host_live),
            .read_grant(polled[i]), .head(rx_head[16*i +: 16]),
            .empty(unused_rx_empty), .full(rx_full),
            .count(rx_count[3*i +: 3]), .next_count(rx_next[3*i +: 3])
        );

        pe512_lane #(.LANE_ID(ID)) lane (
            .clk(clk), .rst_n(rst_n), .ena(ena), .run(run),
            .run_enable(mask[i]), .halt(halt),
            .tag_valid(slot_valid), .tag_lane(slot_lane), .tag_pc(slot_pc),
            .word(slot_word), .successor_pc(next_pc[i]),
            .div(div[16*i +: 16]), .wait_max(wait_max[16*i +: 16]),
            .direct_bit(direct_bit), .jp_bit(jp_bit), .owner_ok(owner == 3'd1 + ID),
            .tx_available(!tx_empty), .tx_head(tx_head[16*i +: 16]), .rx_room(!rx_full),
            .pull_req(pull_req[i]), .push_req(push_req[i]), .push_data(push_data[16*i +: 16]),
            .pin_write(pin_write[i]), .pin_id(pins[i]), .pin_mode(modes[i]),
            .done_evt(done_evt[i]), .fault_evt(fault_evt[i]), .timeout_evt(timeout_evt[i]),
            .stop_evt(stop_evt[i]), .block_evt(block_evt[i]), .slot(slot[i]),
            .tick(tick[i]), .attempt(attempt[i]), .commit(commit[i]),
            .pc(pc[7*i +: 7]), .x(x[8*i +: 8]), .y(y[8*i +: 8]),
            .osr(osr[16*i +: 16]), .isr(isr[16*i +: 16]),
            .frac(frac[8*i +: 8]), .count(count[8*i +: 8]), .delay(delay[4*i +: 4]),
            .age(age[16*i +: 16]), .enabled(enabled[i]), .blocked(blocked[i]),
            .done(done[i]), .fault(fault[i])
        );
    end
endmodule
