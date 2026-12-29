`timescale 1ns/1ps
// Events and successor_pc are pre-edge intents. State changes only at posedge clk.
module pe512_lane #(
    parameter logic [1:0] LANE_ID = 2'd0
) (
    input  logic        clk,
    input  logic        rst_n,
    input  logic        ena,
    input  logic        run,
    input  logic        run_enable,
    input  logic        halt,

    input  logic        tag_valid,
    input  logic [1:0]  tag_lane,
    input  logic [6:0]  tag_pc,
    input  logic [15:0] word,
    output wire  [6:0]  successor_pc,

    input  logic [15:0] div,
    input  logic [15:0] wait_max,
    input  logic        direct_bit,
    input  logic        jp_bit,
    input  logic        owner_ok,
    input  logic        tx_available,
    input  logic [15:0] tx_head,
    input  logic        rx_room,

    output wire         pull_req,
    output wire         push_req,
    output wire  [15:0] push_data,
    output wire         pin_write,
    output wire  [4:0]  pin_id,
    output wire  [1:0]  pin_mode,
    output wire         done_evt,
    output wire         fault_evt,
    output wire         timeout_evt,
    output wire         stop_evt,
    output wire         block_evt,
    output wire         slot,
    output wire         tick,
    output wire         attempt,
    output wire         commit,

    output logic [6:0]  pc,
    output logic [7:0]  x,
    output logic [7:0]  y,
    output logic [15:0] osr,
    output logic [15:0] isr,
    output logic [7:0]  frac,
    output logic [7:0]  count,
    output logic [3:0]  delay,
    output logic [15:0] age,
    output logic        enabled,
    output logic        blocked,
    output logic        done,
    output logic        fault
);
    wire live = slot && enabled && !done && !fault;
    // Preserve the carry until after subtracting one (256 slots reload as 255).
    wire [16:0] div_sum = {1'b0, div} + {9'd0, frac};
    wire [7:0] reload = 8'(div_sum[16:8] - 9'd1);
    wire [16:0] age_inc = {1'b0, age} + 17'd1;
    wire timeout_if_miss = wait_max != 16'd0 && age_inc >= {1'b0, wait_max};

    assign slot = rst_n && ena && !halt && !run && tag_valid && tag_lane == LANE_ID;
    assign tick = live && count == 8'd0;
    assign attempt = tick && delay == 4'd0;

    wire unused_legal;
    wire [3:0] unused_opcode, unused_delay;
    wire [7:0] unused_operand;
    wire [6:0] pc_next;
    wire [7:0] x_next, y_next;
    wire [15:0] osr_next, isr_next;
    wire [3:0] delay_next;

    pe512_execute_comb execute (
        .attempt_valid(attempt), .word(word), .pc(tag_pc), .x(x), .y(y),
        .osr(osr), .isr(isr), .direct_bit(direct_bit), .jp_bit(jp_bit),
        .owner_ok(owner_ok), .tx_available(tx_available), .rx_room(rx_room),
        .tx_head(tx_head), .timeout_if_miss(timeout_if_miss),
        .legal(unused_legal), .opcode(unused_opcode), .delay_field(unused_delay),
        .operand(unused_operand), .pin_id(pin_id), .pin_mode(pin_mode),
        .commit(commit), .blocked(block_evt), .fault(fault_evt),
        .done(done_evt), .timeout(timeout_evt), .pin_write(pin_write),
        .pull_req(pull_req), .push_req(push_req), .push_data(push_data),
        .pc_next(pc_next), .x_next(x_next), .y_next(y_next),
        .osr_next(osr_next), .isr_next(isr_next), .delay_next(delay_next)
    );

    assign stop_evt = done_evt || fault_evt;
    assign successor_pc = commit ? pc_next : pc;

    always_ff @(posedge clk) begin
        if (!rst_n || !ena || (run && !halt)) begin
            enabled <= rst_n && ena && run && run_enable;
            pc <= 7'd0;
            x <= 8'd0;
            y <= 8'd0;
            osr <= 16'd0;
            isr <= 16'd0;
            frac <= 8'd0;
            count <= 8'd0;
            delay <= 4'd0;
            age <= 16'd0;
            blocked <= 1'b0;
            done <= 1'b0;
            fault <= 1'b0;
        end else if (halt) begin
            enabled <= 1'b0;
            blocked <= 1'b0;
            age <= 16'd0;
        end else if (live) begin
            if (!tick) begin
                count <= count - 8'd1;
            end else begin
                frac <= div_sum[7:0];
                count <= reload;
                if (!attempt) begin
                    delay <= delay - 4'd1;
                end else if (commit) begin
                    pc <= pc_next;
                    x <= x_next;
                    y <= y_next;
                    osr <= osr_next;
                    isr <= isr_next;
                    delay <= delay_next;
                    done <= done_evt;
                    blocked <= 1'b0;
                    age <= 16'd0;
                end else if (block_evt) begin
                    blocked <= 1'b1;
                    // The only non-queue block is a WAIT miss.
                    if (!pull_req && !push_req && wait_max != 16'd0)
                        age <= age_inc[15:0];
                end else if (fault_evt) begin
                    fault <= 1'b1;
                    blocked <= 1'b0;
                    age <= 16'd0;
                end
            end
        end
    end
endmodule
