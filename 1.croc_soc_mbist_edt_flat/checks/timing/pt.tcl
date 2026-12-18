set ex $::env(EXAMPLE)
set tech $ex/../tech
set db $ex/tsdb_outdir/dft_inserted_designs
set_app_var search_path [list . $tech/synopsys]
set_app_var link_path [list * ihp-sg13g2_stdcell.db ihp-sg13g2_io.db]
read_verilog $db/croc_chip_gate.dft_inserted_design/croc_chip.vg
read_verilog $tech/tessent/memories/RM_IHPSG13_1P_256x64_c2_bm_bist.v_interface
link_design croc_chip
source $db/croc_chip_rtl2.dft_inserted_design/croc_chip.sdc
tessent_set_default_variables
tessent_create_functional_clocks
source $::env(CROC_SCRIPTS)/croc_test_clocks.tcl
tessent_set_ijtag_non_modal
set mode $::env(CROC_VIEW)
if {$mode eq "fast"} {
    tessent_constrain_croc_chip_mentor_ltest_modal_edt_fast_capture
} else {
    tessent_constrain_croc_chip_mentor_ltest_modal_edt_shift
}
if {$mode ne "shift_reference"} {
    source $::env(CROC_SCRIPTS)/occ_controls.tcl
    croc_occ_controls $ex $mode
}
update_timing
check_timing -verbose > check.rpt
report_clock > clocks.rpt
report_case_analysis > case.rpt
report_timing -delay_type min -max_paths 1 -significant_digits 4 > hold.rpt
report_timing -delay_type max -max_paths 1 -significant_digits 4 > setup.rpt
if {$mode eq "fast"} {
    puts "CROC_REPORT_COMPLETE $mode"
    exit
}
set MB i_croc_soc/i_croc/croc_chip_rtl1_tessent_mbist_c1_controller_inst/MBISTPG_CTL_COMP
foreach bit {0 11} {
 set q [get_pins [format {%s/FL_CNT_REG_reg[%d]/CLK} $MB $bit]]
 puts "PROBE $bit clocks [get_object_name [get_attribute $q clocks]]"
}
report_timing -delay_type min -from [get_clocks tessent_test_clock] -to [get_clocks tessent_test_clock] -significant_digits 4 > shift_min.rpt
report_timing -delay_type max -from [get_clocks tessent_test_clock] -to [get_clocks tessent_test_clock] -significant_digits 4 > shift_max.rpt
report_timing -delay_type min -to [get_pins [format {%s/FL_CNT_REG_reg[11]/SCD} $MB]] -significant_digits 4 > pair.rpt
puts "CROC_REPORT_COMPLETE $mode"
exit
