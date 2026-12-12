// -----------------------------------------------------------------------------
// skid_buffer_bug: skid_buffer with one planted defect, selected by BUG.
//
// This file exists to prove that the checkers of the kit catch real handshake
// bugs: the regression runs every variant and requires the test to FAIL.
// Do not use it in a design.
//
//   BUG = 1  no skid: the item that arrives while the output stalls is lost
//   BUG = 2  m_tvalid follows the input, so it drops while the output waits
//   BUG = 3  the output register loads without looking at m_tready
//   BUG = 4  the skid register does not keep tlast
//
// With any other value of BUG the module behaves like skid_buffer.
// -----------------------------------------------------------------------------
module skid_buffer_bug #(
    parameter DW  = 8,
    parameter BUG = 1
) (
    input  wire          clk,
    input  wire          rst,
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
    wire out_free = !m_tvalid || m_tready;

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
                skid_valid <= (BUG != 1);            // BUG 1: the item is dropped
                s_tready   <= (BUG == 1);
            end else begin
                s_tready   <= !skid_valid;
                if (BUG == 2)
                    m_tvalid <= 1'b0;                // BUG 2: gives up on a stalled item
            end
        end
    end

    always @(posedge clk) begin
        if (out_free || BUG == 3) begin              // BUG 3: no hold while stalled
            m_tdata <= skid_valid ? skid_data : s_tdata;
            m_tlast <= skid_valid ? skid_last : s_tlast;
        end
        if (s_tready) begin
            skid_data <= s_tdata;
            skid_last <= (BUG == 4) ? 1'b0 : s_tlast;   // BUG 4: tlast forgotten
        end
    end
endmodule
