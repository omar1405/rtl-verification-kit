// -----------------------------------------------------------------------------
// ram_fifo_bug: ram_fifo with one planted defect, selected by BUG.
//
// This file exists to prove that the checkers of the kit catch real bugs: the
// regression runs every variant and requires the test to FAIL.
// Do not use it in a design.
//
//   BUG = 1  the full flag comes one word late: a write into a full RAM
//            overwrites the oldest word
//   BUG = 2  a word is read in the same clock in which it is written into an
//            empty FIFO, so the read register gets the old RAM content
//   BUG = 3  the read register loads without looking at m_tready
//   BUG = 4  the read pointer wraps at the next power of two instead of at
//            DEPTH (invisible when DEPTH is a power of two)
//
// With any other value of BUG the module behaves like ram_fifo.
// -----------------------------------------------------------------------------
module ram_fifo_bug #(
    parameter DW      = 8,
    parameter DEPTH   = 16,
    parameter OUT_REG = 0,
    parameter BUG     = 1
) (
    input  wire                     clk,
    input  wire                     rst,
    input  wire [DW-1:0]            s_tdata,
    input  wire                     s_tvalid,
    output reg                      s_tready,
    input  wire                     s_tlast,
    output wire [DW-1:0]            m_tdata,
    output wire                     m_tvalid,
    input  wire                     m_tready,
    output wire                     m_tlast,
    output reg  [$clog2(DEPTH+1)-1:0] level
);
    localparam AW = $clog2(DEPTH);
    localparam CW = $clog2(DEPTH + 1);

    localparam [31:0]   DEPTH_32 = DEPTH;
    localparam [AW-1:0] PTR_MAX  = DEPTH_32[AW-1:0] - 1'b1;
    localparam [AW-1:0] RD_MAX   = (BUG == 4) ? {AW{1'b1}} : PTR_MAX;   // BUG 4: wrong wrap
    localparam [CW-1:0] FULL     = DEPTH_32[CW-1:0];

    reg [DW:0]   mem [0:DEPTH-1];
    reg [AW-1:0] wr_ptr;
    reg [AW-1:0] rd_ptr;
    reg          empty;

    reg [DW:0]   ram_q;
    reg          ram_valid;
    wire         ram_en;
    wire         ram_free;       // what ram_en should be

    wire wr = s_tvalid && s_tready;
    wire rd = ((BUG == 2) ? (!empty || wr) : !empty) && ram_en;   // BUG 2: read too early

    always @(posedge clk) begin
        if (rst) begin
            wr_ptr   <= {AW{1'b0}};
            rd_ptr   <= {AW{1'b0}};
            level    <= {CW{1'b0}};
            empty    <= 1'b1;
            s_tready <= 1'b0;
        end else begin
            if (wr) wr_ptr <= (wr_ptr == PTR_MAX) ? {AW{1'b0}} : wr_ptr + 1'b1;
            if (rd) rd_ptr <= (rd_ptr == RD_MAX) ? {AW{1'b0}} : rd_ptr + 1'b1;
            case ({wr, rd})
                2'b10: begin
                    level    <= level + 1'b1;
                    empty    <= 1'b0;
                    s_tready <= (BUG == 1) ? 1'b1 : (level != FULL - 1'b1);   // BUG 1: late full
                end
                2'b01: begin
                    level    <= level - 1'b1;
                    empty    <= (level == {{(CW-1){1'b0}}, 1'b1});
                    s_tready <= 1'b1;
                end
                2'b11: begin
                    s_tready <= 1'b1;
                end
                default: begin
                    s_tready <= (level != FULL);
                end
            endcase
        end
    end

    always @(posedge clk) begin
        if (wr)
            mem[wr_ptr] <= {s_tlast, s_tdata};
    end

    always @(posedge clk) begin
        if (rd)
            ram_q <= mem[rd_ptr];
    end

    always @(posedge clk) begin
        if (rst)
            ram_valid <= 1'b0;
        else if (ram_en)
            ram_valid <= (BUG == 2) ? (!empty || wr) : !empty;
    end

    assign ram_en = (BUG == 3) ? 1'b1 : ram_free;                 // BUG 3: no hold

    generate
        if (OUT_REG != 0) begin : g_out_reg
            reg [DW:0] out_q;
            reg        out_valid;
            wire       out_en = !out_valid || m_tready;

            always @(posedge clk) begin
                if (out_en)
                    out_q <= ram_q;
            end

            always @(posedge clk) begin
                if (rst)
                    out_valid <= 1'b0;
                else if (out_en)
                    out_valid <= ram_valid;
            end

            assign ram_free = !ram_valid || out_en;
            assign m_tvalid = out_valid;
            assign m_tdata  = out_q[DW-1:0];
            assign m_tlast  = out_q[DW];
        end else begin : g_no_out_reg
            assign ram_free = !ram_valid || m_tready;
            assign m_tvalid = ram_valid;
            assign m_tdata  = ram_q[DW-1:0];
            assign m_tlast  = ram_q[DW];
        end
    endgenerate
endmodule
