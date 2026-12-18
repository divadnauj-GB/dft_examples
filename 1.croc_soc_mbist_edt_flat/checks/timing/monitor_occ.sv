// Bind to OCCs without changing the design or generated vectors.
`timescale 1ns/1ps
module monitor_occ(input logic scan_en,test_mode,inject_tck,fast_capture_mode,clock_mux_select,
                   slow_clock_gated,fast_clock_gated,clock_out);
  integer shifted=0, fast_sel=0, slow_sel=0, failures=0, other=0;
  always @(posedge clock_out) begin
    if (test_mode === 1'b1 && inject_tck === 1'b0) begin
      if (scan_en === 1'b1) begin
        shifted++;
        if (clock_mux_select !== 1'b1 || slow_clock_gated !== 1'b1) begin
          failures++;
          if (failures<=3) $display("OCC_FAIL %m t=%t sel=%b slow=%b",$time,clock_mux_select,slow_clock_gated);
        end
      end else if (scan_en === 1'b0) begin
        if (clock_mux_select === 1'b0 && fast_clock_gated === 1'b1 && fast_capture_mode === 1'b1) begin
          fast_sel++;
          if (fast_sel <= 4) $display("OCC_FAST %m t=%t pattern_counter=%d",$time,croc_chip_croc_chip_`KIND`_v_ctl._pattern_count);
        end
        else if (clock_mux_select === 1'b1 && slow_clock_gated === 1'b1) slow_sel++;
        else other++;
      end else other++;
    end
  end
  final $display("OCC_RESULT %m shift=%0d fast=%0d slow=%0d unexpected=%0d failed=%0d",shifted,fast_sel,slow_sel,other,failures);
endmodule
module watch_top;
  gpio_watch pads();
  monitor_occ monitor0(
    .scan_en(croc_chip_croc_chip_`KIND`_v_ctl.croc_chip_inst.croc_chip_rtl2_tessent_occ_clk_i_inst.scan_en),
    .test_mode(croc_chip_croc_chip_`KIND`_v_ctl.croc_chip_inst.croc_chip_rtl2_tessent_occ_clk_i_inst.test_mode),
    .inject_tck(croc_chip_croc_chip_`KIND`_v_ctl.croc_chip_inst.croc_chip_rtl2_tessent_occ_clk_i_inst.inject_tck),
    .fast_capture_mode(croc_chip_croc_chip_`KIND`_v_ctl.croc_chip_inst.croc_chip_rtl2_tessent_occ_clk_i_inst.fast_capture_mode),
    .clock_mux_select(croc_chip_croc_chip_`KIND`_v_ctl.croc_chip_inst.croc_chip_rtl2_tessent_occ_clk_i_inst.clock_mux_select),
    .slow_clock_gated(croc_chip_croc_chip_`KIND`_v_ctl.croc_chip_inst.croc_chip_rtl2_tessent_occ_clk_i_inst.slow_clock_gated),
    .fast_clock_gated(croc_chip_croc_chip_`KIND`_v_ctl.croc_chip_inst.croc_chip_rtl2_tessent_occ_clk_i_inst.fast_clock_gated),
    .clock_out(croc_chip_croc_chip_`KIND`_v_ctl.croc_chip_inst.croc_chip_rtl2_tessent_occ_clk_i_inst.clock_out));
  monitor_occ monitor1(
    .scan_en(croc_chip_croc_chip_`KIND`_v_ctl.croc_chip_inst.croc_chip_rtl2_tessent_occ_clk2_inst.scan_en),
    .test_mode(croc_chip_croc_chip_`KIND`_v_ctl.croc_chip_inst.croc_chip_rtl2_tessent_occ_clk2_inst.test_mode),
    .inject_tck(croc_chip_croc_chip_`KIND`_v_ctl.croc_chip_inst.croc_chip_rtl2_tessent_occ_clk2_inst.inject_tck),
    .fast_capture_mode(croc_chip_croc_chip_`KIND`_v_ctl.croc_chip_inst.croc_chip_rtl2_tessent_occ_clk2_inst.fast_capture_mode),
    .clock_mux_select(croc_chip_croc_chip_`KIND`_v_ctl.croc_chip_inst.croc_chip_rtl2_tessent_occ_clk2_inst.clock_mux_select),
    .slow_clock_gated(croc_chip_croc_chip_`KIND`_v_ctl.croc_chip_inst.croc_chip_rtl2_tessent_occ_clk2_inst.slow_clock_gated),
    .fast_clock_gated(croc_chip_croc_chip_`KIND`_v_ctl.croc_chip_inst.croc_chip_rtl2_tessent_occ_clk2_inst.fast_clock_gated),
    .clock_out(croc_chip_croc_chip_`KIND`_v_ctl.croc_chip_inst.croc_chip_rtl2_tessent_occ_clk2_inst.clock_out));
endmodule
// Observe the actual I/O cell enables and the testbench drivers, including setup.
// A 1 ps settling delay skips zero-time delta cycles in the +nospecify model.
module gpio_watch;
  wire [31:0] oe;
  wire [31:0] drv;
  wire disabled = croc_chip_croc_chip_`KIND`_v_ctl.croc_chip_inst.sri_ctrl_output_pad_disable;
  `include "gpio_pins.svh"
  integer bad=0, unknown=0, bad_disable=0, checked=0, samples=0;
  logic [31:0] driven=0;
  always @(oe or drv or disabled) begin
    #1ps;
    samples++;
    if (disabled === 1'b1) begin
      checked++;
      if (oe !== 32'b0) bad_disable++;
    end
    for (int i=0; i<32; i++) begin
      if (drv[i] !== 1'bz) begin
        driven[i]=1;
        if (oe[i] === 1'b1) begin
          bad++;
          if (bad<=3) $display("PAD_CONFLICT bit=%d t=%t disable=%b tb=%b",i,$time,disabled,drv[i]);
        end else if (oe[i] !== 1'b0) begin
          unknown++;
          if (unknown<=3) $display("PAD_UNKNOWN bit=%d t=%t disable=%b tb=%b",i,$time,disabled,drv[i]);
        end
      end
    end
  end
  final $display("PAD_RESULT samples=%0d checked=%0d driven=%h conflict=%0d unknown=%0d bad_disable=%0d",samples,checked,driven,bad,unknown,bad_disable);
endmodule
