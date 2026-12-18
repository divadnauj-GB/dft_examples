#!/usr/bin/env bash
# Run Example 1 from any directory. Keep tool failures visible to callers.
set -euo pipefail
cd -- "$(dirname -- "$0")"
mkdir -p flow_logs
run() {
    local label=$1 directory=$2 tool=$3
    echo "START $label $(date -Is)"
    (cd "$directory" && "./$tool") 2>&1 | tee "flow_logs/$label.log" || {
        local rc=$?
        echo "FAILED $label (rc=$rc)" >&2
        return "$rc"
    }
    if grep -Eq '^[[:space:]]*(//[[:space:]]*)?(Error|Fatal):' "flow_logs/$label.log"; then
        echo "FAILED $label (tool reported errors)" >&2
        return 1
    fi
    echo "DONE $label $(date -Is)"
}

# The signoff suite of this specific example contains four required tests.
suite() {
    local label=$1 directory=$2 tool=$3 design=$4 test log
    local root="$directory/simulation_outdir/croc_chip_$design.simulation_signoff"
    local stamp="flow_logs/$label.start"
    touch "$stamp"
    run "$label" "$directory" "$tool"
    grep -Eq 'pass +4 +fail +0([[:space:]]|$)' "flow_logs/$label.log" || {
        echo "FAILED $label (missing 4/4 summary)" >&2
        return 1
    }
    for test in ICLNetwork JtagBscanPatterns MemoryBist_P1 MemoryBist_ParallelRetentionTest_P1; do
        log="$root/$test.simulation/transcript"
        if [[ ! -s $log || ! $log -nt $stamp ]] ||
           ! grep -Eq 'Number of miscompares += +0[[:space:]]*$' "$log" ||
           ! grep -Eq 'Errors: +0,' "$log" ||
           grep -Eq 'Errors: +[1-9]|Number of miscompares += +[1-9]|\*\* (Error|Fatal):' "$log"; then
            echo "FAILED $label (missing, stale or failed transcript: $log)" >&2
            return 1
        fi
    done
    echo "VERIFIED $label (4 transcripts)"
}

suite step1 1.insert_bscan_mbist run_insert_bscan_mbist rtl1
suite step2 2.insert_occ_edt run_insert_occ_edt rtl2
run step3 3.synthesize_rtl run_dc_synthesis
run step4 4.insert_scan run_scan_insertion
run step5a 5.generate_atpg_patterns 1.run_stuck_tessent_scan
run step5b 5.generate_atpg_patterns 2.run_transition_tessent_scan
run step5c 5.generate_atpg_patterns 3.run_sims
suite step6 6.validate_mbist_gate_level run_mbist_gate_sim gate
echo 'FUNCTIONAL FLOW PASSED (not timing signoff)'
