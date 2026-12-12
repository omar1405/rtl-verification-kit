// -----------------------------------------------------------------------------
// tb_watchdog: the watchdog must end a simulation that stops making progress.
//
// A counter kicks the watchdog every fourth cycle until cycle KICK_UNTIL
// (+kick_until=<n>), then goes quiet. With FATAL = 1 the watchdog itself
// prints the FAIL line and finishes; with FATAL = 0 this testbench does. If the
// watchdog never fires the run ends at cycle GIVE_UP with a PASS line, which the
// Python test treats as the failure of the watchdog.
// -----------------------------------------------------------------------------
`timescale 1ns/1ps

module tb_watchdog;
    parameter TIMEOUT    = 100;
    parameter MAX_CYCLES = 0;
    parameter FATAL      = 1;
    parameter GIVE_UP    = 5000;

    `include "tb_report.vh"

    wire        clk;
    wire        rst;
    wire [31:0] cycle;
    wire        timeout;
    reg  [31:0] kick_until;

    initial begin
        kick_until = 32'd0;
        if ($value$plusargs("kick_until=%d", kick_until)) begin end
    end

    clk_rst_gen u_clk (.clk(clk), .rst(rst), .cycle(cycle));

    wire kick = !rst && (cycle < kick_until) && (cycle[1:0] == 2'd0);

    watchdog #(.TIMEOUT(TIMEOUT), .MAX_CYCLES(MAX_CYCLES), .FATAL(FATAL), .NAME("wd"),
               .MSG("nothing is happening")) u_watchdog (
        .clk(clk), .rst(rst), .kick(kick), .timeout(timeout)
    );

    always @(posedge clk) begin
        if (!rst) begin
            if (timeout) begin
                tb_info("timeout_cycle", cycle);
                tb_add_errors(32'd1);
                tb_finish;
            end else if (cycle == GIVE_UP) begin
                tb_info("gave_up", cycle);
                tb_finish;
            end
        end
    end
endmodule
