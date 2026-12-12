// -----------------------------------------------------------------------------
// tb_protocol_checker: axis_protocol_checker against a misbehaving driver.
//
// bad_axis_driver injects a known number of violations of one kind. The
// checker must report exactly that many, with the right error code; the Python
// test compares the TB_ERROR lines with the "injected" count printed here. With
// +bad_mode=0 the stream is legal and the run must PASS.
// -----------------------------------------------------------------------------
`timescale 1ns/1ps

module tb_protocol_checker;
    parameter DW    = 8;
    parameter ITEMS = 200;

    `include "tb_report.vh"

    wire          clk;
    wire          rst;
    wire [31:0]   cycle;
    wire [DW-1:0] tdata;
    wire          tvalid;
    wire          tlast;
    reg           tready;
    wire          stall;
    wire [31:0]   injected;
    wire [31:0]   sent;
    wire [31:0]   errors;
    wire          done;
    wire          timeout;

    clk_rst_gen u_clk (.clk(clk), .rst(rst), .cycle(cycle));

    bad_axis_driver #(.DW(DW), .ITEMS(ITEMS)) u_driver (
        .clk(clk), .rst(rst),
        .tdata(tdata), .tvalid(tvalid), .tready(tready), .tlast(tlast),
        .injected(injected), .sent(sent), .done(done)
    );

    // a receiver that is not ready about half of the time
    /* verilator lint_off PINCONNECTEMPTY */   // the random word is not needed here
    stall_gen #(.NAME("rx"), .SEED(32'd33), .STALL(128)) u_stall (
        .clk(clk), .stall(stall), .rnd()
    );
    /* verilator lint_on PINCONNECTEMPTY */

    always @(posedge clk)
        tready <= !rst && !stall;

    axis_protocol_checker #(.DW(DW), .NAME("link"), .MAX_REPORT(100000)) u_checker (
        .clk(clk), .rst(rst),
        .tdata(tdata), .tvalid(tvalid), .tready(tready), .tlast(tlast),
        .errors(errors)
    );

    watchdog #(.TIMEOUT(2000), .FATAL(0)) u_watchdog (
        .clk(clk), .rst(rst), .kick(tvalid === 1'b1 && tready), .timeout(timeout)
    );

    reg [31:0] drain;

    always @(posedge clk) begin
        if (rst) begin
            drain <= 32'd0;
        end else begin
            if (done)
                drain <= drain + 32'd1;
            if (drain == 32'd4 || timeout) begin
                tb_info("cycles", cycle);
                tb_info("sent", sent);
                tb_info("injected", injected);
                tb_info("detected", errors);
                tb_check(done, "driver sent every item");
                tb_add_checks(sent);
                tb_add_errors(errors);
                tb_add_errors({31'd0, timeout});
                tb_finish;
            end
        end
    end
endmodule
