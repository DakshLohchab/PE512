`timescale 1ns/1ps
// Verification boundary for one pin, one synchronizer and local error events.
module pe512_pair_fixture #(parameter bit BANK_ID = 0) (
    input logic clk, rst_n, ena, run, halt, raw,
    input logic [1:0] mask, offer, poll, flush,
    input logic [31:0] div, wait_max, tx_data,
    input logic [9:0] jp,
    input logic [2:0] owner,
    input logic host_req, host_write,
    input logic [7:0] host_addr,
    input logic [15:0] host_wdata,
    output logic s1, s2, tx,
    output logic [15:0] error,
    output wire running, mem_en, mem_we, host_valid, slot_valid,
    output wire [7:0] mem_addr, prime_addr, host_tag,
    output wire [15:0] mem_wdata, host_word, slot_word, x, y, frac, count,
    output wire [1:0] slot_lane, slot, tick, attempt, commit, enabled, blocked, done, fault,
    output wire [1:0] block_evt, stop_evt, done_evt, fault_evt, timeout_evt,
    output wire [1:0] pull_req, push_req, offered, polled, pulled, pushed,
    output wire [1:0] pin_write, pin_owner, pin_mode,
    output wire [4:0] pin_id,
    output wire [6:0] slot_pc, successor_pc,
    output wire [13:0] pc,
    output wire [31:0] age, osr, isr, tx_head, rx_head, push_data,
    output wire [5:0] tx_count, rx_count, tx_next, rx_next,
    output wire [7:0] delay
);
    wire [15:0] mem_rdata;
    wire [17:0] samples = {17'd0, s2};
    wire [38:0] owners = {36'd0, owner};

    pe512_pair #(.BANK_ID(BANK_ID)) pair (.*);
    pe512_fetch_memory memory (
        .clk(clk), .en(mem_en), .we(mem_we), .addr(mem_addr),
        .wdata(mem_wdata), .rdata(mem_rdata)
    );

    wire [15:0] events = {4'd0, timeout_evt, 2'd0, fault_evt, 6'd0};
    always_ff @(posedge clk) begin
        if (!rst_n || !ena) begin
            s1 <= 0;
            s2 <= 0;
            tx <= 0;
            error <= 0;
        end else begin
            s1 <= raw;
            s2 <= s1;
            error <= error | (BANK_ID ? events << 2 : events);
            if (halt || run || ((|stop_evt) && owner == 3'd1 + slot_lane))
                tx <= 0;
            else if ((|pin_write) && pin_id == 5)
                tx <= pin_mode[0];
        end
    end

    always @(posedge clk) begin
        if (slot_valid) begin
            assert (slot_lane[1] == BANK_ID && slot_pc == (slot_lane[0] ? pc[13:7] : pc[6:0]))
                else $fatal(1, "return tag does not match lane");
        end
    end
endmodule
