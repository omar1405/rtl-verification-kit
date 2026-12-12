// -----------------------------------------------------------------------------
// axis_protocol_checker: passive AXI4-Stream handshake monitor.
//
// Connect it to any valid/ready link. It only has inputs, so it can watch a
// link inside a design as well as a testbench port. Rules checked on every clock
// with rst low:
//
//   VALID_DROP     tvalid was high with tready low, and tvalid went low
//                  (a source must hold tvalid until the transfer)
//   DATA_UNSTABLE  tdata changed while tvalid was high and tready low
//   LAST_UNSTABLE  tlast changed while tvalid was high and tready low
//   X_CONTROL      tvalid or tready is x or z                      (CHECK_X)
//   X_DATA         tdata or tlast has x or z bits while tvalid=1   (CHECK_X)
//
// The x rules need a 4-state simulator; under Verilator they never fire. Each
// violation prints "TB_ERROR: <NAME>: <RULE>: ..." (the first MAX_REPORT of
// them) and adds one to `errors`.
//
// Parameters
//   DW          width of tdata
//   NAME        name used in the messages
//   MAX_REPORT  violations printed in full; the rest are only counted
//   CHECK_X     1 = check for unknown values
//
// Simulation only.
// -----------------------------------------------------------------------------
`timescale 1ns/1ps

module axis_protocol_checker #(
    parameter DW         = 8,
    parameter NAME       = "axis",
    parameter MAX_REPORT = 8,
    parameter CHECK_X    = 1
) (
    input  wire          clk,
    input  wire          rst,
    input  wire [DW-1:0] tdata,
    input  wire          tvalid,
    input  wire          tready,
    input  wire          tlast,
    output reg  [31:0]   errors
);
    reg          stalled;      // previous cycle: tvalid high, tready low
    reg [DW-1:0] held_data;
    reg          held_last;
    reg [31:0]   reported;

    initial begin
        errors   = 32'd0;
        reported = 32'd0;
        stalled  = 1'b0;
    end

    wire unknown_ctl  = (tvalid !== 1'b0 && tvalid !== 1'b1) ||
                        (tready !== 1'b0 && tready !== 1'b1);
    wire parity       = ^{tlast, tdata};
    wire unknown_data = (parity !== 1'b0 && parity !== 1'b1);

    wire e_drop  = !rst && stalled && (tvalid === 1'b0);
    wire e_data  = !rst && stalled && (tvalid === 1'b1) && (tdata !== held_data);
    wire e_last  = !rst && stalled && (tvalid === 1'b1) && (tlast !== held_last);
    wire e_xctl  = !rst && (CHECK_X != 0) && unknown_ctl;
    wire e_xdata = !rst && (CHECK_X != 0) && (tvalid === 1'b1) && unknown_data;

    wire [31:0] n_new = {31'd0, e_drop} + {31'd0, e_data} + {31'd0, e_last} +
                        {31'd0, e_xctl} + {31'd0, e_xdata};

    always @(posedge clk) begin
        stalled   <= !rst && (tvalid === 1'b1) && (tready === 1'b0);
        held_data <= tdata;
        held_last <= tlast;
        errors    <= errors + n_new;
        if (n_new != 32'd0) begin
            reported <= reported + 32'd1;
            if (reported < MAX_REPORT) begin
                if (e_drop)
                    $display("TB_ERROR: %0s: VALID_DROP: tvalid went low before the transfer (t=%0t)",
                             NAME, $time);
                if (e_data)
                    $display("TB_ERROR: %0s: DATA_UNSTABLE: tdata changed from %h to %h while tready was low (t=%0t)",
                             NAME, held_data, tdata, $time);
                if (e_last)
                    $display("TB_ERROR: %0s: LAST_UNSTABLE: tlast changed from %b to %b while tready was low (t=%0t)",
                             NAME, held_last, tlast, $time);
                if (e_xctl)
                    $display("TB_ERROR: %0s: X_CONTROL: tvalid=%b tready=%b (t=%0t)",
                             NAME, tvalid, tready, $time);
                if (e_xdata)
                    $display("TB_ERROR: %0s: X_DATA: tdata=%h tlast=%b during tvalid (t=%0t)",
                             NAME, tdata, tlast, $time);
            end else if (reported == MAX_REPORT) begin
                $display("TB_INFO: %0s_note=more_protocol_errors_counted_but_not_printed", NAME);
            end
        end
    end
endmodule
