#!/usr/bin/env bash
# Simulate tool exits and log contents only, without an EDA license.
set -euo pipefail
cd -- "$(dirname -- "$0")"
tmp=$(mktemp -d "$PWD/.guard.XXXXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
x="$tmp/example"
mkdir -p "$tmp/bin" "$x/3.synthesize_rtl" "$x/5.generate_atpg_patterns/logfiles" "$tmp/tech/synopsys"
cp ../run_dft_flow.sh "$x/"
cp ../3.synthesize_rtl/run_dc_synthesis "$x/3.synthesize_rtl/"
cp ../5.generate_atpg_patterns/3.run_sims "$x/5.generate_atpg_patterns/"
chmod +x "$x/run_dft_flow.sh" "$x/3.synthesize_rtl/run_dc_synthesis" "$x/5.generate_atpg_patterns/3.run_sims"
export PATH="$tmp/bin:$PATH"
export MOCK_ROOT=$tmp
for lib in io stdcell; do echo stub > "$tmp/tech/synopsys/ihp-sg13g2_$lib.db"; done
cat > "$tmp/bin/stub" <<'EOF'
#!/usr/bin/env bash
set -eu
case $(basename "$0") in
    vlib) mkdir -p "$1" ;;
    vlog)
        if [[ $CASE == badcompile ]]; then exit 17; fi
        if [[ $CASE == fakecompile ]]; then echo "Errors: 1, Warnings: 0"; fi ;;
    vsim)
        if [[ $CASE == crashed ]]; then exit 9; fi
        if [[ $CASE == silent ]]; then exit 0; fi
        while [[ $1 != -l ]]; do shift; done
        {
            echo '# No error between simulated and expected patterns'
            case $CASE in
                chain) echo '# Mismatch at chain 21' ;;
                output) echo '# Mismatch at output PO' ;;
                broken) echo '# ** Fatal: simulator stopped' ;;
                truncated) exit 0 ;;
                logerrors) echo '# Errors: 3, Warnings: 2' ;;
            esac
            echo '# Errors: 0, Warnings: 1'
        } > "$2" ;;
    dc_shell)
        if [[ $CASE == dcfail ]]; then exit 7; fi
        if [[ $CASE == dcerror ]]; then echo 'Error: fake failure'; fi
        if [[ $CASE == noclock ]]; then echo "Warning: missing clock (UID-95)"; fi
        if [[ $CASE == stale ]]; then exit 0; fi
        sleep 0.02
        for f in croc_chip_synthesized.vg mbist_edt_{area,power,timing}.rpt; do echo 'stub' > "$f"; done
        echo 'Path Group: clk_i' >> mbist_edt_timing.rpt
        echo 'slack (VIOLATED) -1.00' >> mbist_edt_timing.rpt ;;
    run_insert_bscan_mbist|run_insert_occ_edt|run_mbist_gate_sim)
        case $(basename "$0") in
            run_insert_bscan_mbist) id=rtl1 ;;
            run_insert_occ_edt) id=rtl2 ;;
            *) id=gate ;;
        esac
        sleep 0.02
        for test in ICLNetwork JtagBscanPatterns MemoryBist_P1 MemoryBist_ParallelRetentionTest_P1; do
            dir="simulation_outdir/croc_chip_$id.simulation_signoff/$test.simulation"
            mkdir -p "$dir"
            if [[ $CASE == missing && $id == rtl2 ]]; then continue; fi
            echo '# Number of miscompares = 0' > "$dir/transcript"
            echo '# Errors: 0, Warnings: 0' >> "$dir/transcript"
            if [[ $CASE == hold && $id == gate ]]; then echo '# Errors: 712, Warnings: 0' >> "$dir/transcript"; fi
        done
        echo 'unscheduled 0 queued 0 running 0 pass 4 fail 0' ;;
    run_scan_insertion)
        if [[ $CASE == scancrash ]]; then exit 5; fi ;;
    1.run_stuck_tessent_scan|2.run_transition_tessent_scan)
        echo "ATPG" >> "$MOCK_ROOT/calls"
        if [[ $CASE == atpgerror ]]; then echo '//  Error: aborted'; fi ;;
esac
EOF
chmod +x "$tmp/bin/stub"
for tool in vlib vlog vsim dc_shell; do ln -s stub "$tmp/bin/$tool"; done
for tool in 1.insert_bscan_mbist/run_insert_bscan_mbist 2.insert_occ_edt/run_insert_occ_edt \
            4.insert_scan/run_scan_insertion 5.generate_atpg_patterns/{1.run_stuck_tessent_scan,2.run_transition_tessent_scan} \
            6.validate_mbist_gate_level/run_mbist_gate_sim; do
    mkdir -p "$x/$(dirname "$tool")"; ln -s "$tmp/bin/stub" "$x/$tool"
done
check() {
    export CASE=$1 REQUIRE_TIMING_MET=0
    if [[ $CASE == strict ]]; then export REQUIRE_TIMING_MET=1; fi
    : > "$tmp/calls"
    local rc=0
    "$x/run_dft_flow.sh" > "$tmp/test.log" 2>&1 || rc=$?
    if [[ $rc != "$2" ]] || { [[ $CASE == scancrash ]] && [[ -s $tmp/calls ]]; }; then
        tail -20 "$tmp/test.log"; echo "FAIL $CASE rc=$rc expected=$2"; exit 1
    fi
    echo "PASS $CASE rc=$rc"
}
check normal 0
check silent 1
check badcompile 17
check fakecompile 1
check crashed 9
check chain 1
check output 1
check broken 1
check truncated 1
check logerrors 1
check dcfail 7
check dcerror 1
check noclock 1
check stale 1
check strict 1
check missing 1
check scancrash 5
check atpgerror 1
check hold 1
check recovery 0
