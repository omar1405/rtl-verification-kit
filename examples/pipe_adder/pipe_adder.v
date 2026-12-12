// -----------------------------------------------------------------------------
// pipe_adder: two-stage pipelined adder with a valid bit and backpressure.
//
// s_tdata carries the two operands, {b, a}, W bits each. Stage 1 adds the low
// halves and keeps the high halves; stage 2 adds the high halves and the carry.
// m_tdata is the (W+1)-bit sum. tlast travels with the data.
//
// A stage loads when it is empty or the stage after it loads, so the pipeline
// stalls under backpressure and closes gaps. s_tready is therefore
// combinational: it is the enable of stage 1 (a function of m_tready and the
// two valid bits). Put a skid_buffer in front if that path must be registered.
//
// Parameters
//   W   operand width (2 or more)
//
// Latency: 2 clocks. Throughput: 1 sum per clock.
// -----------------------------------------------------------------------------
module pipe_adder #(
    parameter W = 16
) (
    input  wire           clk,
    input  wire           rst,       // synchronous, active high
    input  wire [2*W-1:0] s_tdata,   // {b, a}
    input  wire           s_tvalid,
    output wire           s_tready,
    input  wire           s_tlast,
    output reg  [W:0]     m_tdata,   // a + b
    output reg            m_tvalid,
    input  wire           m_tready,
    output reg            m_tlast
);
    localparam LW = W / 2;           // low part
    localparam HW = W - LW;          // high part

    wire [W-1:0] a = s_tdata[W-1:0];
    wire [W-1:0] b = s_tdata[2*W-1:W];

    // stage 1
    reg [LW:0]   lo_sum;             // low sum with its carry
    reg [HW-1:0] a_hi;
    reg [HW-1:0] b_hi;
    reg          last_1;
    reg          valid_1;

    wire en_2 = !m_tvalid || m_tready;
    wire en_1 = !valid_1 || en_2;

    assign s_tready = en_1;

    wire [HW:0] hi_sum = {1'b0, a_hi} + {1'b0, b_hi} + {{HW{1'b0}}, lo_sum[LW]};

    always @(posedge clk) begin
        if (rst) begin
            valid_1  <= 1'b0;
            m_tvalid <= 1'b0;
        end else begin
            if (en_1) valid_1  <= s_tvalid;
            if (en_2) m_tvalid <= valid_1;
        end
    end

    always @(posedge clk) begin
        if (en_1) begin
            lo_sum <= {1'b0, a[LW-1:0]} + {1'b0, b[LW-1:0]};
            a_hi   <= a[W-1:LW];
            b_hi   <= b[W-1:LW];
            last_1 <= s_tlast;
        end
        if (en_2) begin
            m_tdata <= {hi_sum, lo_sum[LW-1:0]};
            m_tlast <= last_1;
        end
    end
endmodule
