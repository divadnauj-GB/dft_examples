#!/usr/bin/env bash
# Check the static descriptor at i_dm_top, not a JTAG protocol transaction.
set -euo pipefail
cd -- "$(dirname -- "$0")"
mode=${1:-gate}
case "$mode" in
    gate) net=${2:-../3.synthesize_rtl/croc_chip_synthesized.vg} ;;
    rtl)  net= ;;
    *) echo 'Usage: bash check_hartinfo.sh [rtl|gate [netlist]]' >&2; exit 2 ;;
esac
tmp=$(mktemp -d "$PWD/.hartinfo.XXXXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
vlib "$tmp/work"
libs=../../tech/ihp-sg13g2/libs.ref
vlog -work "$tmp/work" "$libs"/sg13g2_stdcell/verilog/sg13g2_stdcell.v \
     "$libs"/sg13g2_io/verilog/sg13g2_io.v \
     "$libs"/sg13g2_sram/t-verilog/RM_IHPSG13_1P_core_behavioral_bm_bist.v \
     "$libs"/sg13g2_sram/t-verilog/RM_IHPSG13_1P_256x64_c2_bm_bist.v
if [[ $mode == rtl ]]; then
    vlog -work "$tmp/work" -sv -f ../1.insert_bscan_mbist/croc.flist
    vlog -work "$tmp/work" -sv +define+RTL hartinfo_tb.sv
else
    vlog -work "$tmp/work" "$net"
    vlog -work "$tmp/work" -sv hartinfo_tb.sv
fi
vsim -c -lib "$tmp/work" -l "$tmp/check.log" -voptargs=+acc hartinfo_tb \
    -do 'run -all; quit -force' +nowarnTSCALE
grep -q 'HARTINFO_PASS' "$tmp/check.log"
! grep -Eq 'Errors: +[1-9]|HARTINFO_FAIL|\*\* (Fatal|Error):' "$tmp/check.log"
