// -----------------------------------------------------------------------------
// tb_mem_port_bfm: mem_port_bfm driving a behavioural RAM (ref_ram).
//
// The Python test writes random reads and writes with the read data a correct
// RAM returns. With RAM_BUG = 0 the run must PASS; with a planted RAM defect it
// must FAIL with READ_MISMATCH.
// -----------------------------------------------------------------------------
`timescale 1ns/1ps

module tb_mem_port_bfm;
    parameter AW         = 6;
    parameter DW         = 8;
    parameter RD_LATENCY = 1;
    parameter RAM_BUG    = 0;

    `include "tb_report.vh"

    wire          clk;
    wire          rst;
    wire [31:0]   cycle;
    wire          en;
    wire          we;
    wire [AW-1:0] addr;
    wire [DW-1:0] wdata;
    wire [DW-1:0] rdata;
    wire [31:0]   ops;
    wire [31:0]   checks;
    wire [31:0]   errors;
    wire          done;
    wire          timeout;

    clk_rst_gen u_clk (.clk(clk), .rst(rst), .cycle(cycle));

    mem_port_bfm #(.AW(AW), .DW(DW), .RD_LATENCY(RD_LATENCY), .NAME("mem")) u_bfm (
        .clk(clk), .rst(rst),
        .en(en), .we(we), .addr(addr), .wdata(wdata), .rdata(rdata),
        .ops(ops), .checks(checks), .errors(errors), .done(done)
    );

    ref_ram #(.AW(AW), .DW(DW), .LATENCY(RD_LATENCY), .BUG(RAM_BUG)) u_ram (
        .clk(clk), .en(en), .we(we), .addr(addr), .wdata(wdata), .rdata(rdata)
    );

    watchdog #(.TIMEOUT(5000), .FATAL(0), .MSG("no memory operation")) u_watchdog (
        .clk(clk), .rst(rst), .kick(en), .timeout(timeout)
    );

    reg [31:0] drain;

    always @(posedge clk) begin
        if (rst) begin
            drain <= 32'd0;
        end else begin
            if (done)
                drain <= drain + 32'd1;
            if (drain == 32'd4 || timeout) begin
                tb_info("cycles", cycle);
                tb_info("ops", ops);
                tb_info("reads_checked", checks);
                tb_check(done, "every operation was issued and checked");
                tb_add_checks(checks);
                tb_add_errors(errors);
                tb_add_errors({31'd0, timeout});
                tb_finish;
            end
        end
    end
endmodule
