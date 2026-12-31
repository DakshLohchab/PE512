// Independent shift queue. The optional taps strengthen induction only.
module queue(input clk,reset,flush,w,r,input [15:0] data,
    output good, witness, full_read_fault, output [2:0] level_out,
    output wg,rg,output [15:0] head);
    reg started=0;
    wire rst_n=started && !reset;
    wire active=rst_n && !flush;
    reg [2:0] level;
    reg [63:0] q;
    wire [2:0] count,next_count;
    wire full,empty;
    wire push=active && w && level<4;
    wire pop=active && r && level!=0;
    wire [2:0] left=level-pop;
    wire [2:0] expected=active ? left+push : 0;
    wire [63:0] moved=pop ? (q>>16) : q;
    assign level_out=level;
    reg [3:0] seen;
    wire [1:0] rp,wp;
    wire [63:0] cells;
    pe512_fifo dut(.clk(clk),.rst_n(rst_n),.flush(flush),
        .write_req(w),.read_req(r),.write_data(data),.write_grant(wg),
        .read_grant(rg),.empty(empty),.full(full),.head(head),
        .count(count),.next_count(next_count)
`ifdef TAPS
        ,.rp(rp),.wp(wp),.cells(cells)
`endif
    );
    always @(posedge clk) begin
        started<=1;
        level<=expected;
`ifdef TAPS
        if(!active) seen<=0;
        else seen<=seen | {empty,full,pop && push,push && wp==3};
`endif
        if(!push) q<=moved;
        else case(left)
            0:q<={48'd0,data};
            1:q<={32'd0,data,moved[15:0]};
            2:q<={16'd0,data,moved[31:0]};
            3:q<={data,moved[47:0]};
        endcase
    end
`ifdef TAPS
    wire [63:0] rotated={cells,cells} >> (16*rp);
    wire consistent=wp==((rp+level)&3) &&
        (level<1 || rotated[15:0]==q[15:0]) &&
        (level<2 || rotated[31:16]==q[31:16]) &&
        (level<3 || rotated[47:32]==q[47:32]) &&
        (level<4 || rotated[63:48]==q[63:48]);
    assign witness=started && (&seen);
`else
    wire consistent=1;
    assign witness=0;
`endif
    assign full_read_fault=active && level==4 && w && r && wg && rg;
    assign good=(wg==push && rg==pop && next_count==expected &&
        (!started || (count==level && level<=4 && empty==(level==0) &&
        full==(level==4) && (level==0 || head==q[15:0]) && consistent)));
endmodule
