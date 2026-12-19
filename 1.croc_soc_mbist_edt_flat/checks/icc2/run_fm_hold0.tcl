# Synopsys Formality equivalence check: post-scan gate netlist vs ICC2 CTS+HoldFix netlist.
# Env:
#   PDK_ROOT - path to tech directory
#   GATE_VG  - reference post-scan netlist croc_chip.vg
#   IMPL_VG  - implementation netlist (default: ./croc_chip_icc2_hold0.vg)

set PDK_ROOT $::env(PDK_ROOT)
set GATE_VG  $::env(GATE_VG)
set IMPL_VG  [expr {[info exists ::env(IMPL_VG)] ? $::env(IMPL_VG) : "./croc_chip_icc2_hold0.vg"}]

set_app_var synopsys_auto_setup false
set_app_var hdlin_unresolved_modules black_box
read_db -technology_library "$PDK_ROOT/synopsys/ihp-sg13g2_stdcell.db"
read_db -technology_library "$PDK_ROOT/synopsys/ihp-sg13g2_io.db"
read_db -technology_library "$PDK_ROOT/synopsys/RM_IHPSG13_1P_256x64_c2_bm_bist.db"
read_verilog -r $GATE_VG
set_top r:/WORK/croc_chip
read_verilog -i $IMPL_VG
set_top i:/WORK/croc_chip
match
verify
exit
