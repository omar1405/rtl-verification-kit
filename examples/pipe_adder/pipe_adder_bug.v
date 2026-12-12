// -----------------------------------------------------------------------------
// pipe_adder_bug: pipe_adder with one planted defect, selected by BUG.
//
// This file exists to prove that the checkers of the kit catch real bugs: the
// regression runs every variant and requires the test to FAIL.
// Do not use it in a design.
//
//   BUG = 1  the carry from the low half is not added to the high half
//   BUG = 2  stage 1 loads its data on every clock, also while it is stalled
//   BUG = 3  the output register loads without looking at m_tready
//   BUG = 4  tlast skips stage 1 and arrives one item early
//
// With any other value of BUG the module behaves like pipe_adder.
// -----------------------------------------------------------------------------
module pipe_adder_bug #(
    parameter W   = 16,
    parameter BUG = 1
) (
    input  wire           clk,
    input  wire           rst,
    input  wire [2*W-1:0] s_tdata,
    input  wire           s_tvalid,
    output wire           s_tready,
    input  wire           s_tlast,
    output reg  [W:0]     m_tdata,
    output reg            m_tvalid,
    input  wire           m_tready,
    output reg            m_tlast
);
    localparam LW = W / 2;
    localparam HW = W - LW;

    wire [W-1:0] a = s_tdata[W-1:0];
    wire [W-1:0] b = s_tdata[2*W-1:W];

    reg [LW:0]   lo_sum;
    reg [HW-1:0] a_hi;
    reg [HW-1:0] b_hi;
    reg          last_1;
    reg          valid_1;

    wire en_2 = !m_tvalid || m_tready;
    wire en_1 = !valid_1 || en_2;

    assign s_tready = en_1;

    wire        carry  = (BUG == 1) ? 1'b0 : lo_sum[LW];        // BUG 1: carry lost
    wire [HW:0] hi_sum = {1'b0, a_hi} + {1'b0, b_hi} + {{HW{1'b0}}, carry};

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
        if (en_1 || BUG == 2) begin                  // BUG 2: no hold in stage 1
            lo_sum <= {1'b0, a[LW-1:0]} + {1'b0, b[LW-1:0]};
            a_hi   <= a[W-1:LW];
            b_hi   <= b[W-1:LW];
            last_1 <= s_tlast;
        end
        if (en_2 || BUG == 3) begin                  // BUG 3: no hold on the output
            m_tdata <= {hi_sum, lo_sum[LW-1:0]};
            m_tlast <= (BUG == 4) ? s_tlast : last_1;   // BUG 4: tlast one stage early
        end
    end
endmodule
