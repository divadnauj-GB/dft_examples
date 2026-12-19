# Synopsys SpyGlass gate-level clock/reset structural check for Croc Example 1.
# Env (optional):
#   EXAMPLE  - path to 1.croc_soc_mbist_edt_flat (default: ../..)
#   SGDC_FILE - path to croc_net.sgdc (default: ./croc_net.sgdc)
# Note: Deep data-sync CDC rules (Ac_unsync01/02) require the optional `cdc_adv_checker` license.

set ex   [expr {[info exists ::env(EXAMPLE)]   ? $::env(EXAMPLE)   : "../.."}]
set sgdc [expr {[info exists ::env(SGDC_FILE)] ? $::env(SGDC_FILE) : "./croc_net.sgdc"}]
set tech "$ex/../tech"

new_project croc_sg_net -force
set_option top croc_chip
set_option allow_module_override yes
set_option stop {RM_IHPSG13_1P_256x64_c2_bm_bist}
read_file -type gateslib "$tech/ihp-sg13g2/libs.ref/sg13g2_stdcell/lib/sg13g2_stdcell_typ_1p20V_25C.lib"
read_file -type gateslib "$tech/ihp-sg13g2/libs.ref/sg13g2_io/lib/sg13g2_io_typ_1p2V_3p3V_25C.lib"
read_file -type verilog  "$ex/3.synthesize_rtl/croc_chip_synthesized.vg"
read_file -type verilog  "$tech/ihp-sg13g2/libs.ref/sg13g2_sram/t-verilog/RM_IHPSG13_1P_256x64_c2_bm_bist.v"
read_file -type sgdc     $sgdc

current_goal cdc/cdc_verify_struct -top croc_chip
run_goal
exit -save
