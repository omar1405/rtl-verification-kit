// -----------------------------------------------------------------------------
// skid_buffer: AXI4-Stream register slice with every output registered.
//
// It cuts the tvalid/tdata path and the tready path, so it can be placed
// between two blocks to break a long handshake chain. One main register holds
// the item on the output. A second, "skid" register catches the item that
// arrives in the cycle in which the output stalls, because s_tready, being a
// register, falls one cycle late.
//
// Parameters
//   DW   width of tdata (1 or more)
//
// Latency: 1 clock. Throughput: 1 item per clock. Storage: 2 items.
// -----------------------------------------------------------------------------
module skid_buffer #(
    parameter DW = 8
) (
    input  wire          clk,
    input  wire          rst,       // synchronous, active high
    input  wire [DW-1:0] s_tdata,
    input  wire          s_tvalid,
    output reg           s_tready,
    input  wire          s_tlast,
    output reg  [DW-1:0] m_tdata,
    output reg           m_tvalid,
    input  wire          m_tready,
    output reg           m_tlast
);
    reg [DW-1:0] skid_data;
    reg          skid_last;
    reg          skid_valid;

    wire in_xfer  = s_tvalid && s_tready;
    wire out_free = !m_tvalid || m_tready;    // the main register can load

    always @(posedge clk) begin
        if (rst) begin
            m_tvalid   <= 1'b0;
            skid_valid <= 1'b0;
            s_tready   <= 1'b0;
        end else begin
            if (out_free) begin
                m_tvalid   <= skid_valid || in_xfer;
                skid_valid <= 1'b0;
                s_tready   <= 1'b1;
            end else if (in_xfer) begin
                skid_valid <= 1'b1;
                s_tready   <= 1'b0;
            end else begin
                s_tready   <= !skid_valid;
            end
        end
    end

    // Data registers: no reset. The skid register may load whenever it is
    // empty, because its content only matters once skid_valid is set.
    always @(posedge clk) begin
        if (out_free) begin
            m_tdata <= skid_valid ? skid_data : s_tdata;
            m_tlast <= skid_valid ? skid_last : s_tlast;
        end
        if (s_tready) begin
            skid_data <= s_tdata;
            skid_last <= s_tlast;
        end
    end
endmodule
