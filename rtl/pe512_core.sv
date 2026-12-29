`timescale 1ns/1ps
// Accepted controls and decoded host requests only. L0 and bank A occupy low slices.
module pe512_core (
    input logic clk, rst_n, ena, run, halt,
    input logic [3:0] mask, flush,
    input logic [63:0] div, wait_max,
    input logic [19:0] jp,
    input logic [38:0] owners,
    input logic [7:0] od, ui_in, uio_in,
    input logic [4:0] idle, idle_data,
    input logic idle_write,
    output wire [7:0] uo_out, uio_out, uio_oe,

    input logic host_req, host_write, host_bank,
    input logic [7:0] host_addr,
    input logic [15:0] host_wdata,
    output wire host_valid, reply_bank,
    output wire [7:0] host_tag,
    output wire [15:0] host_word,
    output wire [1:0] mem_en, mem_we,
    output wire [15:0] mem_addr,
    output wire [31:0] mem_wdata,
    input logic [31:0] mem_rdata,

    input logic offer, poll,
    input logic [1:0] tx_lane, rx_lane,
    input logic [15:0] tx_data,
    output wire [3:0] offered, polled, pulled, pushed,
    output wire [63:0] tx_head, rx_head,
    output wire [11:0] tx_count, rx_count, tx_next, rx_next,
    output wire [2:0] tx_credit,
    output wire [15:0] rx_data,

    output wire [1:0] running,
    output wire [3:0] enabled, blocked, done, fault, slot, tick, attempt, commit,
    output wire [3:0] stop_evt, fault_evt, timeout_evt, block_evt, done_evt,
    output wire [3:0] pull_req, push_req, pin_write,
    output wire [27:0] pc,
    output wire [63:0] age,
    output wire [15:0] error_events,
    output wire [13:0] successor_pc
);
    wire [2:0] unused_management = ui_in[2:0];
    wire [17:0] samples;
    wire [4:0] fixed;
    wire [9:0] pin_id;
    wire [3:0] pin_mode, unused_pin_owner;
    wire [1:0] valid;
    wire [15:0] tags;
    wire [31:0] words;
    wire [3:0] offers = {3'd0, offer} << tx_lane;
    wire [3:0] polls = {3'd0, poll} << rx_lane;

    // The response belongs to the previous read, even on an A/B turnaround.
    assign host_valid = |valid;
    assign reply_bank = valid[1];
    assign host_tag = valid[1] ? tags[15:8] : tags[7:0];
    assign host_word = valid[1] ? words[31:16] : words[15:0];
    assign rx_data = (|polled) ? rx_head[16*rx_lane +: 16] : 16'd0;
    assign tx_credit = 3'd4 - tx_next[3*tx_lane +: 3];
    assign error_events = {2'd0, timeout_evt, fault_evt, 6'd0};
    assign uo_out = {fixed, 3'd0};

    pe512_inputs sampler (
        .clk(clk), .rst_n(rst_n), .ena(ena), .fixed_in(ui_in[7:3]),
        .pad_in(uio_in), .samples(samples)
    );
    pe512_pins outputs (
        .clk(clk), .rst_n(rst_n), .ena(ena), .run(run), .halt(halt),
        .idle_write(idle_write), .idle_data(idle_data), .idle(idle),
        .owners(owners), .od(od), .pin_write(pin_write), .pin_id(pin_id),
        .pin_mode(pin_mode), .stop_evt(stop_evt), .fixed(fixed),
        .uio_out(uio_out), .uio_oe(uio_oe)
    );

    // Pair trace nets are observed hierarchically in simulation only.
    wire [31:0] unused_slot_word;
    wire [1:0] unused_slot_valid;
    wire [3:0] unused_slot_lane;
    wire [13:0] unused_slot_pc;
    wire [15:0] unused_prime, unused_delay;
    wire [63:0] unused_push_data, unused_osr, unused_isr;
    wire [31:0] unused_x, unused_y, unused_frac, unused_count;
    for (genvar b=0; b<2; b=b+1) begin : banks
        localparam integer B = b;
        wire selected = host_req && host_bank == B[0];
        pe512_pair #(.BANK_ID(B[0])) pair (
            .clk(clk), .rst_n(rst_n), .ena(ena), .run(run), .halt(halt),
            .mask(mask[2*B +: 2]), .div(div[32*B +: 32]), .jp(jp[10*B +: 10]),
            .wait_max(wait_max[32*B +: 32]), .owners(owners), .samples(samples),
            .running(running[B]), .host_req(selected), .host_write(host_write),
            .host_addr(host_addr), .host_wdata(host_wdata), .host_valid(valid[B]),
            .host_tag(tags[8*B +: 8]), .host_word(words[16*B +: 16]),
            .mem_en(mem_en[B]), .mem_we(mem_we[B]), .mem_addr(mem_addr[8*B +: 8]),
            .mem_wdata(mem_wdata[16*B +: 16]), .mem_rdata(mem_rdata[16*B +: 16]),
            .offer(offers[2*B +: 2]), .poll(polls[2*B +: 2]),
            .flush(flush[2*B +: 2]), .tx_data({2{tx_data}}),
            .offered(offered[2*B +: 2]), .polled(polled[2*B +: 2]),
            .pulled(pulled[2*B +: 2]), .pushed(pushed[2*B +: 2]),
            .tx_head(tx_head[32*B +: 32]), .rx_head(rx_head[32*B +: 32]),
            .tx_count(tx_count[6*B +: 6]), .rx_count(rx_count[6*B +: 6]),
            .tx_next(tx_next[6*B +: 6]), .rx_next(rx_next[6*B +: 6]),
            .pin_write(pin_write[2*B +: 2]), .pin_id(pin_id[5*B +: 5]),
            .pin_mode(pin_mode[2*B +: 2]), .pin_owner(unused_pin_owner[2*B +: 2]),
            .stop_evt(stop_evt[2*B +: 2]), .fault_evt(fault_evt[2*B +: 2]),
            .timeout_evt(timeout_evt[2*B +: 2]), .block_evt(block_evt[2*B +: 2]),
            .done_evt(done_evt[2*B +: 2]), .enabled(enabled[2*B +: 2]),
            .blocked(blocked[2*B +: 2]), .done(done[2*B +: 2]), .fault(fault[2*B +: 2]),
            .pc(pc[14*B +: 14]), .age(age[32*B +: 32]),
            .prime_addr(unused_prime[8*B +: 8]), .slot_valid(unused_slot_valid[B]),
            .slot_lane(unused_slot_lane[2*B +: 2]), .slot_pc(unused_slot_pc[7*B +: 7]),
            .slot_word(unused_slot_word[16*B +: 16]), .successor_pc(successor_pc[7*B +: 7]),
            .slot(slot[2*B +: 2]), .tick(tick[2*B +: 2]), .attempt(attempt[2*B +: 2]),
            .commit(commit[2*B +: 2]), .pull_req(pull_req[2*B +: 2]),
            .push_req(push_req[2*B +: 2]), .push_data(unused_push_data[32*B +: 32]),
            .osr(unused_osr[32*B +: 32]), .isr(unused_isr[32*B +: 32]),
            .x(unused_x[16*B +: 16]), .y(unused_y[16*B +: 16]),
            .frac(unused_frac[16*B +: 16]), .count(unused_count[16*B +: 16]),
            .delay(unused_delay[8*B +: 8])
        );
    end
endmodule
