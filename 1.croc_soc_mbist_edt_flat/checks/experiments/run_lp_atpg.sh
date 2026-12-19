#!/usr/bin/env bash
set -euo pipefail

# Isolated runner for Example 1 Low-Power Capture ATPG (hard peak WSA 20% cap) + Questa verify.
# Usage: bash checks/experiments/run_lp_atpg.sh [EXAMPLE_DIR] [OUT_DIR]

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
EXAMPLE_DIR="${1:-$(cd "${SCRIPT_DIR}/../.." && pwd)}"
OUT_DIR="${2:-${EXAMPLE_DIR}/work_lp_wsa20}"
PDK_ROOT="$(cd "${EXAMPLE_DIR}/../tech" && pwd)"
TSDB_SRC="${EXAMPLE_DIR}/tsdb_outdir"
GATE_VG="${TSDB_SRC}/dft_inserted_designs/croc_chip_gate.dft_inserted_design/croc_chip.vg"

mkdir -p "${OUT_DIR}/logfiles" "${OUT_DIR}/patterns"

export PDK_ROOT TSDB_SRC OUT_DIR
tessent -shell -log "${OUT_DIR}/logfiles/stuck_wsa20.log" -replace \
    -dofile "${SCRIPT_DIR}/run_lp_stuck_wsa20.do"
tessent -shell -log "${OUT_DIR}/logfiles/trans_wsa20.log" -replace \
    -dofile "${SCRIPT_DIR}/run_lp_trans_wsa20.do"

# QuestaSim parallel verification for both LP pattern sets
cd "${OUT_DIR}"
rm -rf work_sim
vlib work_sim
vlog -work work_sim +define+FUNCTIONAL \
    "${PDK_ROOT}/ihp-sg13g2/libs.ref/sg13g2_stdcell/verilog/sg13g2_stdcell.v" \
    "${PDK_ROOT}/ihp-sg13g2/libs.ref/sg13g2_io/verilog/sg13g2_io.v" \
    "${PDK_ROOT}/ihp-sg13g2/libs.ref/sg13g2_sram/t-verilog/RM_IHPSG13_1P_256x64_c2_bm_bist.v" \
    "${GATE_VG}" \
    "${OUT_DIR}/patterns/stuck_wsa20_parallel.v" \
    "${OUT_DIR}/patterns/trans_wsa20_parallel.v"

vsim -c -voptargs="+acc" +nospecify +notimingchecks +NEWPATH="${OUT_DIR}" \
    -lib work_sim croc_chip_stuck_wsa20_parallel_v_ctl \
    -do "run -all; quit -f" -l "${OUT_DIR}/logfiles/sim_stuck_wsa20.log"

vsim -c -voptargs="+acc" +nospecify +notimingchecks +NEWPATH="${OUT_DIR}" \
    -lib work_sim croc_chip_trans_wsa20_parallel_v_ctl \
    -do "run -all; quit -f" -l "${OUT_DIR}/logfiles/sim_trans_wsa20.log"

echo "LP_ATPG_AND_SIM_DONE: ${OUT_DIR}"
