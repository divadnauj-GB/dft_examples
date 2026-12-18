#!/usr/bin/env bash
set -euo pipefail
ex=$(cd "$1" && pwd)
src=$(cd -- "$(dirname -- "$0")" && pwd)
work=$(mktemp -d "$PWD/check_occ.XXXXXXXX")
echo "OCC work: $work"
cd "$work"
ln -s "$ex/5.generate_atpg_patterns/patterns" patterns
vlib work
libs=$ex/../tech/ihp-sg13g2/libs.ref
vlog "$libs"/sg13g2_stdcell/verilog/sg13g2_stdcell.v "$libs"/sg13g2_io/verilog/sg13g2_io.v \
     "$libs"/sg13g2_sram/t-verilog/RM_IHPSG13_1P_core_behavioral_bm_bist.v \
     "$libs"/sg13g2_sram/t-verilog/RM_IHPSG13_1P_256x64_c2_bm_bist.v
vlog "$ex/tsdb_outdir/dft_inserted_designs/croc_chip_gate.dft_inserted_design/croc_chip.vg"

case "${2:-all}" in
    all) cases="stuck_serial transition_serial stuck_parallel transition_parallel" ;;
    serial) cases="stuck_serial transition_serial" ;;
    window) cases="transition_serial" ;;
    parallel) cases="stuck_parallel transition_parallel" ;;
    *) echo 'Usage: bash check_occ.sh EXAMPLE [all|serial|parallel|window]' >&2; exit 1 ;;
esac
for kind in $cases; do
    vlog "patterns/croc_chip_${kind}.v"
    sed "s/\x60KIND\x60/$kind/g" "$src/monitor_occ.sv" > selected.sv
    python3 - "$kind" <<'PY'
import re, sys
kind = sys.argv[1]
top = 'croc_chip_croc_chip_'+kind+'_v_ctl'
with open('patterns/croc_chip_'+kind+'.v') as tb:
    pins = re.findall(r'^assign gpio(\d+)_io\s*=\s*_ibus\[(\d+)\];',tb.read(),re.M)
if sorted(int(i) for i,b in pins) != list(range(32)) or len(set(b for i,b in pins)) != 32:
    raise SystemExit('GPIO driver map incomplete')
with open('gpio_pins.svh','w') as f:
    for i,b in pins:
        print('assign oe[{}] = {}.croc_chip_inst.pad_gpio{}_io.c2p_en;'.format(i,top,i),file=f)
        print('assign drv[{}] = {}._ibus[{}];'.format(i,top,b),file=f)
PY
    vlog -sv selected.sv
    vsim -c watch_top -voptargs=+acc "croc_chip_croc_chip_${kind}_v_ctl" -l "$kind.log" +nospecify +nowarnTSCALE -do 'run -all'
    grep -Fq 'No error between simulated and expected patterns' "$kind.log"
    grep -Eq 'PAD_RESULT samples=[1-9][0-9]* checked=[1-9][0-9]* driven=ffffffff conflict=0 unknown=0 bad_disable=0' "$kind.log"
    grep -Eq 'Errors: +0,' "$kind.log"
    for i in 0 1; do
        grep -Eq "OCC_RESULT watch_top[.]monitor$i .*unexpected=0 failed=0" "$kind.log"
        if [[ $kind == *_serial ]]; then
            grep -Eq "OCC_RESULT watch_top[.]monitor$i shift=[1-9]" "$kind.log"
        fi
        if [[ $kind == stuck_* ]]; then
            grep -Eq "OCC_RESULT watch_top[.]monitor$i .*slow=[1-9]" "$kind.log"
        fi
        if [[ $kind == transition_parallel || ${2:-all} == window ]]; then
            grep -Eq "OCC_RESULT watch_top[.]monitor$i .*fast=[1-9]" "$kind.log"
        fi
    done
    if grep -Eq 'Mismatch at |Errors: +[1-9]|OCC_FAIL|\*\* (Fatal|Error):' "$kind.log"; then exit 1; fi
done
echo OCC_MONITOR_PASSED
