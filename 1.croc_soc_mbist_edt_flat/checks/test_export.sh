#!/usr/bin/env bash
# Test export guards without commercial tools. Run on Linux from any directory.
set -euo pipefail
cd -- "$(dirname -- "$0")"
tmp=$(mktemp -d "$PWD/.atpg.XXXXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
cp ../5.generate_atpg_patterns/{run_atpg.sh,1.run_stuck_tessent_scan,2.run_transition_tessent_scan,stuck.do,transition.do} "$tmp/"
cd "$tmp"
cat > tessent <<'EOF'
#!/usr/bin/env bash
set -eu
log=$3
kind=${6%.do}
if [[ $CASE == crash ]]; then exit 9; fi
if [[ $CASE == stale ]]; then exit 0; fi
sleep 0.025
echo '#test_patterns 6' >"$log"
if [[ $CASE == hidden ]]; then echo '//  Error: export failed' >>"$log"; fi
base=patterns/croc_chip_$kind
for file in "$base"_{parallel,serial}.v{,.cfg,.0.vec}; do
    if [[ $CASE == novec && $file == *_parallel.v.0.vec ]]; then continue; fi
    echo stub > "$file"
done
count=6
if [[ $CASE == sampled ]]; then count=2; fi
{
    for ((i=0;i<count;i++)); do
        if [[ $CASE == partial && $i == 5 ]]; then continue; fi
        echo "  \"pattern $i\":"
    done
    echo "  Ann {* Total count Patterns:$count  Vectors:12  TesterCycles:34 *}"
} > "$base.stil"
EOF
chmod +x tessent
export PATH="$PWD:$PATH"
for kind in stuck transition; do
    # The export must precede the first sampling directive.
    awk '/^write_patterns .*\.stil /{full=NR} /^set_pattern_filtering/{sample=NR}
        END{exit !(full && sample && full<sample)}' "$kind.do"
    for c in normal crash hidden stale sampled partial novec recovery; do
        export CASE=$c
        rc=0
        bash ?.run_"$kind"_tessent_scan > test.log 2>&1 || rc=$?
        case $c in
            normal|recovery) expect=0 ;;
            crash) expect=9 ;;
            *) expect=1 ;;
        esac
        if [[ $rc != "$expect" ]]; then
            echo "FAIL $kind $c: rc=$rc, expected=$expect"; cat test.log; exit 1
        fi
        echo "PASS $kind $c rc=$rc"
    done
done
