`timescale 1ns/1ps
// Short integration tests only. The test drives lane data directly.
module tb_pe512_decode;
    logic clk = 0, rst_n = 0, fetched = 0, enabled = 0;
    logic run = 0, halt = 0, load = 0;
    logic [7:0] load_addr;
    logic [15:0] load_data, manual_word, osr, isr;
    logic tx_offer = 0, rx_poll = 0;
    wire tx_empty, rx_full, tx_grant, rx_grant, pull_grant, push_grant;
    wire [15:0] tx_head, rx_head;
    wire [2:0] tx_count, rx_count;

    wire mem_en, mem_we, slot_valid, running;
    wire [7:0] mem_addr, prime_addr;
    wire [15:0] mem_wdata, mem_rdata, slot_word;
    wire [1:0] slot_lane;
    wire [6:0] slot_pc;
    wire [15:0] word = fetched ? slot_word : manual_word;
    wire [6:0] pc = fetched ? slot_pc : 7'd127;
    wire attempt_valid = enabled && (!fetched || slot_valid);
    wire commit, blocked, fault, done, timeout, pull_req, push_req, pin_write;
    wire [6:0] pc_next;
    wire [7:0] x_next, y_next;
    wire [15:0] osr_next, isr_next, push_data;
    wire [3:0] delay_next;
    wire [7:0] events = {commit, blocked, fault, done, timeout, pull_req, push_req, pin_write};

    wire legal, tx_full, rx_empty, host_valid;
    wire [3:0] opcode, delay_field;
    wire [7:0] operand, unused_host_tag;
    wire [4:0] pin_id;
    wire [1:0] unused_pin_mode;
    wire [2:0] tx_next, rx_next;
    wire [15:0] unused_host_word;

    pe512_decode_fixture dut (
        .attempt_valid(attempt_valid), .word(word), .pc(pc),
        .x(8'h12), .y(8'h34), .osr(osr), .isr(isr),
        .direct_bit(1'b0), .jp_bit(1'b1), .owner_ok(1'b1),
        .tx_available(!tx_empty), .rx_room(!rx_full), .tx_head(tx_head),
        .timeout_if_miss(1'b0),
        .legal(legal), .opcode(opcode), .delay_field(delay_field), .operand(operand), .pin_id(pin_id), .pin_mode(unused_pin_mode),
        .commit(commit), .blocked(blocked), .fault(fault), .done(done), .timeout(timeout),
        .pc_next(pc_next), .x_next(x_next), .y_next(y_next),
        .osr_next(osr_next), .isr_next(isr_next), .delay_next(delay_next),
        .pull_req(pull_req), .push_req(push_req), .push_data(push_data), .pin_write(pin_write)
    );

    pe512_fifo tx (
        .clk(clk), .rst_n(rst_n), .flush(1'b0), .write_req(tx_offer),
        .write_data(16'hbeef), .write_grant(tx_grant),
        .read_req(pull_req), .read_grant(pull_grant), .head(tx_head),
        .empty(tx_empty), .full(tx_full), .count(tx_count), .next_count(tx_next)
    );
    pe512_fifo rx (
        .clk(clk), .rst_n(rst_n), .flush(1'b0), .write_req(push_req),
        .write_data(push_data), .write_grant(push_grant),
        .read_req(rx_poll), .read_grant(rx_grant), .head(rx_head),
        .empty(rx_empty), .full(rx_full), .count(rx_count), .next_count(rx_next)
    );

    pe512_fetch_bank bank (
        .clk(clk), .rst_n(rst_n), .ena(1'b1), .run(run), .halt(halt),
        .successor_pc(pc_next), .running(running), .prime_addr(prime_addr),
        .host_req(load), .host_write(1'b1), .host_addr(load_addr), .host_wdata(load_data),
        .host_valid(host_valid), .host_tag(unused_host_tag), .host_word(unused_host_word),
        .mem_en(mem_en), .mem_we(mem_we), .mem_addr(mem_addr), .mem_wdata(mem_wdata),
        .mem_rdata(mem_rdata), .slot_valid(slot_valid), .slot_lane(slot_lane),
        .slot_pc(slot_pc), .slot_word(slot_word)
    );
    pe512_fetch_memory memory (
        .clk(clk), .en(mem_en), .we(mem_we), .addr(mem_addr),
        .wdata(mem_wdata), .rdata(mem_rdata)
    );

    initial #2000 $fatal(1, "decode watchdog");

    // Enter with settled inputs. Check actual grant agreement before clocking.
    task automatic tick;
        assert ({pull_grant, push_grant} === {pull_req && commit, push_req && commit})
            else $fatal(1, "request and grant disagree for %h", word);
        if (attempt_valid)
            assert (legal && {opcode,delay_field,operand} === word && pin_id === word[4:0])
                else $fatal(1,"decode fields %h",word);
        if (rst_n)
            assert (!host_valid && tx_full === (tx_count == 4) && rx_empty === (rx_count == 0) &&
                    tx_next === tx_count + {2'b0,tx_grant} - {2'b0,pull_grant} &&
                    rx_next === rx_count + {2'b0,push_grant} - {2'b0,rx_grant})
                else $fatal(1,"unexpected memory response or FIFO status");
        #7.333 clk = 1;
        #8.333 clk = 0;
    endtask

    task automatic inactive;
        assert ({events,delay_next} === 12'd0 &&
                {pc_next,x_next,y_next,osr_next,isr_next} === {pc,8'h12,8'h34,osr,isr})
            else $fatal(1, "inactive slot acted word=%h events=%h", word, events);
    endtask

    task automatic store(input logic [7:0] addr, input logic [15:0] data);
        load = 1;
        load_addr = addr;
        load_data = data;
        #1;
        assert ({mem_en,mem_we,mem_addr,mem_wdata} === {2'b11,addr,data})
            else $fatal(1, "host load %d", addr);
        tick();
        load = 0;
    endtask

    task automatic trace(input integer n, input logic [7:0] address,
                         input logic [1:0] lane, input logic [6:0] tag,
                         input logic [15:0] instruction, input logic [7:0] result,
                         input logic [6:0] successor, input logic [7:0] new_x,
                         input logic [7:0] prime);
        #1;
        assert ({mem_en,mem_we,mem_addr,slot_valid,slot_lane,slot_pc,word} ===
                {2'b10,address,1'b1,lane,tag,instruction})
            else $fatal(1,"E%0d bad sample or tag",n);
        assert ({events,pc_next,x_next} === {result,successor,new_x})
            else $fatal(1,"E%0d events=%h pc_next=%d x_next=%h",n,events,pc_next,x_next);
        $display("E%0d sample=%0d lane=%0d pc=%0d word=%h commit=%b blocked=%b next=%0d x=%h",
                 n, mem_addr,slot_lane,slot_pc,word,commit,blocked,pc_next,x_next);
        tick();
        assert (prime_addr === prime) else $fatal(1, "E%0d incorrect prime",n);
    endtask

    logic [15:0] saved;
    initial begin
        if ($test$plusargs("short_fst")) $dumpfile("integration.fst");
        else $dumpfile("decode.vcd");
        $dumpvars(0,tb_pe512_decode);
        osr = 16'h8123;
        isr = 16'h4567;
        manual_word = 16'hxxxx;
        #1;
        assert ($isunknown(word)) else $fatal(1, "requires four-state simulation");
        inactive();
        tick();
        rst_n = 1;

        // A coincident host write cannot bypass an empty TX.
        enabled = 1;
        manual_word = 16'hbf00;
        tx_offer = 1;
        #1;
        assert (tx_empty && tx_grant && !pull_grant && events === 8'h44 &&
                pc_next === 127 && delay_next === 0 && osr_next === osr)
            else $fatal(1,"empty PULL");
        saved = osr_next;
        tick();
        osr = saved;
        tx_offer = 0;
        #1;
        assert (tx_count === 1 && pull_grant && events === 8'h84 &&
                osr_next === 16'hbeef && pc_next === 0 && delay_next === 15)
            else $fatal(1,"PULL retry");
        tick();

        manual_word = 16'hcf00;
        for (integer i = 0; i < 4; i++) begin
            isr = 16'h3000 + i[15:0];
            #1;
            assert (tx_count === 0 && push_grant && push_data === isr && isr_next === 0)
                else $fatal(1,"RX fill");
            tick();
        end
        isr = 16'h5ac3;
        rx_poll = 1;
        #1;
        assert (rx_full && rx_grant && !push_grant && rx_head === 16'h3000 &&
                events === 8'h42 && pc_next === 127 && delay_next === 0 &&
                push_data === isr && isr_next === isr) else $fatal(1,"full PUSH");
        saved = isr_next;
        tick();
        isr = saved;
        rx_poll = 0;
        #1;
        assert (rx_count === 3 && push_grant && events === 8'h82 &&
                push_data === 16'h5ac3 && isr_next === 0 && pc_next === 0 &&
                delay_next === 15) else $fatal(1,"PUSH retry");
        tick();
        enabled = 0;
        rx_poll = 1;
        for (integer i = 1; i <= 4; i++) begin
            #1;
            assert (rx_grant && rx_head === (i == 4 ? 16'h5ac3 : 16'h3000 + i[15:0]))
                else $fatal(1,"RX drain order");
            tick();
        end
        rx_poll = 0;
        $display("PASS: FIFO boundaries and retries");

        fetched = 1;
        store(0,16'h1025);
        store(128,16'hb000);
        store(37,16'h605a);
        enabled = 1;
        run = 1;
        #1;
        assert (!slot_valid && !mem_en && events === 0) else $fatal(1,"E0 RUN");
        tick();
        run = 0;
        #1;
        assert (mem_en && mem_addr === 0 && !slot_valid && events === 0)
            else $fatal(1,"E1 prime");
        tick();
        trace(2,128,0,0,16'h1025,8'h80,37,8'h12,37);
        trace(3,37,1,0,16'hb000,8'h44,0,8'h12,128);
        trace(4,128,0,37,16'h605a,8'h80,38,8'h5a,38);
        enabled = 0;
        #1;
        assert (slot_valid && word === 16'hb000) else $fatal(1,"E5 disabled PULL");
        inactive();
        tick();
        #1;
        assert (slot_valid && slot_pc === 38 && $isunknown(word))
            else $fatal(1,"E6 disabled unwritten return");
        inactive();
        tick();
        enabled = 1;
        halt = 1;
        #1;
        assert (!slot_valid && !mem_en && word === 16'hb000) else $fatal(1,"E7 cancel");
        inactive();
        tick();
        assert (!running) else $fatal(1,"HALT");
        $display("PASS: native decode integration");
        $finish;
    end
endmodule
