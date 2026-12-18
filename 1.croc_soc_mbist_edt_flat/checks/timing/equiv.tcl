set ex $::env(EXAMPLE)
set tech $ex/../tech
set gate $ex/tsdb_outdir/dft_inserted_designs/croc_chip_gate.dft_inserted_design/croc_chip.vg
set_app_var hdlin_unresolved_modules error
read_db -technology_library $tech/synopsys/ihp-sg13g2_stdcell.db
read_db -technology_library $tech/synopsys/ihp-sg13g2_io.db
foreach side {r i} file [list $gate ./croc_chip.vg] {
    read_verilog -container $side $tech/tessent/memories/RM_IHPSG13_1P_256x64_c2_bm_bist.v_interface
    read_verilog -container $side $file
    set_top $side:/WORK/croc_chip
}
match
report_black_boxes > blackboxes.rpt
report_unmatched_points > unmatched.rpt
set ok [verify]
report_failing_points > failed.rpt
report_aborted_points > aborted.rpt
puts "CROC_EQ $ok"
exit
