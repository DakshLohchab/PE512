`timescale 1ns/1ps
module tb_pe512_fifo_xfer;
    logic clk = 0;
    logic rst_n = 0;
    logic flush_tx = 0, flush_rx = 0;
    logic xfer_valid = 0, pull_req = 0, push_req = 0;
    logic [31:0] request = 32'hD4080000;
    logic [15:0] push_data = 0;
    wire tx_accepted, rx_valid, pull_accepted, push_accepted;
    wire [15:0] tx_head, rx_head;
    wire [2:0] tx_count, rx_count, tx_next_count, rx_next_count;
    wire tx_empty, tx_full, rx_empty, rx_full;
    wire reply_valid;
    wire [31:0] reply;
    integer cycles = 0;
    wire [3:0] grants = {tx_accepted, rx_valid, pull_accepted, push_accepted};

    pe512_fifo_xfer dut (
        .clk(clk),
        .rst_n(rst_n),
        .flush_tx(flush_tx),
        .flush_rx(flush_rx),
        .xfer_valid(xfer_valid),
        .request(request),
        .pull_req(pull_req),
        .push_req(push_req),
        .push_data(push_data),
        .tx_accepted(tx_accepted),
        .rx_valid(rx_valid),
        .pull_accepted(pull_accepted),
        .push_accepted(push_accepted),
        .tx_head(tx_head),
        .rx_head(rx_head),
        .tx_count(tx_count),
        .rx_count(rx_count),
        .tx_next_count(tx_next_count),
        .rx_next_count(rx_next_count),
        .tx_empty(tx_empty),
        .tx_full(tx_full),
        .rx_empty(rx_empty),
        .rx_full(rx_full),
        .reply_valid(reply_valid),
        .reply(reply)
    );

    always #8.333 clk = ~clk;
    initial #2000 $fatal(1, "FIFO watchdog expired after %0d cycles", cycles);

    // Stimulus bits: rst_n, flush_tx, flush_rx, xfer_valid, pull, push.
    task automatic step(
        input logic [5:0] controls,
        input logic [31:0] word,
        input logic [15:0] data,
        input logic [3:0] expected_grants,
        input logic [2:0] tx_after, rx_after,
        input logic [15:0] pull_word,
        input logic [31:0] pending
    );
        logic [2:0] old_tx, old_rx;
        logic [3:0] sampled;
        @(negedge clk);
        cycles = cycles + 1;
        {rst_n, flush_tx, flush_rx, xfer_valid, pull_req, push_req} = controls;
        request = word;
        push_data = data;
        #1;
        old_tx = tx_count;
        old_rx = rx_count;
        sampled = grants;
        assert (!xfer_valid || (word[31:28] == 4'hD && word[21:16] == 6'h08 &&
                (word[23] || word[15:0] == 0))) else $fatal(1, "Illegal request");
        assert ({grants, tx_next_count, rx_next_count} ===
                {expected_grants, tx_after, rx_after})
            else $fatal(1, "%m cycle=%0d req=%h old=%d/%d expected=%b %d/%d got=%b %d/%d",
                        cycles, word, old_tx, old_rx, expected_grants, tx_after, rx_after,
                        grants, tx_next_count, rx_next_count);
        if (pull_accepted) assert (tx_head === pull_word)
            else $fatal(1, "cycle=%0d TX head expected=%h got=%h", cycles, pull_word, tx_head);
        if (rx_valid) assert (rx_head === pending[15:0])
            else $fatal(1, "cycle=%0d RX head expected=%h got=%h", cycles, pending[15:0], rx_head);
        @(posedge clk);
        #1;
        assert ({tx_count, rx_count, tx_empty, tx_full, rx_empty, rx_full} ===
                {tx_after, rx_after, tx_after == 0, tx_after == 4, rx_after == 0, rx_after == 4})
            else $fatal(1, "cycle=%0d count/flags expected=%d/%d got=%d/%d flags=%b",
                        cycles, tx_after, rx_after, tx_count, rx_count,
                        {tx_empty,tx_full,rx_empty,rx_full});
        assert ({reply_valid,reply} === {rst_n && xfer_valid,pending})
            else $fatal(1, "cycle=%0d req=%h expected=%b/%h got=%b/%h",
                        cycles, word, rst_n && xfer_valid, pending, reply_valid, reply);
        if (rst_n && xfer_valid && word == 32'hD4C8BEEF)
            $display("case=%0d old=%0d/%0d grants=%b final=%0d/%0d free=%0d reply=%08h",
                     old_tx == 0 ? 304 : 400, old_tx, old_rx, sampled,
                     tx_count, rx_count, reply[21:19], reply);
    endtask

    initial begin
        $dumpfile("fifo_xfer.vcd");
        $dumpvars(0, tb_pe512_fifo_xfer);
        step(6'b000111, 32'hD4C8BEEF, 16'h5AC3, 4'b0000, 0, 0, 0, 0);
        step(6'b100111, 32'hD4C8BEEF, 16'h5AC3, 4'b1001, 1, 1, 0, 32'h04980000);
        step(6'b100110, 32'hDF480000, 0, 4'b0110, 0, 0, 16'hBEEF, 32'h0F605AC3);
        step(6'b100100, 32'hD0080000, 0, 4'b0000, 0, 0, 0, 32'h00200000);
        step(6'b000000, 0, 0, 4'b0000, 0, 0, 0, 0);
        step(6'b100101, 32'hD4881101, 16'h2201, 4'b1001, 1, 1, 0, 32'h04980000);
        step(6'b100101, 32'hD4881102, 16'h2202, 4'b1001, 2, 2, 0, 32'h04900000);
        step(6'b100101, 32'hD4881103, 16'h2203, 4'b1001, 3, 3, 0, 32'h04880000);
        step(6'b100101, 32'hD4881104, 16'h2204, 4'b1001, 4, 4, 0, 32'h04800000);
        step(6'b100111, 32'hD4C8BEEF, 16'h5AC3, 4'b0110, 3, 3, 16'h1101, 32'h04482201);
        step(6'b100000, 0, 0, 4'b0000, 3, 3, 0, 32'h04482201);
        step(6'b100111, 32'hD5C8BEEF, 16'h5AC3, 4'b1111, 3, 3, 16'h1102, 32'h05C82202);
        step(6'b110010, 0, 0, 4'b0000, 0, 3, 0, 32'h05C82202);
        step(6'b101001, 0, 1, 4'b0000, 0, 0, 0, 32'h05C82202);
        $display("PASS: native FIFO XFER cycles=%0d", cycles);
        $finish;
    end
endmodule
