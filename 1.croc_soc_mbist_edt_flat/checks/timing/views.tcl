# Recheck existing netlists without changing hardware, SDC or ATPG results.
set ex $::env(EXAMPLE)
set mode $::env(CROC_VIEW)
set tech $ex/../tech
set db $ex/tsdb_outdir/dft_inserted_designs
set_app_var search_path [list . $tech/synopsys]
set_app_var target_library [list $tech/synopsys/ihp-sg13g2_stdcell.db $tech/synopsys/ihp-sg13g2_io.db]
set_app_var link_library [concat "*" $target_library]
define_design_lib WORK -path ./work
if {$mode in {before synth}} {
    read_verilog $ex/3.synthesize_rtl/croc_chip_synthesized.vg
} else {
    read_verilog $db/croc_chip_gate.dft_inserted_design/croc_chip.vg
}
read_verilog $tech/tessent/memories/RM_IHPSG13_1P_256x64_c2_bm_bist.v_interface
current_design croc_chip
link
source $db/croc_chip_rtl2.dft_inserted_design/croc_chip.sdc
tessent_set_default_variables
tessent_create_functional_clocks
if {$mode ne "before"} {
    source $::env(CROC_SCRIPTS)/croc_test_clocks.tcl
}
switch $mode {
    before - synth - scan { tessent_constrain_croc_chip_non_modal }
    shift_reference - shift - stuck_shift - slow {
        tessent_set_ijtag_non_modal
        tessent_set_jtag_bscan_non_modal
        tessent_set_memory_bist_non_modal
        if {$mode ne "slow"} {
            tessent_constrain_croc_chip_mentor_ltest_modal_edt_shift
        } else {
            tessent_constrain_croc_chip_mentor_ltest_modal_edt_slow_capture
        }
        if {$mode ne "shift_reference"} {
            source $::env(CROC_SCRIPTS)/occ_controls.tcl
            croc_occ_controls $ex $mode
        }
    }
    default {error "CROC_CONSTRAINT_FAIL: unknown view $mode"}
}
if {$mode in {shift_reference shift stuck_shift}} {
    set MB i_croc_soc/i_croc/croc_chip_rtl1_tessent_mbist_c1_controller_inst/MBISTPG_CTL_COMP
    report_timing -delay_type min -to [get_pins [format {%s/FL_CNT_REG_reg[11]/SCD} $MB]] -significant_digits 4 > pair.rpt
}
check_timing -verbose > check.rpt
report_clock > clocks.rpt
report_timing -delay_type max -max_paths 1 -significant_digits 4 > setup.rpt
report_timing -delay_type min -max_paths 1 -significant_digits 4 > hold.rpt
if {$mode ne "before"} {
    foreach p $tessent_edt_channel_in_ports_list {
        report_timing -from [get_ports $p] -max_paths 1 -significant_digits 4 > $p.rpt
    }
    foreach p $tessent_edt_channel_out_ports_list {
        report_timing -to [get_ports $p] -max_paths 1 -significant_digits 4 > $p.rpt
    }
}
puts "CROC_REPORT_COMPLETE $mode"
exit
