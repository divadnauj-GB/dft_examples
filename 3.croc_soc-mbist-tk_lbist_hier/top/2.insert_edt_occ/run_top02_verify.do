# Standalone IJTAG signoff verification for top/2.insert_edt_occ after direct synthesis.
set PDK_ROOT ../../../tech
set_context patterns -ijtag -design_id gate2
set_tsdb_output_directory ../tsdb_outdir
read_cell_library ${PDK_ROOT}/tessent/ihp-sg13g2_stdcell.tcelllib
read_cell_library ${PDK_ROOT}/tessent/ihp-sg13g2_io.tcelllib
set_design_sources -format tcd_memory -Y ${PDK_ROOT}/tessent/memories -extension tcd_memory
read_design croc_chip_top -design_id gate2
set_current_design croc_chip_top
set_defaults_value /PatternsSpecification/SignoffOptions/simulate_instruments_in_lower_physical_instances on
create_patterns_specification
process_pattern_specification
set_simulation_library_sources \
    -v ${PDK_ROOT}/ihp-sg13g2/libs.ref/sg13g2_stdcell/verilog/sg13g2_stdcell.v \
    -v ${PDK_ROOT}/ihp-sg13g2/libs.ref/sg13g2_io/verilog/sg13g2_io.v \
    -v ${PDK_ROOT}/ihp-sg13g2/libs.ref/sg13g2_sram/verilog/*.v
run_testbench_simulations -simulation_macro_definitions {MGC_DISABLE_CLOCK_MONITOR FUNCTIONAL} -wait
check_testbench_simulations -report_status
exit
