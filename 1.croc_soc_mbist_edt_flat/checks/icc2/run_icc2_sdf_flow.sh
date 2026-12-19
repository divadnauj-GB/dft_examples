#!/usr/bin/env bash
set -euo pipefail

# End-to-end ICC2 Physical CTS + Route + Hold-Fix + Formality + Real-Delay SDF Questa flow.
# Usage: bash checks/icc2/run_icc2_sdf_flow.sh [EXAMPLE_DIR] [WORK_DIR]
#
# Requires: lm_shell, icc2_shell, fm_shell, vlib/vlog/vsim, python3.
# Honest boundary: without a foundry .tluplus parasitic file, ICC2 models cell + CTS
# delays with zero interconnect RC (TIM-102).

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
EXAMPLE_DIR="${1:-$(cd "${SCRIPT_DIR}/../.." && pwd)}"
WORK_DIR="${2:-${EXAMPLE_DIR}/work_icc2_cts}"
PDK_ROOT="$(cd "${EXAMPLE_DIR}/../tech" && pwd)"
GATE_VG="${EXAMPLE_DIR}/tsdb_outdir/dft_inserted_designs/croc_chip_gate.dft_inserted_design/croc_chip.vg"
PAT_BASE="${EXAMPLE_DIR}/5.generate_atpg_patterns"
MERGE_PY="${EXAMPLE_DIR}/checks/timing/merge_sdf_setuphold.py"

mkdir -p "${WORK_DIR}/logs" "${WORK_DIR}/ndm"
cd "${WORK_DIR}"

export PDK_ROOT GATE_VG
export TF_FILE="${SCRIPT_DIR}/sg13g2.tf"
export OUT_NDM="${WORK_DIR}/ndm"
export IMPL_VG="${WORK_DIR}/croc_chip_icc2_hold0.vg"

echo "=== [1/5] Building SG13G2 NDMs (lm_shell) ==="
lm_shell -f "${SCRIPT_DIR}/build_ndm.tcl" | tee logs/lm_build.log

echo "=== [2/5] ICC2 Floorplan + Placement + CTS + Route ==="
icc2_shell -f "${SCRIPT_DIR}/run_icc2_cts.tcl" | tee logs/icc2_cts.log

echo "=== [3/5] ICC2 Iterative Hold-Fix (sg13g2_dlygate4sd3_1) ==="
icc2_shell -f "${SCRIPT_DIR}/run_icc2_hold_insert.tcl" | tee logs/icc2_hold0.log

echo "=== [4/5] Formality Equivalence Check (gate vs icc2_hold0) ==="
fm_shell -f "${SCRIPT_DIR}/run_fm_hold0.tcl" | tee logs/fm_hold0.log

echo "=== [5/5] Merge SETUPHOLD SDF + Real-Delay Questa Simulation (NO +nospecify) ==="
python3 "${MERGE_PY}" "${WORK_DIR}/croc_chip_icc2_hold0.sdf" "${WORK_DIR}/sdf_icc2_hold0.sdf"

rm -rf work_hold0
vlib work_hold0
vlog -work work_hold0 \
    "${PDK_ROOT}/ihp-sg13g2/libs.ref/sg13g2_stdcell/verilog/sg13g2_stdcell.v" \
    "${PDK_ROOT}/ihp-sg13g2/libs.ref/sg13g2_io/verilog/sg13g2_io.v" \
    "${PDK_ROOT}/ihp-sg13g2/libs.ref/sg13g2_sram/t-verilog/RM_IHPSG13_1P_256x64_c2_bm_bist.v" \
    "${WORK_DIR}/croc_chip_icc2_hold0.vg" \
    "${PAT_BASE}/patterns/croc_chip_stuck_serial.v" \
    "${PAT_BASE}/patterns/croc_chip_transition_serial.v"

vsim -c -t 1ps -voptargs="+acc" +NEWPATH="${PAT_BASE}" \
    -sdfmax /croc_chip_stuck_serial_v_ctl/croc_chip_inst="${WORK_DIR}/sdf_icc2_hold0.sdf" \
    -lib work_hold0 croc_chip_stuck_serial_v_ctl \
    -do "run -all; quit -f" -l logs/sim_stuck_sdf_hold0.log

vsim -c -t 1ps -voptargs="+acc" +NEWPATH="${PAT_BASE}" \
    -sdfmax /croc_chip_transition_serial_v_ctl/croc_chip_inst="${WORK_DIR}/sdf_icc2_hold0.sdf" \
    -lib work_hold0 croc_chip_transition_serial_v_ctl \
    -do "run -all; quit -f" -l logs/sim_trans_sdf_hold0.log

echo "ICC2_SDF_FLOW_DONE: ${WORK_DIR}"
