`timescale 1ps/1ps
// Activity-capture bench for the routed decimator gate netlist (layout/digital/
// decimator_pnr.v), run through klt functional-verification (activity_request.json).
// Each DR-002 anchor's transistor-level stream (decimator_power_vectors.v) drives
// din for 4096 clocks after a 4-clock reset; every output strobe is compared
// with the bit-exact model's word. The DUT's own nets are dumped to power.vcd,
// which layout/digital/power/run_power.py reduces to per-net toggles and duties
// over [window_start, window_end): the first sampling edge to the one after the
// last. PASS is printed only when every anchor produced 64 strobes, none of them
// X and all equal to the model.
module power_tb;
  parameter integer N_ANCHORS = 7;
  parameter integer N_CLOCKS = 4096;
  parameter integer N_WORDS = 64;
  parameter integer RESET_CLOCKS = 4;
  parameter integer HALF_PERIOD_PS = 97656;

  reg clk = 1'b0;
  reg rst = 1'b1;
  reg din = 1'b0;
  wire [15:0] dout;
  wire dout_valid;

  decimator dut (.clk(clk), .rst(rst), .din(din), .dout(dout), .dout_valid(dout_valid));
  decimator_power_vectors vectors ();

  always #HALF_PERIOD_PS clk = ~clk;

  reg [N_CLOCKS-1:0] stream;
  integer a, n, k, strobes, mismatches, xwords, failed;

  initial begin
    $dumpfile("power.vcd");
    $dumpvars(1, dut);
    failed = 0;
    for (a = 0; a < N_ANCHORS; a = a + 1) begin
      stream = vectors.bits[a];
      rst = 1'b1;
      din = 1'b0;
      repeat (RESET_CLOCKS) @(posedge clk);
      #1000;
      @(negedge clk);
      rst = 1'b0;
      strobes = 0;
      mismatches = 0;
      xwords = 0;
      k = 0;
      for (n = 0; n <= N_CLOCKS; n = n + 1) begin
        if (n < N_CLOCKS) din = stream[n];
        @(posedge clk);
        if (n == 0) $display("POWER_BENCH anchor=%0d window_start=%0d", a, $time);
        if (n == N_CLOCKS) $display("POWER_BENCH anchor=%0d window_end=%0d", a, $time);
        #1000;
        if (n < N_CLOCKS && dout_valid === 1'b1) begin
          strobes = strobes + 1;
          if (^dout === 1'bx || k >= N_WORDS) xwords = xwords + 1;
          else if ($signed(dout) !== vectors.word[a*N_WORDS + k]) mismatches = mismatches + 1;
          k = k + 1;
        end else if (n < N_CLOCKS && dout_valid !== 1'b0) begin
          xwords = xwords + 1;
        end
      end
      $display("POWER_BENCH anchor=%0d clocks=%0d strobes=%0d mismatches=%0d xwords=%0d",
               a, N_CLOCKS, strobes, mismatches, xwords);
      if (strobes != N_WORDS || mismatches != 0 || xwords != 0) failed = failed + 1;
    end
    if (failed == 0) $display("PASS anchors=%0d", N_ANCHORS);
    else $display("FAIL anchors=%0d failed=%0d", N_ANCHORS, failed);
    $finish;
  end
endmodule
