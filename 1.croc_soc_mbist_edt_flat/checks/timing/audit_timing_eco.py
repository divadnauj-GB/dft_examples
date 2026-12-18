#!/usr/bin/env python3
"""DFT-007: Offline auditor comparing Mainline vs ECO timing, constraint gaps, persistent cells, Formality, DRC, and fault bottlenecks.

Reads existing regression_2018 evidence strictly without modifying mainline or fabricating EDA runs.
Mainline and ECO candidate metrics are reported side-by-side and never mixed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_dc_summary(dc_log: Path) -> Dict[str, Dict]:
    views: Dict[str, Dict] = {}
    lines = dc_log.read_text(encoding="utf-8", errors="replace").splitlines()
    in_tbl = False
    for ln in lines:
        if ln.startswith("view\t"):
            in_tbl = True
            continue
        if in_tbl:
            if not ln.strip() or ln.startswith("TIMING_OPEN"):
                in_tbl = False
                continue
            cols = ln.split("\t")
            if len(cols) == 5:
                views[cols[0]] = {
                    "missing_input_delay": int(cols[1]),
                    "unconstrained_max": int(cols[2]),
                    "worst_setup_ns": float(cols[3]),
                    "worst_hold_ns": float(cols[4]),
                }
    return views


def parse_check_ports(check_rpt: Path) -> Dict[str, List[str]]:
    txt = check_rpt.read_text(encoding="utf-8", errors="replace")
    no_in: List[str] = []
    if "Checking no_input_delay..." in txt:
        sec = txt.split("Checking no_input_delay...", 1)[1].split("Checking unconstrained_endpoints...", 1)[0]
        if "--------------------" in sec:
            block = sec.split("--------------------", 1)[1].strip()
            no_in = [ln.strip() for ln in block.splitlines() if ln.strip() and not ln.startswith("Information:")]
    uncon: List[str] = []
    if "End point" in txt:
        sec = txt.split("End point", 1)[1].split("\n\n", 1)[0]
        uncon = [ln.strip() for ln in sec.splitlines()[1:] if ln.strip() and not ln.startswith("-")]
    return {"missing_input_delay_ports": no_in, "unconstrained_max_endpoints": uncon}


def parse_pt_log(pt_log: Path) -> Dict[str, Dict]:
    txt = pt_log.read_text(encoding="utf-8", errors="replace")
    out: Dict[str, Dict] = {}
    cur_view: Optional[str] = None
    for ln in txt.splitlines():
        m = re.match(r"REPORT_OK\s+(\S+)", ln.strip())
        if m:
            cur_view = m.group(1)
            out[cur_view] = {}
            continue
        if cur_view:
            ms = re.match(r"(\S+\.rpt):\s+slack\s+\((MET|VIOLATED)\)\s+(-?[0-9.]+)", ln.strip())
            if ms:
                out[cur_view][ms.group(1)] = {"status": ms.group(2), "slack_ns": float(ms.group(3))}
    return out


def parse_eco_log(eco_log: Path) -> Dict:
    txt = eco_log.read_text(encoding="utf-8", errors="replace")
    m_drv = re.search(r"DRIVER\s+(\S+)\s+LOADS\s+(\d+)", txt)
    m_lock = re.search(r"CROC_LOCKED\s+(\d+)", txt)
    m_delta = re.search(r"DELTA\s+(\d+)", txt)
    m_area0 = re.search(r"(?:^|\n)before_area\.rpt:Total cell area:\s+([0-9.]+)", txt)
    m_area1 = re.search(r"(?:^|\n)area\.rpt:Total cell area:\s+([0-9.]+)", txt)
    m_raw = re.search(r"raw\.rpt:\s+slack\s+\(VIOLATED\)\s+(-?[0-9.]+)", txt)
    m_aft = re.search(r"after\.rpt:\s+slack\s+\(VIOLATED\)\s+(-?[0-9.]+)", txt)
    m_pass = re.search(r"Passing \(equivalent\).*\s(\d+)\s*$", txt, re.M)
    m_fail = re.search(r"Failing \(not equivalent\).*\s(\d+)\s*$", txt, re.M)
    m_unr = re.search(r"Unread\s+.*\s(\d+)\s*$", txt, re.M)
    area0 = float(m_area0.group(1))
    area1 = float(m_area1.group(1))
    return {
        "scan_en_driver": m_drv.group(1),
        "scan_en_loads": int(m_drv.group(2)),
        "persistent_cells_locked": int(m_lock.group(1)),
        "buffers_added_delta": int(m_delta.group(1)),
        "area_before": area0,
        "area_after": area1,
        "area_increase_pct": round((area1 - area0) / area0 * 100.0, 2),
        "scan_en_slack_before_ns": float(m_raw.group(1)),
        "scan_en_slack_after_ns": float(m_aft.group(1)),
        "formality_passing": int(m_pass.group(1)),
        "formality_failing": int(m_fail.group(1)),
        "formality_unread": int(m_unr.group(1)),
        "occ_window_passed": "OCC_WINDOW_PASSED" in txt,
        "sim_check_all_passed": "SIM_CHECK: ALL PASSED" in txt,
        "fault_regrading_done": False,
        "replaces_mainline": False,
    }


def parse_drc_log(drc_log: Path) -> Dict[str, Dict[str, int]]:
    out: Dict[str, Dict[str, int]] = {}
    for ln in drc_log.read_text(encoding="utf-8", errors="replace").splitlines():
        m = re.match(r"(\S+)\s+(FN1|FN4|FP5|D5)\s+(\d+)", ln.strip())
        if m:
            out.setdefault(m.group(1), {})[m.group(2)] = int(m.group(3))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="DFT-007 offline timing/constraint/ECO/fault audit")
    ap.add_argument(
        "--reg-root",
        type=Path,
        default=Path(__file__).resolve().parents[4] / "xiazai/dft_examples_pr/Croc_第二轮_20261217/regression_2018",
    )
    ap.add_argument("--json-out", type=Path, required=True)
    args = ap.parse_args()

    R = args.reg_root.resolve()
    vg_main = R / "1.croc_soc_mbist_edt_flat/tsdb_outdir/dft_inserted_designs/croc_chip_gate.dft_inserted_design/croc_chip.vg"
    vg_eco = R / "croc_eco.2BsQpezk/croc_chip.vg"

    main_dc = parse_dc_summary(R / "dc.log")
    eco_dc = parse_dc_summary(R / "ecodc.log")
    tdr_dc = parse_dc_summary(R / "tdr/dc.log")
    main_pt = parse_pt_log(R / "pt.log")
    eco_pt = parse_pt_log(R / "ecopt.log")
    eco_meta = parse_eco_log(R / "eco.log")
    drc = parse_drc_log(R / "drc.log")

    synth_gaps = parse_check_ports(R / "croc_sta.CFI5iwEv/synth/check.rpt")
    shift_gaps = parse_check_ports(R / "croc_sta.CFI5iwEv/shift/check.rpt")
    tdr_shift_gaps = parse_check_ports(R / "tdr/croc_sta.a1cviAqn/shift/check.rpt")

    stuck_fj = json.loads((R / "faults/stuck_faults.json").read_text(encoding="utf-8"))
    trans_fj = json.loads((R / "faults/transition_faults.json").read_text(encoding="utf-8"))

    # Verify non-negotiable invariants
    assert vg_main.exists() and vg_eco.exists()
    h_main = sha256_file(vg_main)
    h_eco = sha256_file(vg_eco)
    assert h_main != h_eco, "Mainline and ECO netlists must remain distinct!"
    assert eco_meta["persistent_cells_locked"] == 697
    assert eco_meta["formality_passing"] == 7184 and eco_meta["formality_failing"] == 0 and eco_meta["formality_unread"] == 4
    assert len(synth_gaps["missing_input_delay_ports"]) == 37
    assert len(synth_gaps["unconstrained_max_endpoints"]) == 40
    assert len(shift_gaps["missing_input_delay_ports"]) == 3
    assert len(tdr_shift_gaps["unconstrained_max_endpoints"]) == 8

    report = {
        "task": "DFT-007",
        "timing_signoff_status": "OPEN_NOT_CONVERGED",
        "commercial_eda_executed_locally": False,
        "netlists_separate": {
            "mainline_gate_vg": {"path": str(vg_main), "sha256": h_main},
            "eco_candidate_vg": {"path": str(vg_eco), "sha256": h_eco},
        },
        "mainline_dc_views": main_dc,
        "eco_dc_views": eco_dc,
        "tdr_shift_experiment_dc_views": tdr_dc,
        "mainline_pt_views": main_pt,
        "eco_pt_views": eco_pt,
        "eco_candidate_summary": eco_meta,
        "constraint_gaps": {
            "synth_missing_input_delay_count": len(synth_gaps["missing_input_delay_ports"]),
            "synth_missing_input_delay_non_gpio": [p for p in synth_gaps["missing_input_delay_ports"] if not p.startswith("gpio")],
            "synth_unconstrained_max_count": len(synth_gaps["unconstrained_max_endpoints"]),
            "synth_unconstrained_max_non_gpio": [p for p in synth_gaps["unconstrained_max_endpoints"] if not p.startswith("gpio")],
            "shift_missing_input_delay_ports": shift_gaps["missing_input_delay_ports"],
            "tdr_shift_remaining_unconstrained_endpoints": tdr_shift_gaps["unconstrained_max_endpoints"],
            "note": "Do NOT fill board I/O delays with fabricated 0 ns; supply real loadboard/PCB budget via board_io_budget_template.tcl.",
        },
        "drc_counts": drc,
        "fault_bottlenecks": {
            "stuck_total_uncollapsed": stuck_fj.get("total") if isinstance(stuck_fj, dict) else None,
            "transition_total_uncollapsed": trans_fj.get("total") if isinstance(trans_fj, dict) else None,
            "audit_log_lines": (R / "faults/audit.log").read_text(encoding="utf-8", errors="replace").strip().splitlines(),
        },
        "convergence_prerequisites": [
            "Real board/loadboard I/O delay budgets for 32 GPIO + 8 external outputs + 5 non-GPIO inputs (no fabricated 0 ns).",
            "Physical P&R + extracted parasitics (SPEF) + multi-corner STA (typical + 500k wireload is pre-layout estimate only).",
            "Isolated fault re-grading (stuck-at + transition) on ECO candidate netlist (+1,741 buffers) via eco_regrade.sh before any mainline promotion.",
        ],
    }

    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.json_out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        f"DFT-007 AUDIT OK: status={report['timing_signoff_status']}, "
        f"mainline_clk_i={main_dc['synth']['worst_setup_ns']}ns, "
        f"eco_scan_en={eco_meta['scan_en_slack_before_ns']}->{eco_meta['scan_en_slack_after_ns']}ns "
        f"(+{eco_meta['buffers_added_delta']} bufs, +{eco_meta['area_increase_pct']}%, FM={eco_meta['formality_passing']}/0/{eco_meta['formality_unread']} unread), "
        f"gaps=37in/40out (tdr_shift=0in/8out)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
