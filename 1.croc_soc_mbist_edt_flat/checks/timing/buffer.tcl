# Optional post-scan ECO. Only write a new netlist in an isolated directory.
set ex $::env(EXAMPLE)
set tech $ex/../tech
set db $ex/tsdb_outdir/dft_inserted_designs
set_app_var search_path [list . $tech/synopsys]
set_app_var target_library [list $tech/synopsys/ihp-sg13g2_stdcell.db $tech/synopsys/ihp-sg13g2_io.db]
set_app_var link_library [concat "*" $target_library]
define_design_lib WORK -path ./work
read_verilog $db/croc_chip_gate.dft_inserted_design/croc_chip.vg
read_verilog $tech/tessent/memories/RM_IHPSG13_1P_256x64_c2_bm_bist.v_interface
current_design croc_chip
link
source $db/croc_chip_rtl2.dft_inserted_design/croc_chip.sdc
tessent_set_default_variables
tessent_create_functional_clocks
source $::env(CROC_SCRIPTS)/croc_test_clocks.tcl
tessent_set_ijtag_non_modal
tessent_set_jtag_bscan_non_modal
tessent_set_memory_bist_non_modal
tessent_constrain_croc_chip_mentor_ltest_modal_edt_slow_capture
source $::env(CROC_SCRIPTS)/occ_controls.tcl
croc_occ_controls $ex slow
report_timing -from [get_ports unused0_i] -nets -capacitance -transition_time -significant_digits 4 > raw.rpt
report_constraint -all_violators -max_capacitance > drc0.rpt
report_area > before_area.rpt
set locked [get_cells -hierarchical -filter {name =~ tessent_persistent_cell*}]
set keep [lsort [get_object_name $locked]]
if {[llength $keep] == 0} {error "No persistent cells found"}
foreach occ {clk_i clk2} {
    set buf croc_chip_rtl2_tessent_occ_${occ}_inst/tessent_persistent_cell_scan_en_buf
    if {[lsearch -exact $keep $buf] < 0} {error "Missing $buf"}
}
set_dont_touch $locked
set net [get_nets scan_en]
set allpins [all_connected -leaf $net]
set start [filter_collection $allpins {direction == out}]
if {[sizeof_collection $start] != 1} {error "Expected one scan enable driver"}
puts "DRIVER [get_object_name $start] LOADS [expr {[sizeof_collection $allpins]-1}]"
set pre [sizeof_collection [get_cells -hierarchical -filter {ref_name =~ sg13g2_buf_*}]]
balance_buffer -from $start -prefer buffer
set kept [lsort [get_object_name [get_cells -hierarchical -filter {name =~ tessent_persistent_cell*}]]]
if {$keep ne $kept} {error "Persistent cell set changed"}
puts "CROC_LOCKED [llength $keep]"
puts "DELTA [expr {[sizeof_collection [get_cells -hierarchical -filter {ref_name =~ sg13g2_buf_*}]] - $pre}]"
report_timing -from [get_ports unused0_i] -nets -capacitance -transition_time -significant_digits 4 > after.rpt
report_constraint -all_violators -max_capacitance > drc1.rpt
report_area > area.rpt
remove_design RM_IHPSG13_1P_256x64_c2_bm_bist
# Preserve explicit .pin() on intentionally open ports when re-serializing.
set_app_var verilogout_show_unconnected_pins true
write -format verilog -hierarchy -output croc_chip.vg
puts "CROC_BUFFER_DONE"
exit
