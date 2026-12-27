`timescale 1ns/1ps
// Four words, one synchronous clock domain. See rtl/README.md for the cycle table.
module pe512_fifo (
    input  logic        clk,
    input  logic        rst_n,
    input  logic        flush,

    input  logic        write_req,
    input  logic [15:0] write_data,
    output wire         write_grant,

    input  logic        read_req,
    output wire         read_grant,
    output wire  [15:0] head,        // Consume before the edge only with read_grant.

    output wire         empty,
    output wire         full,
    output logic [2:0]  count,
    output wire  [2:0]  next_count
);
    logic [15:0] words [0:3];
    logic [1:0] read_ptr, write_ptr;
    wire active = rst_n && !flush;

    assign empty = (count == 3'd0);
    assign full  = (count == 3'd4);
    assign head  = words[read_ptr];

    // Each grant uses only the old occupancy. No bypass or space borrowing.
    assign write_grant = active && write_req && !full;
    assign read_grant  = active && read_req && !empty;
    assign next_count  = active ? count + {2'b00, write_grant}
                                        - {2'b00, read_grant} : 3'd0;

    always_ff @(posedge clk) begin
        count <= next_count;
        if (!rst_n || flush) begin
            write_ptr <= 2'd0;
            read_ptr  <= 2'd0;
        end else begin
            if (write_grant) begin
                words[write_ptr] <= write_data;
                write_ptr <= write_ptr + 2'd1;
            end
            if (read_grant) begin
                read_ptr <= read_ptr + 2'd1;
            end
        end
    end
endmodule
