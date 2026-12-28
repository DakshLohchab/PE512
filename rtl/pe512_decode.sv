`timescale 1ns/1ps
// Raw fields and encoding legality. No ownership or lane-state dependency.
module pe512_decode (
    input  logic [15:0] word,
    output wire  [3:0]  opcode,
    output wire  [3:0]  delay_field,
    output wire  [7:0]  operand,
    output wire  [4:0]  pin_id,
    output logic        legal
);
    assign {opcode, delay_field, operand} = word;
    assign pin_id = operand[4:0];

    wire input_pin  = pin_id <= 5'd4 || (pin_id >= 5'd10 && pin_id <= 5'd17);
    wire output_pin = pin_id >= 5'd5 && pin_id <= 5'd17;

    always @* begin
        case (opcode)
            4'h0: legal = operand <= 8'd2;
            4'h1, 4'h2, 4'h3: legal = !operand[7];
            4'h4, 4'h6, 4'h7, 4'hd: legal = 1'b1;
            4'h5: legal = operand[6:5] == 2'b00 && input_pin;
            // Only bidirectional pins support RELEASE.
            4'h8: legal = output_pin && (operand[7:5] < 3'd2 ||
                          (operand[7:5] == 3'd2 && pin_id >= 5'd10));
            4'h9: legal = operand[7:6] == 2'b00 && output_pin;
            4'ha: legal = operand[7:6] == 2'b00 && input_pin;
            4'hb, 4'hc, 4'he: legal = operand == 8'd0;
            default: legal = 1'b0;
        endcase
    end
endmodule
