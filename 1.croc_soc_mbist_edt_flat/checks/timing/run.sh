#!/usr/bin/env bash
# Usage: bash checks/timing/run.sh [absolute example directory]
# Reports only. STRICT_TIMING=1 rejects violations and uncovered endpoints.
set -euo pipefail
export CROC_SCRIPTS=$(cd -- "$(dirname -- "$0")" && pwd)
export EXAMPLE=$(cd -- "${1:-$CROC_SCRIPTS/../..}" && pwd)
test -s "$EXAMPLE/3.synthesize_rtl/croc_chip_synthesized.vg"
command -v dc_shell >/dev/null
out=$(mktemp -d "$PWD/croc_sta.XXXXXXXX")
echo "Reports: $out"
for view in before synth scan shift_reference shift stuck_shift slow; do
    mkdir -p "$out/$view/work"
    (
        cd "$out/$view"
        export CROC_VIEW=$view
        dc_shell -f "$CROC_SCRIPTS/views.tcl" > dc.log 2>&1
        grep -q "^CROC_REPORT_COMPLETE $view" dc.log
        if grep -E '^Error:|^Fatal:|^CROC_CONSTRAINT_FAIL:' dc.log; then exit 1; fi
        if [[ $view != before ]]; then
            if grep -q '^Tessent SDC Warning:' dc.log; then exit 1; fi
            grep -Eq '^jtag_tck_i +100\.00 ' clocks.rpt
            for pin in unused{3,4,5}_i unused{4,5,6}_o; do
                grep -q 'slack (' "$pin.rpt"
                case "$pin" in
                    *_i) grep -q 'clock tessent_virtual_force_pi ' "$pin.rpt" ;;
                    *_o) grep -q 'clock tessent_virtual_measure_po ' "$pin.rpt" ;;
                esac
            done
        fi
        grep -q 'Checking unconstrained_endpoints' check.rpt
        grep -q 'slack (' setup.rpt
        grep -q 'slack (' hold.rpt
        case "$view" in
            shift|stuck_shift|slow) test "$(grep -c '^CROC_OCC ' dc.log)" = 6 ;;
        esac
        case "$view" in
            *shift) test "$(grep -c 'clocked by tessent_test_clock)' pair.rpt)" = 2 ;;
        esac
        echo "REPORT_OK $view"
    )
done
python3 "$CROC_SCRIPTS/summary.py" "$out"
