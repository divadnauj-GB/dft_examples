# Post-scan timing recovery (S2: critical-path scan FF 1x -> 2x sizing) for Croc Example 1.
# Inputs (env):
#   EXAMPLE      - path to 1.croc_soc_mbist_edt_flat
#   CROC_SCRIPTS - path to checks/timing (optional, defaults to $EXAMPLE/checks/timing)
# Outputs (in current working directory):
#   croc_chip.vg, area_s2.rpt, clk_max_typ_encl.rpt
#
# Guardrails:
#   - Strictly forbids non-scan FFs (sg13g2_df*) and incompatible scan FFs (sg13g2_sdfbbp_1).
#   - Locks ALL tessent_get_preserve_instances(icl_extract), ALL *tessent_persistent_cell*,
#     and all non-scan sequential cells via set_dont_touch.
#   - Applies set_size_only on sg13g2_sdf* scan FFs so DC may resize critical launch FFs
#     (sdfrbpq_1 -> sdfrbpq_2) without altering scan chain topology or logical equivalence.
#   - Must be verified with Formality (checks/timing/equiv.tcl) and fresh Step 5/6 regression.

set ex $::env(EXAMPLE)
if {[info exists ::env(CROC_SCRIPTS)]} {
    set scripts $::env(CROC_SCRIPTS)
} else {
    set scripts "$ex/checks/timing"
}
set tech "$ex/../tech"
set db "$ex/tsdb_outdir/dft_inserted_designs"

set_app_var search_path [list . "$tech/synopsys"]
set libs [list \
    "$tech/synopsys/sg13g2_stdcell_typ_1p20V_25C.db" \
    "$tech/synopsys/ihp-sg13g2_io.db" \
    "$tech/synopsys/RM_IHPSG13_1P_256x64_c2_bm_bist.db" \
]
set_app_var target_library $libs
set_app_var link_library [concat "*" $libs]
define_design_lib WORK -path ./work_s2

# Strictly forbid non-scan FFs so scan chains remain 100% scan cells.
set_dont_use [get_lib_cells sg13g2_stdcell_typ_1p20V_25C/sg13g2_df*]
set_dont_use [get_lib_cells sg13g2_stdcell_typ_1p20V_25C/sg13g2_sdfbbp_1]

read_verilog "$db/croc_chip_gate.dft_inserted_design/croc_chip.vg"
current_design croc_chip
link
set_wire_load_mode enclosed

source "$db/croc_chip_rtl2.dft_inserted_design/croc_chip.sdc"
tessent_set_default_variables
tessent_create_functional_clocks
source "$scripts/croc_test_clocks.tcl"
tessent_constrain_croc_chip_non_modal

# Focus compile_ultra on functional clk_i paths (not scan-shift lockup-latch SI paths).
set_case_analysis 0 [get_ports unused0_i]
set_case_analysis 0 [get_pins croc_chip_rtl2_tessent_tdr_sri_ctrl_inst/ltest_en]

set preserve_instances [tessent_get_preserve_instances icl_extract]
set persistent [get_cells -hier *tessent_persistent_cell*]
set all_seq [all_registers -cells]
set scan_ffs [filter_collection $all_seq "ref_name =~ sg13g2_sdf*"]
set non_scan_seq [remove_from_collection $all_seq $scan_ffs]

puts "SCAN_FFS_RESIZABLE=[sizeof_collection $scan_ffs] NON_SCAN_LOCKED=[sizeof_collection $non_scan_seq] PERSISTENT=[sizeof_collection $persistent]"

set_dont_touch $preserve_instances true
set_dont_touch $persistent true
set_dont_touch $non_scan_seq true
set_size_only $scan_ffs true

# 1. Buffer high-fanout scan_en tree under enclosed WLM
remove_case_analysis [get_ports unused0_i]
balance_buffer -from [get_pins croc_chip_rtl1_tessent_bscan_logical_group_DEF_inst/unused0_i_AuxIn]
set_case_analysis 0 [get_ports unused0_i]

# 2. Incremental optimization with sdfrbpq_1 -> sdfrbpq_2 resizing enabled
compile_ultra -incremental -no_autoungroup -no_boundary_optimization

set_size_only $scan_ffs false
set_dont_touch $non_scan_seq false
set_dont_touch $persistent false
set_dont_touch $preserve_instances false

set s2_cnt [sizeof_collection [get_cells -hier -filter "ref_name =~ sg13g2_sdfrbp*_2"]]
set s1_cnt [sizeof_collection [get_cells -hier -filter "ref_name =~ sg13g2_sdfrbp*_1"]]
puts "AFTER_OPT_SCAN_FF_COUNTS: sdfrbp_1=$s1_cnt sdfrbp_2=$s2_cnt"

report_area > area_s2.rpt
write -format verilog -hierarchy -output croc_chip.vg

puts "=== FUNC_MODE (typ, enclosed WLM, sram_db=1, scan_en=0) ==="
redirect -variable q { report_qor }
foreach l [split $q "\n"] {
    if {[regexp {Timing Path Group 'clk_i'|Timing Path Group 'jtag_tck_i'|Critical Path Length|Critical Path Slack|Total Negative Slack|No\. of Violating Paths|Worst Hold Violation} $l]} { puts "  $l" }
}
report_timing -group clk_i -delay_type max -max_paths 2 -significant_digits 4 > clk_max_typ_encl.rpt

set_wire_load_model -name "Zero" -library sg13g2_stdcell_typ_1p20V_25C
set_wire_load_mode top
puts "=== FUNC_MODE (typ, Zero WLM, sram_db=1, scan_en=0) ==="
redirect -variable qz { report_qor }
foreach l [split $qz "\n"] {
    if {[regexp {Timing Path Group 'clk_i'|Critical Path Length|Critical Path Slack|No\. of Violating Paths|Worst Hold Violation} $l]} { puts "  $l" }
}

# Multi-corner check (slow / fast) under enclosed WLM + SRAM .db
foreach {cname std_db} {slow sg13g2_stdcell_slow_1p08V_125C.db fast sg13g2_stdcell_fast_1p32V_m40C.db} {
    remove_design -all
    set clibs [list "$tech/synopsys/$std_db" "$tech/synopsys/ihp-sg13g2_io.db" "$tech/synopsys/RM_IHPSG13_1P_256x64_c2_bm_bist.db"]
    set_app_var target_library $clibs
    set_app_var link_library [concat "*" $clibs]
    read_verilog ./croc_chip.vg
    current_design croc_chip
    link
    set_wire_load_mode enclosed
    source "$db/croc_chip_rtl2.dft_inserted_design/croc_chip.sdc"
    tessent_set_default_variables
    tessent_create_functional_clocks
    source "$scripts/croc_test_clocks.tcl"
    tessent_constrain_croc_chip_non_modal
    set_case_analysis 0 [get_ports unused0_i]
    set_case_analysis 0 [get_pins croc_chip_rtl2_tessent_tdr_sri_ctrl_inst/ltest_en]
    puts "=== FUNC_MODE ($cname, enclosed WLM, sram_db=1, scan_en=0) ==="
    redirect -variable qc { report_qor }
    foreach l [split $qc "\n"] {
        if {[regexp {Timing Path Group 'clk_i'|Timing Path Group 'jtag_tck_i'|Critical Path Length|Critical Path Slack|Total Negative Slack|No\. of Violating Paths|Worst Hold Violation} $l]} { puts "  $l" }
    }
}
puts "POSTSCAN_S2_DONE"
exit
