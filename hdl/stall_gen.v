// -----------------------------------------------------------------------------
// stall_gen: seeded random stall decisions for the bus-functional models.
//
// Every clock the output `stall` says whether the BFM that owns this instance
// should idle for one cycle. The sequence depends only on the seeds, so a run is
// reproducible, and rtlkit/stall.py models it bit for bit.
//
// Parameters
//   NAME   prefix of the plusargs below (the name of the owning BFM)
//   SEED   instance seed; give every BFM in a testbench a different one
//   STALL  0..255: probability of a stall, in units of 1/256 (0 = never)
//   BURST  0 or 1: an independent decision every cycle
//          N > 1 : each decision is held for 1..N cycles (uniform), which gives
//                  long runs of back-to-back transfers and long pauses with the
//                  same average stall rate
//
// Plusargs (override the parameters at run time, without recompiling)
//   +<NAME>_stall=<n>  +<NAME>_burst=<n>  +<NAME>_seed=<n>
//   +seed=<n>          global seed, mixed into every instance
//
// Simulation only.
// -----------------------------------------------------------------------------
`timescale 1ns/1ps

module stall_gen #(
    parameter        NAME  = "bfm",
    parameter [31:0] SEED  = 32'd1,
    parameter        STALL = 0,
    parameter        BURST = 0
) (
    input  wire        clk,
    output reg         stall,   // idle this cycle
    output wire [31:0] rnd      // the raw random word, for don't-care data
);
    reg [31:0] rng;
    reg [31:0] run;
    reg [31:0] p_stall;
    reg [31:0] p_burst;
    reg [31:0] seed_inst;
    reg [31:0] seed_glob;

    initial begin
        p_stall   = STALL;
        p_burst   = BURST;
        seed_inst = SEED;
        seed_glob = 32'd0;
        if ($value$plusargs({NAME, "_stall=%d"}, p_stall)) begin end
        if ($value$plusargs({NAME, "_burst=%d"}, p_burst)) begin end
        if ($value$plusargs({NAME, "_seed=%d"}, seed_inst)) begin end
        if ($value$plusargs("seed=%d", seed_glob)) begin end
        if (p_stall > 32'd255) begin
            $display("TB_ERROR: %0s: BAD_PARAM: stall probability %0d is outside 0..255",
                     NAME, p_stall);
            p_stall = 32'd255;
        end
        // Mix the two seeds, then run the generator a few steps so that nearby
        // seeds give unrelated sequences.
        seed_inst = seed_inst ^ (seed_glob * 32'h9E3779B1) ^ 32'h5DEECE66;
        if (seed_inst == 32'd0)
            seed_inst = 32'd1;
        repeat (8) begin
            seed_inst = seed_inst ^ (seed_inst << 13);
            seed_inst = seed_inst ^ (seed_inst >> 17);
            seed_inst = seed_inst ^ (seed_inst << 5);
        end
        rng   = seed_inst;
        run   = 32'd0;
        stall = 1'b0;
    end

    // xorshift32 (Marsaglia, 2003): period 2^32 - 1, never zero
    wire [31:0] x1 = rng ^ (rng << 13);
    wire [31:0] x2 = x1 ^ (x1 >> 17);
    wire [31:0] x3 = x2 ^ (x2 << 5);

    assign rnd = rng;

    always @(posedge clk) begin
        rng <= x3;
        if (run == 32'd0) begin
            stall <= ({24'd0, rng[15:8]} < p_stall);
            run   <= (p_burst > 32'd1) ? ({16'd0, rng[31:16]} % p_burst) : 32'd0;
        end else begin
            run <= run - 32'd1;
        end
    end
endmodule
