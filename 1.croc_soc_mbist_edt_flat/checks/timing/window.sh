#!/usr/bin/env bash
# Replay the first 20 scan data patterns without re-running ATPG or sampling STIL.
set -euo pipefail
EXAMPLE=$(cd "$1" && pwd)
src=$(cd -- "$(dirname -- "$0")" && pwd)
work=$(mktemp -d "$PWD/window.XXXXXXXX")
echo "Window work: $work"
cd "$work"
ln -s "$EXAMPLE/../tech" tech
mkdir -p run/5.generate_atpg_patterns
cp -a "$EXAMPLE/tsdb_outdir" run/
cd run/5.generate_atpg_patterns
sed -n '/^set PDK_ROOT/,/^get_timeplate_list/p' "$EXAMPLE"/5.gen*/transition.do > focus.do
cat >> focus.do <<'EOF'
read_patterns ../tsdb_outdir/logic_test_cores/croc_chip_gate.logic_test_core/croc_chip.atpg_mode_edt_mode/croc_chip_edt_mode_transition.patdb
write_patterns patterns/croc_chip_transition_serial.v -external -verilog -serial -begin 0 -end 19 -scan -replace -parameter_list {SIM_KEEP_PATH 1}
exit
EOF
mkdir -p patterns
export SCAN_TOOL=Tessent_Scan
grep -qx 'set_system_mode analysis' focus.do
grep -q '^set_external_capture_options -pll_cycles 12 ' focus.do
if grep -Eq '^(create_patterns|write_tsdb_data)' focus.do; then exit 1; fi
tessent -shell -dofile focus.do > slice.log 2>&1
if grep -E '^// +Error:|^// +Fatal:' slice.log; then exit 1; fi
file=patterns/croc_chip_transition_serial.v
for item in 'pattern_begin += +0' 'pattern_end += +19' 'serial_flag += +ON' 'edt_external += +ON'; do
    grep -Eq "^// +$item[[:space:]]*$" "$file"
done
cd "$work"
bash "$src/check_occ.sh" "$work/run" window
echo OCC_WINDOW_PASSED
