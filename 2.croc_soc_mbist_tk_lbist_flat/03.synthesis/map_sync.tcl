# Standalone helper to map croc_chip_rtl2_tessent_posedge_synchronizer_reset
# if a legacy netlist left it as unmapped SEQGEN/GTECH_NOT cells.
set_app_var search_path [list . "../../tech/synopsys"]
set_app_var target_library [list "../../tech/synopsys/ihp-sg13g2_stdcell.db" "../../tech/synopsys/ihp-sg13g2_io.db"]
set_app_var link_library [concat "*" $target_library]
define_design_lib WORK -path ./work_sync
source croc_chip.dc_shell_import_script
elaborate croc_chip_rtl2_tessent_posedge_synchronizer_reset
current_design croc_chip_rtl2_tessent_posedge_synchronizer_reset
link
set_wire_load_mode enclosed
compile
write -format verilog -output sync_mapped.vg
exit
