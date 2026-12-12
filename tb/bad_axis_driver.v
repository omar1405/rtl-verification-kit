// -----------------------------------------------------------------------------
// bad_axis_driver: a stream source that breaks the handshake rules on purpose.
//
// Used only to test axis_protocol_checker. It sends ITEMS counter values, one
// idle cycle between items, and injects one kind of violation, chosen by MODE
// (or +bad_mode=<n>). It counts what it injects, so the test can require that
// the checker reports exactly that many violations.
//
//   MODE 0  none: a legal stream
//   MODE 1  drops tvalid while tready is low            -> VALID_DROP
//   MODE 2  changes tdata while tready is low           -> DATA_UNSTABLE
//   MODE 3  changes tlast while tready is low           -> LAST_UNSTABLE
//   MODE 4  drives tvalid to x for a cycle between items -> X_CONTROL
//   MODE 5  sends every fourth item with x data          -> X_DATA
//
// Modes 4 and 5 need a 4-state simulator.
// -----------------------------------------------------------------------------
`timescale 1ns/1ps

module bad_axis_driver #(
    parameter        DW    = 8,
    parameter        ITEMS = 200,
    parameter        MODE  = 0,
    parameter [31:0] SEED  = 32'd7
) (
    input  wire          clk,
    input  wire          rst,
    output reg  [DW-1:0] tdata,
    output reg           tvalid,
    input  wire          tready,
    output reg           tlast,
    output reg  [31:0]   injected,
    output reg  [31:0]   sent,
    output wire          done
);
    reg  [31:0] mode;
    reg         x_item;        // the item on the bus has x data (MODE 5)
    /* verilator lint_off UNUSEDSIGNAL */   // three bits of the random word are enough
    wire [31:0] rnd;
    /* verilator lint_on UNUSEDSIGNAL */
    wire        hit = (rnd[20:18] == 3'd0);       // one cycle in eight

    initial begin
        mode = MODE;
        if ($value$plusargs("bad_mode=%d", mode)) begin end
    end

    /* verilator lint_off PINCONNECTEMPTY */   // only the random word is used
    stall_gen #(.NAME("bad"), .SEED(SEED)) u_rnd (.clk(clk), .stall(), .rnd(rnd));
    /* verilator lint_on PINCONNECTEMPTY */

    assign done = (sent == ITEMS) && (tvalid === 1'b0);

    always @(posedge clk) begin
        if (rst) begin
            tvalid   <= 1'b0;
            tdata    <= {DW{1'b0}};
            tlast    <= 1'b0;
            x_item   <= 1'b0;
            injected <= 32'd0;
            sent     <= 32'd0;
        end else if (tvalid === 1'b1) begin
            if (mode == 32'd5 && x_item)
                injected <= injected + 32'd1;        // one X_DATA per cycle of tvalid
            if (tready) begin
                sent   <= sent + 32'd1;
                tvalid <= 1'b0;
                x_item <= 1'b0;
            end else if (hit) begin
                case (mode)
                    32'd1: begin tvalid <= 1'b0;      injected <= injected + 32'd1; end
                    32'd2: begin tdata  <= ~tdata;    injected <= injected + 32'd1; end
                    32'd3: begin tlast  <= !tlast;    injected <= injected + 32'd1; end
                    default: begin end
                endcase
            end
        end else if (tvalid === 1'b0) begin
            if (sent != ITEMS) begin
                if (mode == 32'd4 && hit) begin
                    tvalid   <= 1'bx;
                    injected <= injected + 32'd1;
                end else begin
                    tvalid <= 1'b1;
                    tlast  <= (sent[1:0] == 2'd3);
                    if (mode == 32'd5 && sent[1:0] == 2'd1) begin
                        tdata  <= {DW{1'bx}};
                        x_item <= 1'b1;
                    end else begin
                        tdata  <= sent[DW-1:0];
                    end
                end
            end
        end else begin
            tvalid <= 1'b0;                          // leave the x cycle of MODE 4
        end
    end
endmodule
