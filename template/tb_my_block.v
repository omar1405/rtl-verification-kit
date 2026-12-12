// -----------------------------------------------------------------------------
// tb_my_block: testbench template. Copy it, rename it, put your design in the
// middle.
//
//   axis_source --> design under test --> axis_sink (scoreboard + protocol check)
//
// Files, seeds and stall probabilities arrive as plusargs from run_tests.py:
//   +src_file=  +sink_exp=  +sink_out=  +seed=  +src_stall=  +sink_stall=
// -----------------------------------------------------------------------------
`timescale 1ns/1ps

module tb_my_block;
    parameter DW        = 8;
    parameter TIMEOUT   = 4000;    // cycles without a transfer before the run is failed
    parameter DRAIN     = 16;      // idle cycles before the verdict, to catch extra beats

    `include "tb_report.vh"

    wire          clk;
    wire          rst;
    wire [31:0]   cycle;
    wire [DW-1:0] s_tdata;
    wire          s_tvalid;
    wire          s_tready;
    wire          s_tlast;
    wire [DW-1:0] m_tdata;
    wire          m_tvalid;
    wire          m_tready;
    wire          m_tlast;
    wire [31:0]   sent;
    wire [31:0]   beats;
    wire [31:0]   errors;
    wire          src_done;
    wire          sink_done;
    wire          timeout;

    clk_rst_gen u_clk (.clk(clk), .rst(rst), .cycle(cycle));

    axis_source #(.DW(DW), .NAME("src"), .SEED(32'd1)) u_src (
        .clk(clk), .rst(rst),
        .m_tdata(s_tdata), .m_tvalid(s_tvalid), .m_tready(s_tready), .m_tlast(s_tlast),
        .sent(sent), .done(src_done)
    );

    my_block #(.DW(DW)) dut (
        .clk(clk), .rst(rst),
        .s_tdata(s_tdata), .s_tvalid(s_tvalid), .s_tready(s_tready), .s_tlast(s_tlast),
        .m_tdata(m_tdata), .m_tvalid(m_tvalid), .m_tready(m_tready), .m_tlast(m_tlast)
    );

    axis_sink #(.DW(DW), .NAME("sink"), .SEED(32'd2)) u_sink (
        .clk(clk), .rst(rst),
        .s_tdata(m_tdata), .s_tvalid(m_tvalid), .s_tready(m_tready), .s_tlast(m_tlast),
        .beats(beats), .errors(errors), .done(sink_done)
    );

    watchdog #(.TIMEOUT(TIMEOUT), .FATAL(0)) u_watchdog (
        .clk(clk), .rst(rst),
        .kick((s_tvalid && s_tready) || (m_tvalid && m_tready)),
        .timeout(timeout)
    );

    reg [31:0] drain;

    always @(posedge clk) begin
        if (rst) begin
            drain <= 32'd0;
        end else begin
            if (src_done && sink_done)
                drain <= drain + 32'd1;
            if (drain == DRAIN || timeout) begin
                tb_info("cycles", cycle);
                tb_info("sent", sent);
                tb_info("beats", beats);
                tb_check(src_done, "source sent every item");
                tb_check(sink_done, "sink received every expected beat");
                tb_add_checks(beats);
                tb_add_errors(errors);
                tb_add_errors({31'd0, timeout});
                tb_finish;
            end
        end
    end
endmodule
