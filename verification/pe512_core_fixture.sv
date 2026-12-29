`timescale 1ns/1ps
// Accepted controls and decoded host requests only. L0 and bank A occupy low slices.
module pe512_core_fixture (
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
    output logic [15:0] error,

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
    wire [31:0] mem_rdata;
    pe512_core core (.*);

    always_ff @(posedge clk) begin
        if (!rst_n || !ena) error <= 16'd0;
        else error <= error | error_events;
    end
    always @(posedge clk) begin
        if (rst_n && ena) begin
            assert (running[0] == running[1] && (slot == 0 || slot == 5 || slot == 10))
                else $fatal(1,"bank lockstep");
            assert (core.valid != 3) else $fatal(1,"multiple replies");
        end
    end
    for (genvar b=0; b<2; b=b+1) begin : memories
        localparam integer B = b;
        pe512_fetch_memory memory (
            .clk(clk), .en(mem_en[B]), .we(mem_we[B]), .addr(mem_addr[8*B +: 8]),
            .wdata(mem_wdata[16*B +: 16]), .rdata(mem_rdata[16*B +: 16])
        );
        wire [1:0] writes = pin_write[2*B +: 2];
        wire [4:0] pin = core.pin_id[5*B +: 5];
        wire [1:0] writer = core.unused_pin_owner[2*B +: 2];
        wire [1:0] lane = core.unused_slot_lane[2*B +: 2];
        always @(posedge clk) begin
            if (rst_n && ena) begin
                assert (writes != 3 && (writes & ~commit[2*B +: 2]) == 0)
                    else $fatal(1,"invalid write");
                if (|writes) begin
                    assert (pin >= 5 && pin <= 17 && writer == lane &&
                            owners[3*(pin-5) +: 3] == {1'b0,writer} + 3'd1)
                        else $fatal(1,"pin ownership");
                end
                if (core.unused_slot_valid[B])
                    assert (lane[1] == B[0] && core.unused_slot_pc[7*B +: 7] == pc[7*lane +: 7])
                        else $fatal(1,"tag mismatch");
            end
        end
    end
endmodule
