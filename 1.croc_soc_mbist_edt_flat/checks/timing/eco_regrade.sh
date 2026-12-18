#!/usr/bin/env bash
# DFT-007: Isolated fault re-grading for an ECO candidate netlist (Linux EDA only).
# Never overwrites mainline TSDB, gate netlist, or ATPG vectors.
# Usage: bash eco_regrade.sh <mainline_example_dir> <eco_croc_chip_vg>
set -euo pipefail

if [[ $# -ne 2 ]]; then
    echo "Usage: $0 <mainline_example_dir> <eco_croc_chip_vg>" >&2
    exit 2
fi

MAIN_EX="$(cd -- "$1" && pwd)"
ECO_VG="$(cd -- "$(dirname -- "$2")" && pwd)/$(basename -- "$2")"
GATE_REL="tsdb_outdir/dft_inserted_designs/croc_chip_gate.dft_inserted_design/croc_chip.vg"

test -s "$MAIN_EX/$GATE_REL"
test -s "$ECO_VG"
if cmp -s "$MAIN_EX/$GATE_REL" "$ECO_VG"; then
    echo "ERROR: ECO netlist is byte-identical to mainline; refusing redundant run." >&2
    exit 1
fi

OUT_DIR="$(mktemp -d "$PWD/croc_eco_regrade.XXXXXXXX")"
echo "ECO regrade workspace: $OUT_DIR"
cd -- "$OUT_DIR"

sha256sum "$MAIN_EX/$GATE_REL" "$ECO_VG" > inputs.sha256
ln -s "$MAIN_EX/../tech" tech
mkdir -p run
cp -a "$MAIN_EX/tsdb_outdir" run/
cp -a "$MAIN_EX/5.generate_atpg_patterns" run/
cp -a "$MAIN_EX/checks" run/
ln -s "$MAIN_EX/3.synthesize_rtl" run/

test ! -L "run/$GATE_REL"
cp -- "$ECO_VG" "run/$GATE_REL"
cmp -- "$ECO_VG" "run/$GATE_REL"

# Re-run stuck-at and transition ATPG + simulation inside isolated run/ directory
(
    cd run/5.generate_atpg_patterns
    rm -rf patterns logfiles
    mkdir -p patterns logfiles
    export SCAN_TOOL=Tessent_Scan
    bash 1.run_stuck_tessent_scan > ../regrade_stuck.log 2>&1
    bash 2.run_transition_tessent_scan > ../regrade_transition.log 2>&1
    bash 3.run_sims > ../regrade_sims.log 2>&1
)

# Verify mainline netlist untouched and record ECO regrade coverage stats
sha256sum -c <(head -n 1 inputs.sha256)
grep -E 'test_coverage|fault_coverage|#test_patterns|uncollapsed' \
    run/5.generate_atpg_patterns/logfiles/1.run_stuck_tessent_scan.log \
    run/5.generate_atpg_patterns/logfiles/2.run_transition_tessent_scan.log | tee coverage_summary.txt
grep '^SIM_CHECK: ALL PASSED' run/regrade_sims.log
echo "ECO_REGRADE_PASSED (isolated candidate only; compare against mainline before promotion)"
