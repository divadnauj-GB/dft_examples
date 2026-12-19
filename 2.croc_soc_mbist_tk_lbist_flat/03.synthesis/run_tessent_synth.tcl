define_design_lib work -path work
set tessent_hierarchy_separator /
  # The instances must be preserved in the post-synthesis netlist in order to perform further actions on it:
  #   add_core_instances
  #   scan_insertion       superset of 'add_core_instances' list
  #   icl_extract          superset of 'scan_insertion' list
set preserve_type icl_extract

set design_name croc_chip
set design_id rtl2

set tsdb ../tsdb_outdir

source ${design_name}.dc_shell_import_script
read_verilog ../../tech/tessent/memories/RM_IHPSG13_1P_256x64_c2_bm_bist.v_interface
set_dont_touch RM_IHPSG13_1P_256x64_c2_bm_bist

source ${tsdb}/dft_inserted_designs/${design_name}_${design_id}.dft_inserted_design/${design_name}.sdc
tessent_set_default_variables

set tessent_tck_period 200.0

elaborate ${design_name}
set_app_var timing_enable_multiple_clocks_per_reg true
set tessent_lbist_shift_clock_src(lbist_inst0) clk_i
create_clock clk_i -period 20 -name clk_i
tessent_create_functional_clocks
tessent_constrain_${design_name}_non_modal
set_app_var compile_enable_constant_propagation_with_no_boundary_opt false
set preserve_instances [tessent_get_preserve_instances ${preserve_type}]
set_boundary_optimization $preserve_instances false
set_ungroup $preserve_instances false

source ../croc/rtl/croc_soc.sdc
set compile_seqmap_enable_output_inversion true
set compile_seqmap_propagate_high_effort true
set compile_delete_unloaded_sequential_cells false

set_boundary_optimization [tessent_get_optimize_instances] true
set_size_only -all_instances [tessent_get_size_only_instances]

link
check_design

# Declare verified async CDC clock group between clk_i and jtag_tck_i if both exist
if {[sizeof_collection [get_clocks -quiet clk_i]] > 0 && [sizeof_collection [get_clocks -quiet jtag_tck_i]] > 0} {
    set_clock_groups -asynchronous -name croc_func_jtag_async -group [get_clocks clk_i] -group [get_clocks jtag_tck_i]
}

# Hierarchical enclosed WLM prevents top-level IO pads from forcing 500k WLM on core cells
set_wire_load_mode enclosed
set_svf croc_chip.svf

# Stage 1: Standard compile on Tessent preserved DFT subdesigns AND nested synchronizers
# (protects IJTAG/BSCAN/OCC/LBIST/EDT polarities while ensuring 0 unmapped SEQGEN/GTECH cells)
set dft_subdesigns [list]
foreach_in_collection inst $preserve_instances {
    if {[get_attribute $inst is_hierarchical] == "true"} {
        set ref [get_attribute $inst ref_name]
        if {$ref ne "RM_IHPSG13_1P_256x64_c2_bm_bist" && [lsearch -exact $dft_subdesigns $ref] < 0} {
            lappend dft_subdesigns $ref
        }
    }
}
foreach_in_collection sync_des [get_designs -quiet *tessent*synchronizer*] {
    set sname [get_object_name $sync_des]
    if {[lsearch -exact $dft_subdesigns $sname] < 0} {
        lappend dft_subdesigns $sname
    }
}
foreach d $dft_subdesigns {
    current_design $d
    set_wire_load_mode enclosed
    compile
}
current_design ${design_name}
set dft_hier_insts [filter_collection $preserve_instances {is_hierarchical == true}]
set_dont_touch $dft_hier_insts true

# Stage 2: DC Ultra on functional SoC
set_wire_load_mode enclosed
compile_ultra -no_autoungroup -no_boundary_optimization
set_dont_touch $dft_hier_insts false
set_svf -off

# Report BEFORE removing SRAM blackbox interface so reports have 0 unresolved-design artifacts
report_area > mbist_tklbist_edt_area.rpt
report_power > mbist_tklbist_edt_power.rpt
report_qor > mbist_tklbist_edt_qor.rpt
report_timing > mbist_tklbist_edt_timing.rpt

remove_design RM_IHPSG13_1P_256x64_c2_bm_bist
write_sdc ${design_name}.merged_sdc
write -format verilog -output ${design_name}.vg ${design_name} -hier

exit
