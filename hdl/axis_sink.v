// -----------------------------------------------------------------------------
// axis_sink: receive an AXI4-Stream with random backpressure and check it.
//
// tready comes from a seeded generator (see stall_gen.v) and does not depend on
// tvalid, so the design under test sees ready-before-valid, valid-before-ready
// and both together. Every accepted beat is
//
//   - compared with the expected vector file ({tlast, tdata} per line, written
//     by rtlkit.write_stream): DATA_MISMATCH, LAST_MISMATCH (tlast in the wrong
//     place) or EXTRA_BEAT (more beats than expected). Each error line gives
//     the beat index, the expected word and the actual word; the first line
//     printed is the first mismatch.
//   - written to the output file, in the same format, for checks in Python.
//
// Both files are optional. The link is also watched by an
// axis_protocol_checker (VALID_DROP, DATA_UNSTABLE, LAST_UNSTABLE, X_*).
// Error lines start with "TB_ERROR: <NAME>:".
//
// Parameters
//   DW          width of tdata
//   MAX_ITEMS   largest number of expected items (2 or more)
//   NAME        name in messages and plusargs
//   EXP_FILE    expected stream; "" = no comparison   (+<NAME>_exp=<path>)
//   OUT_FILE    record of received beats; "" = none   (+<NAME>_out=<path>)
//   TIME_FILE   cycle number of every beat, decimal   (+<NAME>_times=<path>)
//   COUNT       without EXP_FILE: beats to wait for before `done` (+<NAME>_count=<n>)
//   SEED        stall seed, different for every BFM   (+<NAME>_seed=<n>, +seed=<n>)
//   STALL       0..255: probability/256 that tready is low (+<NAME>_stall=<n>)
//   BURST       0: independent; N: decisions held 1..N cycles (+<NAME>_burst=<n>)
//   MAX_REPORT  mismatching beats printed in full; the rest are only counted
//   PROTOCOL    1 = include the protocol checker
//
// Ports
//   s_t*     the stream (s_tready registered)
//   beats    beats received so far
//   errors   scoreboard errors plus protocol errors so far
//   done     with EXP_FILE: all expected beats received; otherwise COUNT beats
//
// A testbench normally ends when the source and the sink are done, waits a few
// more cycles so that extra beats are caught, then adds `errors` to its report.
// Missing beats show up as a watchdog timeout with done low.
//
// Simulation only.
// -----------------------------------------------------------------------------
`timescale 1ns/1ps

module axis_sink #(
    parameter        DW         = 8,
    parameter        MAX_ITEMS  = 65536,
    parameter        NAME       = "sink",
    parameter        EXP_FILE   = "",
    parameter        OUT_FILE   = "",
    parameter        TIME_FILE  = "",
    parameter        COUNT      = 0,
    parameter [31:0] SEED       = 32'd2,
    parameter        STALL      = 0,
    parameter        BURST      = 0,
    parameter        MAX_REPORT = 8,
    parameter        PROTOCOL   = 1
) (
    input  wire          clk,
    input  wire          rst,
    input  wire [DW-1:0] s_tdata,
    input  wire          s_tvalid,
    output reg           s_tready,
    input  wire          s_tlast,
    output reg  [31:0]   beats,
    output wire [31:0]   errors,
    output wire          done
);
    localparam IW = $clog2(MAX_ITEMS);

    reg [DW:0]       mem [0:MAX_ITEMS-1];
    reg [8*512-1:0]  exp_name;
    reg [8*512-1:0]  out_name;
    reg [8*512-1:0]  time_name;
    /* verilator lint_off UNUSEDSIGNAL */   // only written by $fscanf, to count the lines
    reg [DW:0]       word;
    /* verilator lint_on UNUSEDSIGNAL */
    reg [31:0]       n_exp;
    reg [31:0]       goal;
    reg              checking;
    reg [31:0]       score_errors;
    integer          fd;
    integer          ofd;
    integer          tfd;
    integer          code;

    initial begin
        score_errors = 32'd0;       // a file that cannot be opened counts as an error
        n_exp     = 32'd0;
        goal      = COUNT;
        checking  = 1'b0;
        ofd       = 0;
        tfd       = 0;
        /* verilator lint_off WIDTHEXPAND */    // a string parameter is as wide as its text
        exp_name  = EXP_FILE;
        out_name  = OUT_FILE;
        time_name = TIME_FILE;
        /* verilator lint_on WIDTHEXPAND */
        if ($value$plusargs({NAME, "_exp=%s"}, exp_name)) begin end
        if ($value$plusargs({NAME, "_out=%s"}, out_name)) begin end
        if ($value$plusargs({NAME, "_times=%s"}, time_name)) begin end
        if ($value$plusargs({NAME, "_count=%d"}, goal)) begin end
        if (exp_name[7:0] != 8'd0) begin
            fd = $fopen(exp_name, "r");
            if (fd == 0) begin
                $display("TB_ERROR: %0s: FILE_OPEN: cannot read %0s", NAME, exp_name);
                score_errors = score_errors + 32'd1;
            end else begin
                code = $fscanf(fd, "%h", word);
                while (code == 1) begin
                    n_exp = n_exp + 32'd1;
                    code = $fscanf(fd, "%h", word);
                end
                $fclose(fd);
                if (n_exp > MAX_ITEMS) begin
                    $display("TB_ERROR: %0s: FILE_TOO_LONG: %0d items, MAX_ITEMS is %0d",
                             NAME, n_exp, MAX_ITEMS);
                    score_errors = score_errors + 32'd1;
                    n_exp = MAX_ITEMS;
                end
                if (n_exp != 32'd0)
                    $readmemh(exp_name, mem, 0, n_exp - 32'd1);
                checking = 1'b1;
            end
        end
        if (out_name[7:0] != 8'd0) begin
            ofd = $fopen(out_name, "w");
            if (ofd == 0) begin
                $display("TB_ERROR: %0s: FILE_OPEN: cannot write %0s", NAME, out_name);
                score_errors = score_errors + 32'd1;
            end
        end
        if (time_name[7:0] != 8'd0)
            tfd = $fopen(time_name, "w");
    end

    wire stall;
    /* verilator lint_off PINCONNECTEMPTY */   // the random word is not needed here
    stall_gen #(.NAME(NAME), .SEED(SEED), .STALL(STALL), .BURST(BURST)) u_stall (
        .clk(clk), .stall(stall), .rnd()
    );
    /* verilator lint_on PINCONNECTEMPTY */

    wire [31:0] protocol_errors;
    generate
        if (PROTOCOL != 0) begin : g_protocol
            axis_protocol_checker #(.DW(DW), .NAME(NAME), .MAX_REPORT(MAX_REPORT)) u_check (
                .clk(clk), .rst(rst),
                .tdata(s_tdata), .tvalid(s_tvalid), .tready(s_tready), .tlast(s_tlast),
                .errors(protocol_errors)
            );
        end else begin : g_no_protocol
            assign protocol_errors = 32'd0;
        end
    endgenerate

    reg  [31:0] reported;
    reg  [31:0] cycle;

    wire        transfer  = s_tvalid && s_tready;
    wire [DW:0] exp_word  = mem[beats[IW-1:0]];
    wire        in_range  = beats < n_exp;
    wire        check_now = !rst && transfer && checking;
    wire        bad_data  = check_now && in_range && (s_tdata !== exp_word[DW-1:0]);
    wire        bad_last  = check_now && in_range && (s_tlast !== exp_word[DW]);
    wire        bad_extra = check_now && !in_range;

    assign errors = score_errors + protocol_errors;
    assign done   = checking ? (beats >= n_exp) : (beats >= goal);

    initial begin
        reported = 32'd0;
    end

    always @(posedge clk) begin
        cycle <= rst ? 32'd0 : cycle + 32'd1;
        if (rst) begin
            s_tready <= 1'b0;
            beats    <= 32'd0;
        end else begin
            s_tready <= !stall;
            if (transfer) begin
                beats <= beats + 32'd1;
                if (ofd != 0)
                    $fdisplay(ofd, "%h", {s_tlast, s_tdata});
                if (tfd != 0)
                    $fdisplay(tfd, "%0d", cycle);
            end
            score_errors <= score_errors + {31'd0, bad_data} + {31'd0, bad_last} +
                            {31'd0, bad_extra};
            if (bad_data || bad_last || bad_extra) begin
                reported <= reported + 32'd1;
                if (reported < MAX_REPORT) begin
                    if (bad_data)
                        $display("TB_ERROR: %0s: DATA_MISMATCH: beat %0d expected %h actual %h (t=%0t)",
                                 NAME, beats, exp_word[DW-1:0], s_tdata, $time);
                    if (bad_last)
                        $display("TB_ERROR: %0s: LAST_MISMATCH: beat %0d expected tlast=%b actual tlast=%b (t=%0t)",
                                 NAME, beats, exp_word[DW], s_tlast, $time);
                    if (bad_extra)
                        $display("TB_ERROR: %0s: EXTRA_BEAT: beat %0d actual %h tlast=%b, only %0d beats expected (t=%0t)",
                                 NAME, beats, s_tdata, s_tlast, n_exp, $time);
                end else if (reported == MAX_REPORT) begin
                    $display("TB_INFO: %0s_note=more_mismatches_counted_but_not_printed", NAME);
                end
            end
        end
    end
endmodule
