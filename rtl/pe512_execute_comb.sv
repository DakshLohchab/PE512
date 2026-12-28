`timescale 1ns/1ps
module pe512_execute_comb (
    input  logic        attempt_valid,
    input  logic [15:0] word,
    input  logic [6:0]  pc,
    input  logic [7:0]  x,
    input  logic [7:0]  y,
    input  logic [15:0] osr,
    input  logic [15:0] isr,
    input  logic        direct_bit,
    input  logic        jp_bit,
    input  logic        owner_ok,
    input  logic        tx_available,
    input  logic        rx_room,
    input  logic [15:0] tx_head,
    input  logic        timeout_if_miss,
    output wire         legal,
    output wire  [3:0]  opcode,
    output wire  [3:0]  delay_field,
    output wire  [7:0]  operand,
    output wire  [4:0]  pin_id,
    output wire         commit,
    output wire         blocked,
    output wire         fault,
    output wire         done,
    output wire         timeout,
    output logic [6:0]  pc_next,
    output logic [7:0]  x_next,
    output logic [7:0]  y_next,
    output logic [15:0] osr_next,
    output logic [15:0] isr_next,
    output wire  [3:0]  delay_next,
    output wire         pull_req,
    output wire         push_req,
    output wire  [15:0] push_data,
    output wire         pin_write,
    output logic [1:0]  pin_mode
);
    pe512_decode decode (
        .word(word), .opcode(opcode), .delay_field(delay_field),
        .operand(operand), .pin_id(pin_id), .legal(legal)
    );

    wire eligible = attempt_valid && legal;
    wire output_op = opcode == 4'h8 || opcode == 4'h9;
    wire wait_miss = eligible && opcode == 4'h5 && direct_bit != operand[7];
    wire explicit_fault = opcode == 4'h0 && operand == 8'd2;

    // Keep requests independent of the FIFO grants, even on blocked attempts.
    assign pull_req  = eligible && opcode == 4'hb;
    assign push_req  = eligible && opcode == 4'hc;
    assign push_data = isr;

    assign timeout = wait_miss && timeout_if_miss;
    assign blocked = (wait_miss && !timeout_if_miss) ||
                     (pull_req && !tx_available) || (push_req && !rx_room);
    assign fault = attempt_valid && (!legal || explicit_fault ||
                                     (output_op && !owner_ok) || timeout);
    assign commit = attempt_valid && !fault && !blocked;
    assign done = commit && opcode == 4'h0 && operand == 8'd1;
    assign pin_write = commit && output_op;
    assign delay_next = commit ? delay_field : 4'd0;

    // Defaults also hold for cancelled or inactive slots carrying unknown data.
    always @* begin
        pc_next  = pc;
        x_next   = x;
        y_next   = y;
        osr_next = osr;
        isr_next = isr;
        pin_mode = 2'b00;

        if (commit) begin
            pc_next = pc + 7'd1;
            case (opcode)
                4'h1: pc_next = operand[6:0];
                4'h2: if (x != 8'd0) begin
                    x_next = x - 8'd1;
                    pc_next = operand[6:0];
                end
                4'h3: if (y != 8'd0) begin
                    y_next = y - 8'd1;
                    pc_next = operand[6:0];
                end
                4'h4: if (jp_bit == operand[7]) pc_next = operand[6:0];
                4'h6: x_next = operand;
                4'h7: y_next = operand;
                4'h8: pin_mode = operand[6:5];
                4'h9: begin
                    pin_mode = {1'b0, operand[5] ? osr[15] : osr[0]};
                    osr_next = operand[5] ? {osr[14:0], 1'b0} : {1'b0, osr[15:1]};
                end
                4'ha: isr_next = operand[5] ? {isr[14:0], direct_bit} :
                                             {direct_bit, isr[15:1]};
                4'hb: osr_next = tx_head;
                4'hc: isr_next = 16'd0;
                4'hd: if (osr[0] == operand[7]) pc_next = operand[6:0];
                4'he: osr_next = {1'b0, osr[15:1]};
                default: begin end // NOP, DONE and matched WAIT only advance.
            endcase
        end
    end
endmodule
