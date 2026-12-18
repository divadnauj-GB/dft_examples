#!/usr/bin/env bash
# Verify the actual artifacts of this example, including the debug descriptor.
set -euo pipefail
cd -- "$(dirname -- "$0")/.."
test -s 4.insert_scan/scan_cells.list
test -s tsdb_outdir/dft_inserted_designs/croc_chip_gate.dft_inserted_design/croc_chip.vg
summary=4.insert_scan/scan_drc_summary.rpt
test -s "$summary"
if grep -Eq '^(E4|E10):.*#fails=[1-9]' "$summary"; then
    echo "GPIO contention in scan mode: see $summary" >&2
    exit 1
fi
grep -q 'has 100 scan chains:' flow_logs/step4.log
echo "SCAN_CHECK: 100 EDT chains, no E4/E10 in scan DRC"
for kind in stuck transition; do
    case $kind in
        stuck) log=flow_logs/step5a.log ;;
        transition) log=flow_logs/step5b.log ;;
    esac
    n=$(awk '$1=="#test_patterns"{n=$2}END{print n}' "$log")
    test -n "$n"
    awk -v n="$n" '
        /^[[:space:]]*"pattern [0-9]+":/ {
            i=$2; sub(/".*/, "", i)
            if (i+0 != count+0) bad=1
            count++
        }
        /Total count Patterns:/ {sub(/^.*Total count Patterns:/,"");t=$1}
        END {if (bad || count!=n || t!=n || n<=0) exit 1}
    ' "5.generate_atpg_patterns/patterns/croc_chip_$kind.stil" || {
        echo "STIL count or sequence mismatch for $kind" >&2
        exit 1
    }
    echo "STIL_CHECK: $kind $n data patterns, chain tests excluded"
done
grep -q '^SIM_CHECK: ALL PASSED' flow_logs/step5c.log
for id in rtl1 rtl2 gate; do
    case $id in
        rtl1) dir=1.insert_bscan_mbist ;;
        rtl2) dir=2.insert_occ_edt ;;
        gate) dir=6.validate_mbist_gate_level ;;
    esac
    for test in JtagBscanPatterns ICLNetwork MemoryBist_P1 MemoryBist_ParallelRetentionTest_P1; do
        log=$dir/simulation_outdir/croc_chip_$id.simulation_signoff/$test.simulation/transcript
        grep -Eq 'Number of miscompares += +0[[:space:]]*$' "$log"
        grep -Eq 'Errors: +0,' "$log"
        if grep -Eq 'Errors: +[1-9]|Number of miscompares += +[1-9]|\*\* (Error|Fatal):' "$log"; then
            echo "Transcript failure: $log" >&2
            exit 1
        fi
    done
    echo "SUITE_CHECK: $id 4/4"
done
for mode in rtl gate; do
    bash checks/check_hartinfo.sh "$mode" >"flow_logs/hartinfo_$mode.log" 2>&1 || {
        tail -15 "flow_logs/hartinfo_$mode.log" >&2
        exit 1
    }
    grep 'HARTINFO actual' "flow_logs/hartinfo_$mode.log"
done
echo "ARTIFACT CHECKS PASSED (not timing signoff)"
