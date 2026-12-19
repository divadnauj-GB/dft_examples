#!/usr/bin/env bash
set -euo pipefail

# Isolated experiment runner for Example 1 Lightweight 100-TP TPI + Scan + ATPG + Questa 4-sim.
# Usage: bash checks/experiments/run_tpi100_experiment.sh [SRC_EXAMPLE_DIR] [WORK_DIR]

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SRC_EX="${1:-$(cd "${SCRIPT_DIR}/../.." && pwd)}"
WORK_DIR="${2:-${SRC_EX}/../work_ex1_tpi100}"
TECH_DIR="$(cd "${SRC_EX}/../tech" && pwd)"

mkdir -p "${WORK_DIR}"
ln -sfn "${TECH_DIR}" "${WORK_DIR}/tech"
rm -rf "${WORK_DIR}/1.croc_soc_mbist_edt_flat"
cp -a "${SRC_EX}" "${WORK_DIR}/1.croc_soc_mbist_edt_flat"

EX="${WORK_DIR}/1.croc_soc_mbist_edt_flat"
rm -rf "${EX}/tsdb_outdir/dft_inserted_designs/croc_chip_gate.dft_inserted_design" \
       "${EX}/tsdb_outdir/logic_test_cores" \
       "${EX}/tsdb_outdir/patterns" \
       "${EX}/5.generate_atpg_patterns/patterns"

cp "${SCRIPT_DIR}/run_scan_insertion_tpi100" "${EX}/4.insert_scan/run_scan_insertion"
chmod +x "${EX}/4.insert_scan/run_scan_insertion"

(cd "${EX}/4.insert_scan" && ./run_scan_insertion)
(cd "${EX}/5.generate_atpg_patterns" && bash run_atpg.sh)
(cd "${EX}" && bash checks/check_hartinfo.sh)

echo "TPI100_EXPERIMENT_DONE: ${EX}"
