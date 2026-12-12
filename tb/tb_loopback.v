// -----------------------------------------------------------------------------
// tb_loopback: axis_source wired straight to axis_sink.
//
// Self-test of the two BFMs: whatever the source reads from its file must
// arrive at the sink, in order, for every seed and stall setting. The files,
// seeds and stall probabilities come from plusargs, so one build serves many
// runs.
// -----------------------------------------------------------------------------
`timescale 1ns/1ps

module tb_loopback;
    parameter DW         = 8;
    parameter MAX_ITEMS  = 8192;
    parameter TIMEOUT    = 20000;   // cycles without a transfer
    parameter DRAIN      = 8;       // idle cycles before the verdict
    parameter RST_CYCLES = 8;

    `include "tb_report.vh"

    wire          clk;
    wire          rst;
    wire [31:0]   cycle;
    wire [DW-1:0] tdata;
    wire          tvalid;
    wire          tready;
    wire          tlast;
    wire [31:0]   sent;
    wire [31:0]   beats;
    wire [31:0]   sink_errors;
    wire          src_done;
    wire          sink_done;
    wire          timeout;

    clk_rst_gen #(.RST_CYCLES(RST_CYCLES)) u_clk (.clk(clk), .rst(rst), .cycle(cycle));

    axis_source #(.DW(DW), .MAX_ITEMS(MAX_ITEMS), .NAME("src"), .SEED(32'd11)) u_src (
        .clk(clk), .rst(rst),
        .m_tdata(tdata), .m_tvalid(tvalid), .m_tready(tready), .m_tlast(tlast),
        .sent(sent), .done(src_done)
    );

    axis_sink #(.DW(DW), .MAX_ITEMS(MAX_ITEMS), .NAME("sink"), .SEED(32'd22)) u_sink (
        .clk(clk), .rst(rst),
        .s_tdata(tdata), .s_tvalid(tvalid), .s_tready(tready), .s_tlast(tlast),
        .beats(beats), .errors(sink_errors), .done(sink_done)
    );

    watchdog #(.TIMEOUT(TIMEOUT), .FATAL(0), .MSG("loopback stopped")) u_watchdog (
        .clk(clk), .rst(rst), .kick(tvalid && tready), .timeout(timeout)
    );

    // statistics for the tests: how often each side was the one waiting
    reg [31:0] drain;
    reg [31:0] n_valid_low;    // cycles with tvalid low before the source finished
    reg [31:0] n_ready_low;    // cycles with tready low before the sink finished
    reg [31:0] n_active;       // cycles counted for the two numbers above

    always @(posedge clk) begin
        if (rst) begin
            drain       <= 32'd0;
            n_valid_low <= 32'd0;
            n_ready_low <= 32'd0;
            n_active    <= 32'd0;
        end else begin
            if (!src_done) begin
                n_active <= n_active + 32'd1;
                if (!tvalid) n_valid_low <= n_valid_low + 32'd1;
                if (!tready) n_ready_low <= n_ready_low + 32'd1;
            end
            if (src_done && sink_done)
                drain <= drain + 32'd1;
            if (drain == DRAIN || timeout) begin
                tb_info("cycles", cycle);
                tb_info("sent", sent);
                tb_info("beats", beats);
                tb_info("active", n_active);
                tb_info("valid_low", n_valid_low);
                tb_info("ready_low", n_ready_low);
                tb_check(src_done, "source sent every item");
                tb_check(sink_done, "sink received every expected beat");
                tb_add_checks(beats);
                tb_add_errors(sink_errors);
                tb_add_errors({31'd0, timeout});
                tb_finish;
            end
        end
    end
endmodule
