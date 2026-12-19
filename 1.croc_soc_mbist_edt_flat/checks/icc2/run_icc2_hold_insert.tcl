# Synopsys ICC2 Iterative Hold-Buffer Insertion on Post-Route Croc Example 1.
# Reads ./croc_icc2.nlib:croc_chip_routed, inserts sg13g2_dlygate4sd3_1 on min-delay
# violating endpoints until Worst Hold >= +0.05ns margin (max 6 passes), legalizes,
# and exports clean Verilog (excluding leaf_module_declarations) + SDF.

open_lib ./croc_icc2.nlib
open_block croc_chip_routed
copy_block -from_block croc_chip_routed -to_block croc_chip_hold0 -force
close_block croc_chip_routed
open_block croc_chip_hold0

set_propagated_clock [all_clocks]
update_timing -full

set dly_cell [get_lib_cells */sg13g2_dlygate4sd3_1]
if {[sizeof_collection $dly_cell] == 0} {
    set dly_cell [get_lib_cells */sg13g2_buf_2]
}
puts "Using hold delay cell: [get_object_name $dly_cell]"

for {set pass 1} {$pass <= 6} {incr pass} {
    set paths [get_timing_paths -delay_type min -max_paths 2000 -nworst 1 -slack_lesser_than 0.05]
    set npaths [sizeof_collection $paths]
    if {$npaths == 0} {
        puts "PASS $pass: ZERO HOLD VIOLATIONS (< +0.05ns margin)!"
        break
    }
    set worst [get_attribute [index_collection $paths 0] slack]
    set pins {}
    array unset seen
    foreach_in_collection p $paths {
        set ep [get_attribute $p endpoint]
        set pname [get_object_name $ep]
        if {![info exists seen($pname)]} {
            set seen($pname) 1
            lappend pins $ep
        }
    }
    set npins [llength $pins]
    puts "PASS $pass: violating_paths=$npaths unique_endpoints=$npins worst_hold=$worst"
    set inserted 0
    foreach pin $pins {
        if {[catch {insert_buffer $pin $dly_cell -new_cell_names "icc2_hfix_p${pass}" -new_net_names "icc2_hnet_p${pass}"} err] == 0} {
            incr inserted
        }
    }
    puts "PASS $pass: inserted $inserted delay cells"
    if {$inserted == 0} { break }
    update_timing -full
}

legalize_placement
update_timing -full
report_qor > logs/qor_icc2_hold0.rpt
report_timing -delay_type min -max_paths 10 -nworst 1 > logs/timing_min_icc2_hold0.rpt
report_timing -delay_type max -max_paths 5 -nworst 1 > logs/timing_max_icc2_hold0.rpt

write_verilog -hierarchy all -exclude {leaf_module_declarations physical_only_cells pg_objects corner_cells filler_cells} croc_chip_icc2_hold0.vg
write_sdf croc_chip_icc2_hold0.sdf
save_block -as croc_chip_hold0
puts "ICC2_HOLD0_DONE"
exit
