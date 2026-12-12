// -----------------------------------------------------------------------------
// ref_ram: behavioural single-port RAM used to test mem_port_bfm.
//
// Parameters
//   AW, DW   address and data widths
//   LATENCY  clocks from the read being sampled to rdata (1 or 2)
//   BUG      0 = correct. Planted defects, to prove that the BFM notices:
//            1 = bit 0 of the written data is stuck at 0 when addr[2:0] = 5
//            2 = rdata arrives one clock later than LATENCY says
//            3 = a write in the clock right after another write is ignored
// -----------------------------------------------------------------------------
`timescale 1ns/1ps

module ref_ram #(
    parameter AW      = 6,
    parameter DW      = 8,
    parameter LATENCY = 1,
    parameter BUG     = 0
) (
    input  wire          clk,
    input  wire          en,
    input  wire          we,
    input  wire [AW-1:0] addr,
    input  wire [DW-1:0] wdata,
    output wire [DW-1:0] rdata
);
    reg [DW-1:0] mem [0:(1<<AW)-1];
    reg [DW-1:0] q1;
    reg [DW-1:0] q2;
    reg [DW-1:0] q3;
    reg          wrote;       // the previous clock was a write

    // low three address bits = 5, taken at 32 bits so that any AW (also below 3) is legal
    wire stuck   = (BUG == 1) && (({{(32-AW){1'b0}}, addr} & 32'd7) == 32'd5);
    wire ignored = (BUG == 3) && wrote;

    initial begin
        wrote = 1'b0;
    end

    always @(posedge clk) begin
        wrote <= en && we;
        if (en && we && !ignored)
            mem[addr] <= stuck ? ((wdata >> 1) << 1) : wdata;
        if (en && !we)
            q1 <= mem[addr];
        q2 <= q1;
        q3 <= q2;
    end

    localparam DELAY = LATENCY + ((BUG == 2) ? 1 : 0);

    assign rdata = (DELAY == 1) ? q1 : (DELAY == 2) ? q2 : q3;
endmodule
