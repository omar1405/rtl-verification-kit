// -----------------------------------------------------------------------------
// mem_port_bfm: replay reads and writes on a simple memory port and check the
// read data.
//
// The port is the usual synchronous RAM port: en, we, addr, wdata, and rdata
// that arrives RD_LATENCY clocks after the clock that samples the read (1 for a
// plain block RAM, 2 with its output register). The vector file holds one
// operation per line, {we, check, addr, data} (2 + AW + DW bits):
//
//   we=1           write `data` to `addr`
//   we=0 check=1   read `addr` and compare rdata with `data`
//   we=0 check=0   read `addr`, do not compare (for uninitialised locations)
//
// Operations are issued in order, one per clock, with random idle cycles in
// between (see stall_gen.v). A wrong read prints
// "TB_ERROR: <NAME>: READ_MISMATCH: op <n> addr <a> expected <e> actual <r>".
//
// Parameters
//   AW, DW      address and data widths
//   RD_LATENCY  clocks from the read being sampled to rdata being valid (1 or more)
//   MAX_OPS     largest number of operations in the file (2 or more)
//   NAME        name in messages and plusargs
//   FILE        operation file                        (+<NAME>_file=<path>)
//   OUT_FILE    optional record of every read's rdata (+<NAME>_out=<path>)
//   SEED, STALL, BURST   idle-cycle generator, as in axis_source
//   MAX_REPORT  mismatches printed in full; the rest are only counted
//
// Ports
//   en, we, addr, wdata   to the memory (registered)
//   rdata                 from the memory
//   ops      operations issued so far
//   checks   reads compared so far
//   errors   read mismatches so far
//   done     every operation issued and every read checked
//
// Simulation only.
// -----------------------------------------------------------------------------
`timescale 1ns/1ps

module mem_port_bfm #(
    parameter        AW         = 8,
    parameter        DW         = 8,
    parameter        RD_LATENCY = 1,
    parameter        MAX_OPS    = 65536,
    parameter        NAME       = "mem",
    parameter        FILE       = "",
    parameter        OUT_FILE   = "",
    parameter [31:0] SEED       = 32'd3,
    parameter        STALL      = 0,
    parameter        BURST      = 0,
    parameter        MAX_REPORT = 8
) (
    input  wire          clk,
    input  wire          rst,
    output reg           en,
    output reg           we,
    output reg  [AW-1:0] addr,
    output reg  [DW-1:0] wdata,
    input  wire [DW-1:0] rdata,
    output reg  [31:0]   ops,
    output reg  [31:0]   checks,
    output reg  [31:0]   errors,
    output wire          done
);
    localparam IW = $clog2(MAX_OPS);
    localparam VW = 2 + AW + DW;

    reg [VW-1:0]     mem [0:MAX_OPS-1];
    reg [8*512-1:0]  file_name;
    reg [8*512-1:0]  out_name;
    /* verilator lint_off UNUSEDSIGNAL */   // only written by $fscanf, to count the lines
    reg [VW-1:0]     word;
    /* verilator lint_on UNUSEDSIGNAL */
    reg [31:0]       n_ops;
    reg              loaded;
    integer          fd;
    integer          ofd;
    integer          code;

    initial begin
        n_ops     = 32'd0;
        loaded    = 1'b0;
        ofd       = 0;
        errors    = 32'd0;
        /* verilator lint_off WIDTHEXPAND */    // a string parameter is as wide as its text
        file_name = FILE;
        out_name  = OUT_FILE;
        /* verilator lint_on WIDTHEXPAND */
        if ($value$plusargs({NAME, "_file=%s"}, file_name)) begin end
        if ($value$plusargs({NAME, "_out=%s"}, out_name)) begin end
        if (file_name[7:0] == 8'd0) begin
            $display("TB_ERROR: %0s: NO_FILE: no operation file (parameter FILE or +%0s_file=)",
                     NAME, NAME);
            errors = errors + 32'd1;
        end else begin
            fd = $fopen(file_name, "r");
            if (fd == 0) begin
                $display("TB_ERROR: %0s: FILE_OPEN: cannot read %0s", NAME, file_name);
                errors = errors + 32'd1;
            end else begin
                code = $fscanf(fd, "%h", word);
                while (code == 1) begin
                    n_ops = n_ops + 32'd1;
                    code = $fscanf(fd, "%h", word);
                end
                $fclose(fd);
                if (n_ops > MAX_OPS) begin
                    $display("TB_ERROR: %0s: FILE_TOO_LONG: %0d operations, MAX_OPS is %0d",
                             NAME, n_ops, MAX_OPS);
                    errors = errors + 32'd1;
                    n_ops = MAX_OPS;
                end
                if (n_ops != 32'd0)
                    $readmemh(file_name, mem, 0, n_ops - 32'd1);
                loaded = 1'b1;
            end
        end
        if (out_name[7:0] != 8'd0) begin
            ofd = $fopen(out_name, "w");
            if (ofd == 0) begin
                $display("TB_ERROR: %0s: FILE_OPEN: cannot write %0s", NAME, out_name);
                errors = errors + 32'd1;
            end
        end
    end

    wire stall;
    /* verilator lint_off PINCONNECTEMPTY */   // the random word is not needed here
    stall_gen #(.NAME(NAME), .SEED(SEED), .STALL(STALL), .BURST(BURST)) u_stall (
        .clk(clk), .stall(stall), .rnd()
    );
    /* verilator lint_on PINCONNECTEMPTY */

    reg  [31:0]   idx;                      // next operation to issue
    wire [VW-1:0] op       = mem[idx[IW-1:0]];
    wire          op_we    = op[VW-1];
    wire          op_check = op[VW-2];

    // The operation on the port now, kept for the check RD_LATENCY clocks later.
    reg           cur_check;
    reg  [DW-1:0] cur_exp;
    reg  [31:0]   cur_op;
    reg  [AW-1:0] cur_addr;

    // Follow each read until its data is due. Stage 0 holds the read that the
    // memory sampled on the previous clock; stage RD_LATENCY-1 is compared.
    reg  [RD_LATENCY-1:0] pipe_read;
    reg  [RD_LATENCY-1:0] pipe_check;
    reg  [DW-1:0]         pipe_exp  [0:RD_LATENCY-1];
    reg  [31:0]           pipe_op   [0:RD_LATENCY-1];
    reg  [AW-1:0]         pipe_addr [0:RD_LATENCY-1];
    reg  [31:0]           reported;

    initial begin
        reported = 32'd0;
    end

    wire          read_now = en && !we;
    wire          rd_valid = pipe_read[RD_LATENCY-1];
    wire          rd_check = pipe_check[RD_LATENCY-1];
    wire [DW-1:0] rd_exp   = pipe_exp[RD_LATENCY-1];
    wire          rd_bad   = rd_valid && rd_check && (rdata !== rd_exp);

    assign done = loaded && (idx == n_ops) && !en && (pipe_read == {RD_LATENCY{1'b0}});

    genvar g;
    generate
        for (g = 0; g < RD_LATENCY; g = g + 1) begin : g_pipe
            if (g == 0) begin : g_first
                always @(posedge clk) begin
                    pipe_read[0]  <= !rst && read_now;
                    pipe_check[0] <= !rst && read_now && cur_check;
                    pipe_exp[0]   <= cur_exp;
                    pipe_op[0]    <= cur_op;
                    pipe_addr[0]  <= cur_addr;
                end
            end else begin : g_next
                always @(posedge clk) begin
                    pipe_read[g]  <= !rst && pipe_read[g-1];
                    pipe_check[g] <= !rst && pipe_check[g-1];
                    pipe_exp[g]   <= pipe_exp[g-1];
                    pipe_op[g]    <= pipe_op[g-1];
                    pipe_addr[g]  <= pipe_addr[g-1];
                end
            end
        end
    endgenerate

    always @(posedge clk) begin
        if (rst) begin
            en     <= 1'b0;
            we     <= 1'b0;
            idx    <= 32'd0;
            ops    <= 32'd0;
            checks <= 32'd0;
        end else begin
            // issue the next operation, or idle
            if (idx < n_ops && !stall) begin
                en        <= 1'b1;
                we        <= op_we;
                addr      <= op[DW +: AW];
                wdata     <= op[DW-1:0];
                cur_check <= !op_we && op_check;
                cur_exp   <= op[DW-1:0];
                cur_op    <= idx;
                cur_addr  <= op[DW +: AW];
                idx       <= idx + 32'd1;
                ops       <= ops + 32'd1;
            end else begin
                en <= 1'b0;
                we <= 1'b0;
            end
            // check and record
            if (rd_valid) begin
                if (ofd != 0)
                    $fdisplay(ofd, "%h", rdata);
                if (rd_check)
                    checks <= checks + 32'd1;
            end
            if (rd_bad) begin
                errors   <= errors + 32'd1;
                reported <= reported + 32'd1;
                if (reported < MAX_REPORT)
                    $display("TB_ERROR: %0s: READ_MISMATCH: op %0d addr %h expected %h actual %h (t=%0t)",
                             NAME, pipe_op[RD_LATENCY-1], pipe_addr[RD_LATENCY-1], rd_exp, rdata, $time);
                else if (reported == MAX_REPORT)
                    $display("TB_INFO: %0s_note=more_mismatches_counted_but_not_printed", NAME);
            end
        end
    end
endmodule
