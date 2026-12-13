// -----------------------------------------------------------------------------
// clk_rst_gen: free-running clock and a synchronous, active-high reset.
//
// Parameters
//   PERIOD      clock period in time units (ns with the timescale below)
//   RST_CYCLES  rising edges for which rst stays high (1 or more)
//
// Ports
//   clk     clock, first rising edge at PERIOD/2
//   rst     high from time 0, released by a rising clock edge
//   cycle   number of rising edges seen with rst low (0 on the first one)
//
// Plusargs
//   +vcd=<file>   dump every signal of the simulation to a VCD file
//
// Simulation only.
// -----------------------------------------------------------------------------
`timescale 1ns/1ps

module clk_rst_gen #(
    parameter PERIOD     = 10,
    parameter RST_CYCLES = 8
) (
    output reg        clk,
    output reg        rst,
    output reg [31:0] cycle
);
    reg [31:0]     count;
    reg [8*512-1:0] vcd_name;

    initial begin
        clk   = 1'b0;
        rst   = 1'b1;
        count = 32'd0;
        cycle = 32'd0;
        if ($value$plusargs("vcd=%s", vcd_name)) begin
            $dumpfile(vcd_name);
            $dumpvars;
        end
    end

    // A simulation clock is driven with a blocking assignment.
    /* verilator lint_off BLKSEQ */
    always #(PERIOD / 2.0) clk = ~clk;
    /* verilator lint_on BLKSEQ */

    always @(posedge clk) begin
        count <= count + 32'd1;
        if (count + 32'd1 >= RST_CYCLES)
            rst <= 1'b0;
        cycle <= rst ? 32'd0 : cycle + 32'd1;
    end
endmodule
