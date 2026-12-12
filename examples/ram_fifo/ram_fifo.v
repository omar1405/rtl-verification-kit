// -----------------------------------------------------------------------------
// ram_fifo: synchronous AXI4-Stream FIFO on an inferred RAM.
//
// The storage is a simple dual-port RAM with a synchronous read, written as the
// usual inference template, so the tools map it to block RAM (or to LUT RAM
// when it is small). tlast is stored next to tdata. Every output is a
// register: s_tready is the registered "not full" flag, and m_tdata is the RAM
// read register, or with OUT_REG = 1 the RAM's output register after it.
//
// Parameters
//   DW       width of tdata (1 or more)
//   DEPTH    RAM words (2 or more, any value, not only powers of two)
//   OUT_REG  1 = add the output register stage (one more clock of latency,
//            better clock-to-output timing on block RAM)
//
// Ports
//   level    words in the RAM now (0..DEPTH); the output stages hold up to
//            1 + OUT_REG more items
//
// Latency: 2 + OUT_REG clocks from an input transfer to m_tvalid.
// Throughput: 1 item per clock.
// -----------------------------------------------------------------------------
module ram_fifo #(
    parameter DW      = 8,
    parameter DEPTH   = 16,
    parameter OUT_REG = 0
) (
    input  wire                     clk,
    input  wire                     rst,       // synchronous, active high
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
    localparam [AW-1:0] PTR_MAX  = DEPTH_32[AW-1:0] - 1'b1;   // last RAM address
    localparam [CW-1:0] FULL     = DEPTH_32[CW-1:0];

    reg [DW:0]   mem [0:DEPTH-1];
    reg [AW-1:0] wr_ptr;
    reg [AW-1:0] rd_ptr;
    reg          empty;

    reg [DW:0]   ram_q;          // RAM read register
    reg          ram_valid;
    wire         ram_en;         // the read register can load

    wire wr = s_tvalid && s_tready;
    wire rd = !empty && ram_en;

    // pointers, level and flags
    always @(posedge clk) begin
        if (rst) begin
            wr_ptr   <= {AW{1'b0}};
            rd_ptr   <= {AW{1'b0}};
            level    <= {CW{1'b0}};
            empty    <= 1'b1;
            s_tready <= 1'b0;
        end else begin
            if (wr) wr_ptr <= (wr_ptr == PTR_MAX) ? {AW{1'b0}} : wr_ptr + 1'b1;
            if (rd) rd_ptr <= (rd_ptr == PTR_MAX) ? {AW{1'b0}} : rd_ptr + 1'b1;
            case ({wr, rd})
                2'b10: begin
                    level    <= level + 1'b1;
                    empty    <= 1'b0;
                    s_tready <= (level != FULL - 1'b1);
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

    // RAM: write port and registered read port (no reset, so that it infers)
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
            ram_valid <= !empty;
    end

    generate
        if (OUT_REG != 0) begin : g_out_reg
            reg [DW:0] out_q;    // RAM output register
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

            assign ram_en   = !ram_valid || out_en;
            assign m_tvalid = out_valid;
            assign m_tdata  = out_q[DW-1:0];
            assign m_tlast  = out_q[DW];
        end else begin : g_no_out_reg
            assign ram_en   = !ram_valid || m_tready;
            assign m_tvalid = ram_valid;
            assign m_tdata  = ram_q[DW-1:0];
            assign m_tlast  = ram_q[DW];
        end
    endgenerate
endmodule
