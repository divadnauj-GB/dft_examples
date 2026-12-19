# Low-Power Capture Transition ATPG (LOC -no_shift_launch, hard peak WSA cap at 20%).
# Env (optional):
#   PDK_ROOT - path to tech directory (default: ../../tech)
#   TSDB_SRC - path to source tsdb_outdir containing gate design (default: ../tsdb_outdir)
#   OUT_DIR  - output directory (default: .)

set PDK_ROOT [expr {[info exists ::env(PDK_ROOT)] ? $::env(PDK_ROOT) : "../../tech"}]
set TSDB_SRC [expr {[info exists ::env(TSDB_SRC)] ? $::env(TSDB_SRC) : "../tsdb_outdir"}]
set OUT_DIR  [expr {[info exists ::env(OUT_DIR)]  ? $::env(OUT_DIR)  : "."}]

set design_name croc_chip
set env(SCAN_TOOL) "Tessent_Scan"
set_context patterns -scan
read_cell_library ${PDK_ROOT}/tessent/ihp-sg13g2_stdcell.tcelllib
read_cell_library ${PDK_ROOT}/tessent/ihp-sg13g2_io.tcelllib
read_cell_library ${PDK_ROOT}/tessent/memories/RM_IHPSG13_1P_256x64_c2_bm_bist.atpglib

set_tsdb_output_directory ${OUT_DIR}/tsdb_trans_wsa20
open_tsdb ${TSDB_SRC}

read_design ${design_name} -design_id gate -verbose
set_current_design ${design_name}
set_current_mode edt_trans_wsa20
import_scan_mode edt_mode -fast_capture_mode on

set_static_dft_signal_values int_ltest_en 1
set_static_dft_signal_values output_pad_disable 1
set_static_dft_signal_values tck_occ_en 1

set_fault_type transition -no_shift_launch
set_external_capture_options -pll_cycles 12 [lindex [get_timeplate_list] 0]

set_system_mode analysis
add_processors localhost:2
set_power_control capture on -switching_threshold_percentage 15 -rejection_threshold_percentage 20 -wsa_peak
report_power_control
add_faults -all
create_patterns
puts "=== HARD_LP trans_wsa20 ==="
report_statistics
file mkdir ${OUT_DIR}/patterns
write_patterns ${OUT_DIR}/patterns/trans_wsa20.stil -stil -replace
write_patterns ${OUT_DIR}/patterns/trans_wsa20_parallel.v -verilog -parallel -replace -scan -parameter_list {SIM_KEEP_PATH 1}
exit
