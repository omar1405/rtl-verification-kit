// -----------------------------------------------------------------------------
// watchdog: end a simulation that has stopped making progress.
//
// The timer restarts on every clock with `kick` high (tie kick to "a transfer
// happened"). After TIMEOUT clocks without a kick it prints
//
//     TB_ERROR: <NAME>: TIMEOUT: <MSG> (<n> cycles without activity, <m> in total, t=<time>)
//
// and raises `timeout`. With FATAL = 1 it also prints the FAIL summary line and
// calls $finish, so a testbench only has to instantiate it. With FATAL = 0 the
// testbench decides what to do with `timeout` (usually: print its own numbers,
// then call tb_finish).
//
// Parameters
//   TIMEOUT     clocks without a kick before the timeout (+<NAME>_timeout=<n>)
//   MAX_CYCLES  0 = no limit; otherwise also time out after this many clocks in
//               total, whatever kick does
//   NAME, MSG   text of the error line
//   FATAL       1 = print "TB_RESULT: FAIL" and $finish on timeout
//
// Simulation only.
// -----------------------------------------------------------------------------
`timescale 1ns/1ps

module watchdog #(
    parameter TIMEOUT    = 10000,
    parameter MAX_CYCLES = 0,
    parameter NAME       = "watchdog",
    parameter MSG        = "the test did not finish",
    parameter FATAL      = 1
) (
    input  wire clk,
    input  wire rst,
    input  wire kick,
    output reg  timeout
);
    reg [31:0] idle;
    reg [31:0] total;
    reg [31:0] limit;

    initial begin
        limit   = TIMEOUT;
        idle    = 32'd0;
        total   = 32'd0;
        timeout = 1'b0;
        if ($value$plusargs({NAME, "_timeout=%d"}, limit)) begin end
    end

    wire expired = (idle >= limit) || (MAX_CYCLES != 0 && total >= MAX_CYCLES);

    always @(posedge clk) begin
        total <= total + 32'd1;
        idle  <= (rst || kick === 1'b1) ? 32'd0 : idle + 32'd1;
        if (expired && !timeout) begin
            timeout <= 1'b1;
            $display("TB_ERROR: %0s: TIMEOUT: %0s (%0d cycles without activity, %0d in total, t=%0t)",
                     NAME, MSG, idle, total, $time);
            if (FATAL != 0) begin
                $display("TB_RESULT: FAIL checks=0 errors=1");
                $finish;
            end
        end
    end
endmodule
