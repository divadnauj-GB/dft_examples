define_design_lib work -path work

set tessent_hierarchy_separator /
set preserve_type icl_extract
set design_name croc_soc
set design_id rtl2

source ../2.insert_htklb_occ/for_dc_synthesis.tcl
read_verilog ../../../tech/tessent/memories/RM_IHPSG13_1P_256x64_c2_bm_bist.v_interface
set_dont_touch RM_IHPSG13_1P_256x64_c2_bm_bist

elaborate ${design_name}
link
check_design

# Functional clocks (clk_i 10ns = 100MHz, jtag_tck_i 100ns = 10MHz, asynchronous domains)
create_clock -period 10.0 clk_i
create_clock -period 100.0 jtag_tck_i
set_clock_groups -asynchronous -group [get_clocks clk_i] -group [get_clocks jtag_tck_i]

source ../tsdb_outdir/dft_inserted_designs/${design_name}_${design_id}.dft_inserted_design/${design_name}.sdc
set tessent_lbist_shift_clock_src(lbist_inst0) clk_i
tessent_set_default_variables
tessent_constrain_${design_name}_non_modal

set_wire_load_mode enclosed

# Prevent DC from constant-propagating tie-low into OCC scan_in persistent buffers (avoids T3-1 DRC)
set_app_var compile_enable_constant_propagation_with_no_boundary_opt false

set preserve_instances [tessent_get_preserve_instances ${preserve_type}]
set_boundary_optimization $preserve_instances false
set_ungroup $preserve_instances false
set compile_seqmap_enable_output_inversion true
set compile_seqmap_propagate_high_effort false
set compile_delete_unloaded_sequential_cells false

set optimize_instances [tessent_get_optimize_instances]
set_boundary_optimization $optimize_instances true
set size_only_instances [tessent_get_size_only_instances]
if {[sizeof_collection $size_only_instances] > 0} {
    set_size_only -all_instances $size_only_instances
}

# 2-stage synthesis: Stage 1 standard compile on Tessent persistent blocks; Stage 2 compile_ultra on core
set hier_preserve [filter_collection $preserve_instances "is_hierarchical == true"]
set_dont_touch $preserve_instances false
compile -map_effort medium
set_dont_touch $hier_preserve true
compile_ultra -no_autoungroup -no_boundary_optimization
set_dont_touch $hier_preserve false

# Report before removing SRAM interface so timing/area reports stay clean
report_qor > qor_pre_remove.rpt
report_area -hierarchy > area_pre_remove.rpt
report_timing -delay max -max_paths 5 -nworst 1 > timing_max_pre_remove.rpt

remove_design RM_IHPSG13_1P_256x64_c2_bm_bist
write -f verilog -hierarchy -output croc_soc_synthesized.vg
write_sdc croc_soc.sdc
exit
