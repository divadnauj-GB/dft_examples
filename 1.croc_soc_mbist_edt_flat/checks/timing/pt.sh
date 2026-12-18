#!/usr/bin/env bash
# Usage: bash checks/timing/pt.sh [absolute example directory]
# PrimeTime: focused OCC test. DC run.sh covers the composite views.
set -euo pipefail
export CROC_SCRIPTS=$(cd -- "$(dirname -- "$0")" && pwd)
export EXAMPLE=$(cd -- "${1:-$CROC_SCRIPTS/../..}" && pwd)
command -v pt_shell >/dev/null
out=$(mktemp -d "$PWD/croc_pt.XXXXXXXX")
echo "Reports: $out"
for view in shift_reference shift stuck_shift fast; do
    mkdir -p "$out/$view"
    (
        cd "$out/$view"
        export CROC_VIEW=$view
        pt_shell -f "$CROC_SCRIPTS/pt.tcl" > pt.log 2>&1
        if grep -E '^Error:|^Fatal:|^CROC_CONSTRAINT_FAIL:|^Tessent SDC Warning:' pt.log; then exit 1; fi
        grep -q "^CROC_REPORT_COMPLETE $view" pt.log
        for file in setup hold; do grep -q 'slack (' "$file.rpt"; done
        if [[ $view != shift_reference ]]; then test "$(grep -c '^CROC_OCC ' pt.log)" = 6; fi
        if [[ $view != fast ]]; then
            for file in pair shift_min shift_max; do grep -q 'slack (' "$file.rpt"; done
            grep '^PROBE' pt.log
            if [[ $view != shift_reference ]]; then
                for bit in 0 11; do grep -qx "PROBE $bit clocks tessent_test_clock" pt.log; done
                test "$(grep -c 'clocked by tessent_test_clock)' pair.rpt)" = 2
            fi
        fi
        echo "REPORT_OK $view"
        grep -H 'slack (' *.rpt
    )
done
echo 'PT_REPORTS_COMPLETE (inspect slack and check.rpt before signoff)'
