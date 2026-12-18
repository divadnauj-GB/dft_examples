# Post-scan incremental timing recovery for Croc Example 1 (isolated trial script).
# Inputs (env):
#   EXAMPLE      - path to 1.croc_soc_mbist_edt_flat
#   CROC_SCRIPTS - path to checks/timing (optional, defaults to $EXAMPLE/checks/timing)
# Outputs (in current working directory):
#   croc_chip.vg, opt_area.rpt, opt_qor_enclosed.rpt, opt_qor_zero.rpt,
#   croc_chip_opt_enclosed_typ.sdf, croc_chip_opt_zero_typ.sdf
#
# Guardrails:
#   - Protects ALL tessent_get_preserve_instances(icl_extract), ALL *tessent_persistent_cell*,
#     and ALL sequential/scan cells (zero scan-chain or DFT instrument disturbance).
#   - Uses official sg13g2 4_metls_routing WLM table in hierarchical `enclosed` mode
#     plus real RM_IHPSG13_1P_256x64_c2_bm_bist.db SRAM timing arcs.
#   - Must be verified by Formality (checks/timing/equiv.tcl) and fresh Step 5/6 regression
#     before replacing any mainline netlist.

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
define_design_lib WORK -path ./work_postscan_opt

# Never replace scan FFs with non-scan FFs during incremental optimization.
set_dont_use [get_lib_cells sg13g2_stdcell_typ_1p20V_25C/sg13g2_df*]

read_verilog "$db/croc_chip_gate.dft_inserted_design/croc_chip.vg"
current_design croc_chip
link
set_wire_load_mode enclosed

source "$db/croc_chip_rtl2.dft_inserted_design/croc_chip.sdc"
tessent_set_default_variables
tessent_create_functional_clocks
source "$scripts/croc_test_clocks.tcl"
tessent_constrain_croc_chip_non_modal

set preserve_instances [tessent_get_preserve_instances icl_extract]
set persistent [get_cells -hier *tessent_persistent_cell*]
set all_seq [all_registers -cells]
puts "PROTECTED_PERSISTENT=[sizeof_collection $persistent]"
puts "PROTECTED_SEQ=[sizeof_collection $all_seq]"

set_dont_touch $preserve_instances true
set_dont_touch $persistent true
set_dont_touch $all_seq true

# 1. Buffer high-fanout scan_en tree under enclosed WLM
balance_buffer -from [get_pins croc_chip_rtl1_tessent_bscan_logical_group_DEF_inst/unused0_i_AuxIn]

# 2. Incremental combinational buffering/sizing to recover post-scan sdfrbpq_1 drive degradation
compile_ultra -incremental -no_autoungroup -no_boundary_optimization

set_dont_touch $all_seq false
set_dont_touch $persistent false
set_dont_touch $preserve_instances false

report_area > opt_area.rpt
report_qor > opt_qor_enclosed.rpt
write -format verilog -hierarchy -output croc_chip.vg
write_sdf -version 2.1 -context verilog -significant_digits 4 croc_chip_opt_enclosed_typ.sdf

set_wire_load_model -name "Zero" -library sg13g2_stdcell_typ_1p20V_25C
set_wire_load_mode top
report_qor > opt_qor_zero.rpt
write_sdf -version 2.1 -context verilog -significant_digits 4 croc_chip_opt_zero_typ.sdf
puts "POSTSCAN_OPT_COMPLETE"
exit
