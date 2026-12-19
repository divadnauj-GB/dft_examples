# Synopsys ICC2 Floorplan + Placement + Physical CTS + Detail Route for Croc Example 1.
# Inputs (env):
#   GATE_VG - path to post-scan gate netlist croc_chip.vg
#   TF_FILE - path to sg13g2.tf (default: ./sg13g2.tf)
#   OUT_NDM - path to NDM directory (default: ./ndm)
#
# Notes:
#   - Protects all *tessent_persistent* cells via set_dont_touch.
#   - Disables clock-aware scan reordering to preserve Tessent scan chain ordering.
#   - Without a foundry .tluplus parasitic file, ICC2 reports TIM-102 and models cell + CTS
#     propagated delays with zero interconnect RC (documented as pre-RC physical CTS check).

set_host_options -max_cores 2
set TF      [expr {[info exists ::env(TF_FILE)] ? $::env(TF_FILE) : "./sg13g2.tf"}]
set OUT_NDM [expr {[info exists ::env(OUT_NDM)] ? $::env(OUT_NDM) : "./ndm"}]
set GATE_VG $::env(GATE_VG)
file mkdir ./logs

if {[file exists ./croc_icc2.nlib]} { file delete -force ./croc_icc2.nlib }
create_lib ./croc_icc2.nlib \
    -technology $TF \
    -ref_libs [list "$OUT_NDM/sg13g2_stdcell.ndm" "$OUT_NDM/sg13g2_io.ndm" "$OUT_NDM/sg13g2_sram.ndm"]

read_verilog -top croc_chip $GATE_VG
link_block

set_attribute [get_layers {Metal1 Metal3 Metal5 TopMetal2}] routing_direction horizontal
set_attribute [get_layers {Metal2 Metal4 TopMetal1}] routing_direction vertical
set_attribute [get_site_defs CoreSite] symmetry Y
set_attribute [get_site_defs CoreSite] is_default true

initialize_floorplan \
    -control_type die \
    -side_length {1800 1800} \
    -core_offset {250 250 250 250} \
    -site_def CoreSite

set io_cells [get_cells -quiet -filter "is_io == true || ref_name =~ sg13g2_IOPad*"]
puts "IO_CELL_COUNT = [sizeof_collection $io_cells]"
set idx 0
foreach_in_collection c $io_cells {
    set side [expr {$idx % 4}]
    set pos  [expr {$idx / 4}]
    if {$side == 0} {
        set x [expr {300 + $pos * 60}]; set y 40;   set ori R0
    } elseif {$side == 1} {
        set x 1700; set y [expr {300 + $pos * 60}]; set ori R90
    } elseif {$side == 2} {
        set x [expr {300 + $pos * 60}]; set y 1700; set ori R180
    } else {
        set x 40;   set y [expr {300 + $pos * 60}]; set ori R270
    }
    set_cell_location -coordinates [list $x $y] -orientation $ori -fixed $c
    incr idx
}

set macros [get_cells -quiet -hierarchical -filter "is_hard_macro == true || ref_name =~ RM_IHPSG13*"]
puts "MACRO_COUNT = [sizeof_collection $macros]"
set midx 0
foreach_in_collection m $macros {
    set_cell_location -coordinates [list [expr {320 + $midx * 550}] 1050] -orientation R0 -fixed $m
    incr midx
}

create_track -layer Metal1 -coord 0.0 -space 0.42 -dir Y
create_track -layer Metal2 -coord 0.0 -space 0.48 -dir X
create_track -layer Metal3 -coord 0.0 -space 0.42 -dir Y
create_track -layer Metal4 -coord 0.0 -space 0.48 -dir X
create_track -layer Metal5 -coord 0.0 -space 0.42 -dir Y

create_clock -name clk_i      -period 10.0  [get_ports clk_i]
create_clock -name jtag_tck_i -period 100.0 [get_ports jtag_tck_i]
create_clock -name test_clock -period 40.0  [get_ports unused2_i]
create_clock -name tck_p      -period 100.0 [get_ports tck_p]
set_clock_groups -asynchronous \
    -group [get_clocks clk_i] \
    -group [get_clocks jtag_tck_i] \
    -group [get_clocks test_clock] \
    -group [get_clocks tck_p]

set persist [get_cells -quiet -hierarchical *tessent_persistent*]
if {[sizeof_collection $persist] > 0} { set_dont_touch $persist true }

set_app_options -name place.coarse.continue_on_missing_scandef -value true
set_app_options -name opt.dft.clock_aware_scan_reorder -value false
set_app_options -name cts.compile.enable_local_skew -value true
set_app_options -name opt.common.user_instance_name_prefix -value "icc2_cts_"

set cts_cells  [get_lib_cells -quiet {*/sg13g2_buf_4 */sg13g2_buf_8 */sg13g2_buf_16 */sg13g2_inv_4 */sg13g2_inv_8 */sg13g2_inv_16}]
set hold_cells [get_lib_cells -quiet {*/sg13g2_dlygate4sd1_1 */sg13g2_dlygate4sd2_1 */sg13g2_dlygate4sd3_1 */sg13g2_buf_1 */sg13g2_buf_2 */sg13g2_buf_4}]
if {[sizeof_collection $cts_cells] > 0}  { set_lib_cell_purpose -include cts  $cts_cells }
if {[sizeof_collection $hold_cells] > 0} { set_lib_cell_purpose -include hold $hold_cells }

puts "=== STEP 1: Placement ==="
create_placement -effort medium
legalize_placement
report_placement > logs/placement.rpt

puts "=== STEP 2: Physical Clock Tree Synthesis ==="
catch { synthesize_clock_trees } cts_rc
puts "CTS_RC=$cts_rc"
legalize_placement
set_propagated_clock [all_clocks]
report_clock_qor -type summary > logs/clock_qor_post_cts.rpt
report_qor > logs/qor_post_cts.rpt

puts "=== STEP 3: Physical Routing ==="
catch { route_auto -max_detail_route_iterations 3 } rt_rc
puts "ROUTE_RC=$rt_rc"
update_timing -full
report_clock_qor -type summary > logs/clock_qor_post_route.rpt
report_qor > logs/qor_post_route.rpt
report_timing -delay_type max -max_paths 5 -nworst 1 > logs/timing_max_post_route.rpt
report_timing -delay_type min -max_paths 10 -nworst 1 > logs/timing_min_post_route.rpt

write_verilog -hierarchy all -exclude {leaf_module_declarations physical_only_cells pg_objects corner_cells filler_cells} croc_chip_icc2_cts.vg
write_sdf croc_chip_icc2_cts.sdf
save_block -as croc_chip_routed
puts "ICC2_PNR_CTS_DONE"
exit
