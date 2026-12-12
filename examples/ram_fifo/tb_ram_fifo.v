// -----------------------------------------------------------------------------
// tb_ram_fifo: ram_fifo between an axis_source and an axis_sink.
//
// The Python side (run_tests.py) writes the stimulus and the expected stream
// from the golden model and passes the files, seeds and stall probabilities as
// plusargs. The sink compares every beat and watches the handshake; a second
// protocol checker watches the input link. Compile with -DBUG=<n> to test the
// deliberately broken ram_fifo_bug instead (ram_fifo_bug.v).
// -----------------------------------------------------------------------------
`timescale 1ns/1ps

module tb_ram_fifo;
    parameter DW        = 8;
    parameter DEPTH     = 16;
    parameter OUT_REG   = 0;
    localparam SW       = DW;      // stream widths: source side, sink side
    localparam MW       = DW;
    parameter MAX_ITEMS = 8192;
    parameter TIMEOUT   = 4000;    // cycles without a transfer
    parameter DRAIN     = 16;      // idle cycles before the verdict

    `include "tb_report.vh"

    wire           clk;
    wire           rst;
    wire [31:0]    cycle;
    wire [SW-1:0]  s_tdata;
    wire           s_tvalid;
    wire           s_tready;
    wire           s_tlast;
    wire [MW-1:0]  m_tdata;
    wire           m_tvalid;
    wire           m_tready;
    wire           m_tlast;
    wire [31:0]    sent;
    wire [31:0]    beats;
    wire [31:0]    sink_errors;
    wire [31:0]    in_errors;
    wire           src_done;
    wire           sink_done;
    wire           timeout;
    wire [$clog2(DEPTH+1)-1:0] level;

    clk_rst_gen u_clk (.clk(clk), .rst(rst), .cycle(cycle));

    axis_source #(.DW(SW), .MAX_ITEMS(MAX_ITEMS), .NAME("src"), .SEED(32'd101)) u_src (
        .clk(clk), .rst(rst),
        .m_tdata(s_tdata), .m_tvalid(s_tvalid), .m_tready(s_tready), .m_tlast(s_tlast),
        .sent(sent), .done(src_done)
    );

`ifdef BUG
    ram_fifo_bug #(.DW(DW), .DEPTH(DEPTH), .OUT_REG(OUT_REG), .BUG(`BUG))
`else
    ram_fifo #(.DW(DW), .DEPTH(DEPTH), .OUT_REG(OUT_REG))
`endif
    dut (
        .clk(clk), .rst(rst),
        .s_tdata(s_tdata), .s_tvalid(s_tvalid), .s_tready(s_tready), .s_tlast(s_tlast),
        .m_tdata(m_tdata), .m_tvalid(m_tvalid), .m_tready(m_tready), .m_tlast(m_tlast),
        .level(level)
    );

    axis_sink #(.DW(MW), .MAX_ITEMS(MAX_ITEMS), .NAME("sink"), .SEED(32'd202)) u_sink (
        .clk(clk), .rst(rst),
        .s_tdata(m_tdata), .s_tvalid(m_tvalid), .s_tready(m_tready), .s_tlast(m_tlast),
        .beats(beats), .errors(sink_errors), .done(sink_done)
    );

    // the input link: the source is trusted, but s_tready of the DUT must not be x
    axis_protocol_checker #(.DW(SW), .NAME("input")) u_in_check (
        .clk(clk), .rst(rst),
        .tdata(s_tdata), .tvalid(s_tvalid), .tready(s_tready), .tlast(s_tlast),
        .errors(in_errors)
    );

    watchdog #(.TIMEOUT(TIMEOUT), .FATAL(0), .MSG("no transfer on either side")) u_watchdog (
        .clk(clk), .rst(rst),
        .kick((s_tvalid && s_tready) || (m_tvalid && m_tready)),
        .timeout(timeout)
    );

    reg [31:0] drain;
    reg [31:0] max_level;      // coverage: how full the RAM got
    reg [31:0] full_cycles;    // coverage: cycles with the RAM full

    always @(posedge clk) begin
        if (rst) begin
            drain <= 32'd0;
            max_level   <= 32'd0;
            full_cycles <= 32'd0;
        end else begin
            if ({{(32-$clog2(DEPTH+1)){1'b0}}, level} > max_level)
                max_level <= {{(32-$clog2(DEPTH+1)){1'b0}}, level};
            if ({{(32-$clog2(DEPTH+1)){1'b0}}, level} == DEPTH)
                full_cycles <= full_cycles + 32'd1;
            if (src_done && sink_done)
                drain <= drain + 32'd1;
            if (drain == DRAIN || timeout) begin
                tb_info("cycles", cycle);
                tb_info("sent", sent);
                tb_info("beats", beats);
                tb_info("max_level", max_level);
                tb_info("full_cycles", full_cycles);
                tb_check(src_done, "source sent every item");
                tb_check(sink_done, "sink received every expected beat");
                tb_add_checks(beats);
                tb_add_errors(sink_errors);
                tb_add_errors(in_errors);
                tb_add_errors({31'd0, timeout});
                tb_finish;
            end
        end
    end
endmodule
