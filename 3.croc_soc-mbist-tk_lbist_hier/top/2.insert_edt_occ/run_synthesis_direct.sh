#!/usr/bin/env bash
set -euo pipefail

# Foreground workaround for top/2.insert_edt_occ when Tessent's background synthesis
# manager hangs waiting on dc_shell.
# Run from: 3.croc_soc-mbist-tk_lbist_hier/top/2.insert_edt_occ/
# Prerequisite: run_edt_occ_insertion has already generated synthesis_outdir/synthesis.script
# and synthesis_outdir/file_copy.script.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "${SCRIPT_DIR}"

export PDK_ROOT_SYN="$(cd "${SCRIPT_DIR}/../../../tech" && pwd)"
SYN_DIR="${SCRIPT_DIR}/synthesis_outdir"
GATE2_DIR="${SCRIPT_DIR}/../tsdb_outdir/dft_inserted_designs/croc_chip_top_gate2.dft_inserted_design"

if [[ ! -f "${SYN_DIR}/synthesis.script" ]]; then
    echo "ERROR: ${SYN_DIR}/synthesis.script not found. Run ./run_edt_occ_insertion first." >&2
    exit 1
fi

echo "=== [1/3] Running synthesis.script in foreground (PDK_ROOT_SYN=${PDK_ROOT_SYN}) ==="
(cd "${SYN_DIR}" && bash synthesis.script)

echo "=== [2/3] Running file_copy.script ==="
(cd "${SYN_DIR}" && bash file_copy.script)

echo "=== [3/3] Assembling croc_chip_top.vg (vg_no_instruments + synthesized instruments) ==="
OUT_VG="${GATE2_DIR}/croc_chip_top.vg"
if [[ -f "${GATE2_DIR}/croc_chip_top.vg_no_instruments" ]]; then
    cp "${GATE2_DIR}/croc_chip_top.vg_no_instruments" "${OUT_VG}"
    shopt -s nullglob
    for vfile in "${GATE2_DIR}"/*.vg; do
        [[ "${vfile}" == "${OUT_VG}" ]] && continue
        cat "${vfile}" >> "${OUT_VG}"
    done
    echo "ASSEMBLED: ${OUT_VG}"
fi

echo "=== Optional IJTAG verification ==="
echo "Run: tessent -shell -log logfiles/run_top02_verify.log -replace -dofile run_top02_verify.do"
