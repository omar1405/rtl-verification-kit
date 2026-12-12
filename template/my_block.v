// -----------------------------------------------------------------------------
// my_block: placeholder design for the template. Replace it with your own.
//
// One register stage that adds one to every item (modulo 2**DW).
//
// Parameters
//   DW   width of tdata
// -----------------------------------------------------------------------------
module my_block #(
    parameter DW = 8
) (
    input  wire          clk,
    input  wire          rst,       // synchronous, active high
    input  wire [DW-1:0] s_tdata,
    input  wire          s_tvalid,
    output wire          s_tready,
    input  wire          s_tlast,
    output reg  [DW-1:0] m_tdata,
    output reg           m_tvalid,
    input  wire          m_tready,
    output reg           m_tlast
);
    assign s_tready = !m_tvalid || m_tready;

    always @(posedge clk) begin
        if (rst)
            m_tvalid <= 1'b0;
        else if (s_tready)
            m_tvalid <= s_tvalid;
    end

    always @(posedge clk) begin
        if (s_tready) begin
            m_tdata <= s_tdata + 1'b1;
            m_tlast <= s_tlast;
        end
    end
endmodule
