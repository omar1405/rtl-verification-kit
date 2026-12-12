// -----------------------------------------------------------------------------
// tb_report.vh: uniform result reporting for a testbench.
//
// `include this file inside the testbench module. It declares two counters and
// a few tasks, and the testbench ends by calling tb_finish, which prints the one
// line that rtlkit (rtlkit/results.py) looks for:
//
//     TB_RESULT: PASS checks=<n> errors=0
//     TB_RESULT: FAIL checks=<n> errors=<n>
//
// Other lines with a meaning:
//
//     TB_ERROR: <who>: <CODE>: <text>     an error (the BFMs print these too)
//     TB_INFO: <key>=<value>              a number for the Python side
//
//   tb_check(ok, "text")    count a check; report an error when ok is not 1
//   tb_error("text")        report an error
//   tb_add_checks(n)        add checks counted elsewhere (e.g. beats of a sink)
//   tb_add_errors(n)        add errors counted by a BFM (it already printed them)
//   tb_info("key", value)   print a TB_INFO line
//   tb_finish               print the summary line and stop the simulation
//
// The tasks use blocking assignments on purpose: this is testbench bookkeeping,
// called from clocked blocks, and each update must be visible to the next call.
// -----------------------------------------------------------------------------
/* verilator lint_off BLKSEQ */
integer tb_errors;
integer tb_checks;

initial begin
    tb_errors = 0;
    tb_checks = 0;
end

task tb_error;
    input [8*80-1:0] text;
    begin
        tb_errors = tb_errors + 1;
        $display("TB_ERROR: tb: CHECK_FAILED: %0s (t=%0t)", text, $time);
    end
endtask

task tb_check;
    input            ok;
    input [8*80-1:0] text;
    begin
        tb_checks = tb_checks + 1;
        if (ok !== 1'b1) begin
            tb_errors = tb_errors + 1;
            $display("TB_ERROR: tb: CHECK_FAILED: %0s (t=%0t)", text, $time);
        end
    end
endtask

task tb_add_checks;
    input [31:0] n;
    begin
        tb_checks = tb_checks + n;
    end
endtask

task tb_add_errors;
    input [31:0] n;
    begin
        tb_errors = tb_errors + n;
    end
endtask

task tb_info;
    input [8*32-1:0] key;
    input [31:0]     value;
    begin
        $display("TB_INFO: %0s=%0d", key, value);
    end
endtask

task tb_finish;
    begin
        if (tb_errors == 0)
            $display("TB_RESULT: PASS checks=%0d errors=0", tb_checks);
        else
            $display("TB_RESULT: FAIL checks=%0d errors=%0d", tb_checks, tb_errors);
        $finish;
    end
endtask
/* verilator lint_on BLKSEQ */
