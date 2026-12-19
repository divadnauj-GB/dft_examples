# Synopsys PrimeTime propagated-clock STA & SDF export on ICC2 CTS netlist.
# Env:
#   PDK_ROOT - path to tech directory
#   IMPL_VG  - ICC2 clean Verilog netlist (default: ./croc_chip_icc2_hold0.vg)

set PDK_ROOT $::env(PDK_ROOT)
set IMPL_VG  [expr {[info exists ::env(IMPL_VG)] ? $::env(IMPL_VG) : "./croc_chip_icc2_hold0.vg"}]

set search_path [list . "$PDK_ROOT/synopsys"]
set link_path [list "*" ihp-sg13g2_stdcell.db ihp-sg13g2_io.db RM_IHPSG13_1P_256x64_c2_bm_bist.db]
read_verilog $IMPL_VG
current_design croc_chip
link_design
set_wire_load_mode enclosed
create_clock -name clk_i      -period 10.0  [get_ports clk_i]
create_clock -name jtag_tck_i -period 100.0 [get_ports jtag_tck_i]
create_clock -name test_clock -period 40.0  [get_ports unused2_i]
create_clock -name tck_p      -period 100.0 [get_ports tck_p]
set_clock_groups -asynchronous -group clk_i -group jtag_tck_i -group test_clock -group tck_p
set_propagated_clock [all_clocks]
update_timing -full
report_clock_timing -type skew > logs/pt_clean_skew.rpt
report_constraint -all_violators -min_delay > logs/pt_clean_hold.rpt
report_timing -delay_type max -max_paths 5 -nworst 1 > logs/pt_clean_setup.rpt
write_sdf -version 2.1 ./croc_chip_icc2_pt_clean.sdf
exit
