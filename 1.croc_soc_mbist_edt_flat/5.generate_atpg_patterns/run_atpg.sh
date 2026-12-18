#!/usr/bin/env bash
# Keep tester data complete; only the serial Verilog smoke test is sampled.
set -euo pipefail
cd -- "$(dirname -- "$0")"
case "$1" in
    stuck|transition) kind=$1 ;;
    *) exit 2 ;;
esac
mkdir -p patterns logfiles
export SCAN_TOOL=Tessent_Scan
log="logfiles/$2.log"
stamp="logfiles/$kind.start"
touch "$stamp"
tessent -shell -log "$log" -replace -dofile "$kind.do"
if [[ ! -s $log || ! $log -nt $stamp ]] || grep -Eq '^[[:space:]]*(//[[:space:]]*)?(Error|Fatal):' "$log"; then
    echo "ATPG_FAILED: check $log" >&2
    exit 1
fi
base="patterns/croc_chip_$kind"
for file in "$base.stil" "$base"_{serial,parallel}.v{,.cfg,.0.vec}; do
    if [[ ! -s $file || ! $file -nt $stamp ]]; then
        echo "ATPG_FAILED: missing or stale $file" >&2
        exit 1
    fi
done
expected=$(awk '$1=="#test_patterns" {n=$2} END{print n}' "$log")
actual=$(awk '/Total count Patterns:/ {sub(/^.*Total count Patterns:/,""); print $1}' "$base.stil")
labels=$(awk '/^[[:space:]]*"pattern [0-9]+":/ {n++} END {print n+0}' "$base.stil")
if [[ ! $expected =~ ^[1-9][0-9]*$ || $expected != "$actual" || $expected != "$labels" ]]; then
    echo "ATPG_FAILED: $kind generated=$expected STIL=$actual labels=$labels" >&2
    exit 1
fi
echo "ATPG_CHECK: $kind STIL=$actual (full), serial Verilog sampled"
