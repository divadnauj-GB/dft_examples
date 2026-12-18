#!/usr/bin/env bash
# Optional post-scan candidate. Never replace the input TSDB, SDC or vectors.
set -euo pipefail
export EXAMPLE=$(cd "$1" && pwd)
export CROC_SCRIPTS=$(cd -- "$(dirname -- "$0")" && pwd)
out=$(mktemp -d "$PWD/croc_eco.XXXXXXXX")
echo "ECO work: $out"
cd "$out"
mkdir -p work run/5.generate_atpg_patterns run/6.validate_mbist_gate_level
gate=tsdb_outdir/dft_inserted_designs/croc_chip_gate.dft_inserted_design/croc_chip.vg
sha256sum "$EXAMPLE/$gate" > original.sha256
dc_shell -f "$CROC_SCRIPTS/buffer.tcl" > tree.log 2>&1
if grep -E '^Error:|^Fatal:|^Tessent SDC Warning:' tree.log; then exit 1; fi
grep -qx 'CROC_BUFFER_DONE' tree.log
grep -E '^DRIVER |^CROC_LOCKED |^DELTA ' tree.log
test "$(grep -c 'tessent_persistent_cell_scan_en_buf' croc_chip.vg)" = 2
grep -H 'Total cell area' before_area.rpt area.rpt
grep -H 'slack (' raw.rpt after.rpt
python3 - <<'END'
import re
def worst(path):
    with open(path) as f:
        return min(map(float,re.findall(r'slack \((?:MET|VIOLATED)\)\s+(-?[0-9.]+)',f.read())))
if worst('after.rpt') <= worst('raw.rpt'):
    raise SystemExit('Scan enable timing did not improve')
END
fm_shell -f "$CROC_SCRIPTS/equiv.tcl" > fm.log 2>&1
if grep -E '^[[:space:]]*(Error:|Fatal:)' fm.log; then exit 1; fi
grep -q 'No unmatched points' unmatched.rpt
grep -qx 'CROC_EQ 1' fm.log
grep 'Verification SUCCEEDED' fm.log
grep -E 'Passing \(equivalent\)|Failing \(not equivalent\)|Unread ' fm.log
ln -s "$EXAMPLE/../tech" tech
cp -a "$EXAMPLE/tsdb_outdir" run/
test ! -L "run/$gate"
cp croc_chip.vg "run/$gate"
cmp croc_chip.vg "run/$gate"
ln -s "$EXAMPLE/3.synthesize_rtl" run/
cp "$EXAMPLE"/5.gen*/{transition.do,3.run_sims} run/5.generate_atpg_patterns/
cp -a "$EXAMPLE"/5.gen*/patterns run/5.generate_atpg_patterns/
cp "$EXAMPLE"/6.val*/run_mbist_gate_sim run/6.validate_mbist_gate_level/
bash "$CROC_SCRIPTS/window.sh" "$out/run" > window.log 2>&1
grep '^OCC_WINDOW_PASSED' window.log
(cd run/6.validate_mbist_gate_level && ./run_mbist_gate_sim) > gate.log 2>&1
if grep -E '^[[:space:]]*(//[[:space:]]*)?(Error|Fatal):' gate.log; then exit 1; fi
grep -E 'pass +4 +fail +0([[:space:]]|$)' gate.log
for test in ICLNetwork JtagBscanPatterns MemoryBist_P1 MemoryBist_ParallelRetentionTest_P1; do
    log=run/6.validate_mbist_gate_level/simulation_outdir/croc_chip_gate.simulation_signoff/$test.simulation/transcript
    grep -Eq 'Number of miscompares += +0[[:space:]]*$' "$log"
    grep -Eq 'Errors: +0,' "$log"
    if grep -Eq 'Errors: +[1-9]|Number of miscompares += +[1-9]|\*\* (Error|Fatal):' "$log"; then exit 1; fi
done
bash run/5.generate_atpg_patterns/3.run_sims > patterns.log 2>&1
grep '^SIM_CHECK: ALL PASSED' patterns.log
cmp croc_chip.vg "run/$gate"
sha256sum -c original.sha256
echo 'ECO_REPLAY_PASSED (original patterns only, no timing signoff or new fault grading)'
