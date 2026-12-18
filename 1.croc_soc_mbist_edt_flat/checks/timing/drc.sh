#!/usr/bin/env bash
# Preserve the full messages behind Tessent's warning summaries.
set -euo pipefail
ex=$(cd "$1" && pwd)
out=$(mktemp -d "$PWD/croc_flat.XXXXXXXX")
echo "DRC work: $out"
cd "$out"
ln -s "$ex/../tech" tech
mkdir -p run/{3.synthesize_rtl,4.insert_scan,5.generate_atpg_patterns}
cp -a "$ex/tsdb_outdir" run/
cp "$ex/3.synthesize_rtl/croc_chip_synthesized.vg" run/3.synthesize_rtl/
export SCAN_TOOL=Tessent_Scan
for stage in 4.insert_scan 5.generate_atpg_patterns; do
    cd "$out/run/$stage"
    case $stage in
        4.*) src=run_scan_insertion ;;
        5.*) src=transition.do ;;
    esac
    sed -n '/^set PDK_ROOT/,/^set_system_mode analysis/p' "$ex/$stage/$src" > inspect.do
    grep -qx 'set_system_mode analysis' inspect.do
    cat >> inspect.do <<'EOF'
report_flattener_rules > summary.rpt
foreach rule {FN1 FN4 FP5} {
    report_flattener_rules $rule -verbose > $rule.rpt
}
report_drc_rules -fails_summary > drc.rpt
report_drc_rules D5 -verbose > D5.rpt
exit
EOF
    tessent -shell -dofile inspect.do > inspect.log 2>&1
    if grep -E '^// +(Error|Fatal):' inspect.log; then exit 1; fi
    if grep -E '^(E4|E10):.*#fails=[1-9]' drc.rpt; then exit 1; fi
    for rule in FN1 FN4 FP5; do
        n=$(awk -v rule="$rule:" '$2==rule{sub("fails=","",$3);print $3}' summary.rpt)
        count=$(grep -c " $rule-[0-9]" "$rule.rpt" || true)
        test "$count" = "$n"
        echo "$stage $rule $count"
    done
    expected=$(awk '$1=="D5:"{sub("#fails=","",$2); print $2}' drc.rpt)
    test "$(grep -c '(D5-[0-9]' D5.rpt)" = "$expected"
    echo "$stage D5 $expected"
done
echo DRC_REPORTS_COMPLETE
