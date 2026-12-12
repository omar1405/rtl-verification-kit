// -----------------------------------------------------------------------------
// axis_source: drive an AXI4-Stream from a vector file, with random gaps.
//
// The file holds one hex word per line, {tlast, tdata} (DW+1 bits), in the
// order of transmission; rtlkit.write_stream() writes it. The items are sent in
// order. Before each item a seeded generator decides whether to idle for a
// cycle (see stall_gen.v), so the stream has random gaps or, in burst mode, long
// runs and long pauses. Once tvalid is high it stays high, with stable data,
// until the transfer: the source itself obeys the rule it helps to test.
//
// Parameters
//   DW          width of tdata
//   MAX_ITEMS   largest number of items in the file (2 or more)
//   NAME        name in messages and plusargs
//   FILE        vector file                         (+<NAME>_file=<path>)
//   TIME_FILE   optional: write the cycle number of every transfer, one decimal
//               number per line                     (+<NAME>_times=<path>)
//   SEED        stall seed, different for every BFM (+<NAME>_seed=<n>, +seed=<n>)
//   STALL       0..255: probability/256 of an idle cycle (+<NAME>_stall=<n>)
//   BURST       0: independent gaps; N: decisions held 1..N cycles
//                                                   (+<NAME>_burst=<n>)
//   IDLE_JUNK   1 = drive pseudo-random tdata/tlast while tvalid is low, so a
//               design that samples data without looking at tvalid is caught
//
// Ports
//   m_t*   the stream (outputs registered)
//   sent   number of items transferred so far
//   done   high when every item of the file has been transferred
//
// Simulation only.
// -----------------------------------------------------------------------------
`timescale 1ns/1ps

module axis_source #(
    parameter        DW        = 8,
    parameter        MAX_ITEMS = 65536,
    parameter        NAME      = "src",
    parameter        FILE      = "",
    parameter        TIME_FILE = "",
    parameter [31:0] SEED      = 32'd1,
    parameter        STALL     = 0,
    parameter        BURST     = 0,
    parameter        IDLE_JUNK = 1
) (
    input  wire          clk,
    input  wire          rst,
    output reg  [DW-1:0] m_tdata,
    output reg           m_tvalid,
    input  wire          m_tready,
    output reg           m_tlast,
    output reg  [31:0]   sent,
    output wire          done
);
    localparam IW = $clog2(MAX_ITEMS);

    reg [DW:0]       mem [0:MAX_ITEMS-1];
    reg [8*512-1:0]  file_name;
    reg [8*512-1:0]  time_name;
    /* verilator lint_off UNUSEDSIGNAL */   // only written by $fscanf, to count the lines
    reg [DW:0]       word;
    /* verilator lint_on UNUSEDSIGNAL */
    reg [31:0]       n_items;
    reg              loaded;
    integer          fd;
    integer          tfd;
    integer          code;

    initial begin
        n_items   = 32'd0;
        loaded    = 1'b0;
        tfd       = 0;
        /* verilator lint_off WIDTHEXPAND */    // a string parameter is as wide as its text
        file_name = FILE;
        time_name = TIME_FILE;
        /* verilator lint_on WIDTHEXPAND */
        if ($value$plusargs({NAME, "_file=%s"}, file_name)) begin end
        if ($value$plusargs({NAME, "_times=%s"}, time_name)) begin end
        if (file_name[7:0] == 8'd0) begin
            $display("TB_ERROR: %0s: NO_FILE: no vector file (parameter FILE or +%0s_file=)",
                     NAME, NAME);
        end else begin
            fd = $fopen(file_name, "r");
            if (fd == 0) begin
                $display("TB_ERROR: %0s: FILE_OPEN: cannot read %0s", NAME, file_name);
            end else begin
                code = $fscanf(fd, "%h", word);
                while (code == 1) begin
                    n_items = n_items + 32'd1;
                    code = $fscanf(fd, "%h", word);
                end
                $fclose(fd);
                if (n_items > MAX_ITEMS) begin
                    $display("TB_ERROR: %0s: FILE_TOO_LONG: %0d items, MAX_ITEMS is %0d",
                             NAME, n_items, MAX_ITEMS);
                    n_items = MAX_ITEMS;
                end
                if (n_items != 32'd0)
                    $readmemh(file_name, mem, 0, n_items - 32'd1);
                loaded = 1'b1;
            end
        end
        if (time_name[7:0] != 8'd0)
            tfd = $fopen(time_name, "w");
    end

    wire        stall;
    wire [31:0] rnd;
    stall_gen #(.NAME(NAME), .SEED(SEED), .STALL(STALL), .BURST(BURST)) u_stall (
        .clk(clk), .stall(stall), .rnd(rnd)
    );

    // don't-care data for idle cycles: the random word, repeated across tdata
    wire [DW-1:0] junk_data;
    wire          junk_last = ^rnd;
    genvar g;
    generate
        for (g = 0; g < DW; g = g + 1) begin : g_junk
            assign junk_data[g] = rnd[g % 32];
        end
    endgenerate

    reg  [31:0] idx;       // next item to put on the bus
    reg  [31:0] cycle;     // rising edges since reset was released
    wire [DW:0] next_word = mem[idx[IW-1:0]];
    wire        transfer  = m_tvalid && m_tready;

    assign done = loaded && (sent == n_items);

    always @(posedge clk) begin
        cycle <= rst ? 32'd0 : cycle + 32'd1;
        if (rst) begin
            m_tvalid <= 1'b0;
            m_tdata  <= junk_data;
            m_tlast  <= junk_last;
            idx      <= 32'd0;
            sent     <= 32'd0;
        end else begin
            if (transfer) begin
                sent <= sent + 32'd1;
                if (tfd != 0)
                    $fdisplay(tfd, "%0d", cycle);
            end
            if (!m_tvalid || m_tready) begin
                if (idx < n_items && !stall) begin
                    m_tvalid <= 1'b1;
                    m_tdata  <= next_word[DW-1:0];
                    m_tlast  <= next_word[DW];
                    idx      <= idx + 32'd1;
                end else begin
                    m_tvalid <= 1'b0;
                    if (IDLE_JUNK != 0) begin
                        m_tdata <= junk_data;
                        m_tlast <= junk_last;
                    end
                end
            end
        end
    end
endmodule
