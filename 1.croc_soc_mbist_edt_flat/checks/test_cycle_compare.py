#!/usr/bin/env python3
"""DFT-005 synthetic interface validation and regression harness for cycle_compare.py.

IMPORTANT PROVENANCE NOTICE:
Because no real SmarTest 8 / V93000 converter output exists yet in this environment,
every target table in this test script is explicitly tagged:
  data_origin = "synthetic_test_target"
  is_synthetic = true
Passing this suite validates ONLY the offline cycle-comparison interface and diagnostic accuracy;
it does NOT represent SmarTest 8 compilation or V93000 hardware validation.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import cycle_compare as cc  # noqa: E402


def run_cmd(cmd: List[str], cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")


def build_synthetic_rle_target(
    src_csv: Path,
    src_meta: Dict,
    out_rle_csv: Path,
    out_meta: Path,
    *,
    mutate_cycle: Optional[Callable[[int, Dict[str, Dict[str, str]]], Optional[Dict[str, Dict[str, str]]]]] = None,
    prepend_idle_cycles: int = 0,
    drop_last_cycles: int = 0,
) -> Dict:
    """Converts a canonical source CSV into a SYNTHETIC RLE-compressed target CSV with optional fault injection."""
    pins = list(src_meta["pins"])
    cycles: List[Dict[str, Dict[str, str]]] = []
    for cyc, bkt in cc.iter_canonical_cycles(src_csv, pins):
        bkt_copy = {p: dict(r) for p, r in bkt.items()}
        if mutate_cycle is not None:
            res = mutate_cycle(cyc, bkt_copy)
            if res is None:
                continue
            bkt_copy = res
        cycles.append(bkt_copy)

    if drop_last_cycles > 0:
        cycles = cycles[:-drop_last_cycles]

    if prepend_idle_cycles > 0:
        idle_bkt: Dict[str, Dict[str, str]] = {}
        # Build pure idle/masked cycle matching pin directions
        for p in pins:
            tmpl = dict(cycles[0][p])
            pdir = tmpl["pin_dir"]
            if pdir == "In":
                tg = tmpl["group_or_channel"].split("|")[0]
                act, masked, cmp_en, ev_ns = cc.encode_pin_event("In", tg, "0")
                tmpl.update({"action": act, "expected_state": "0", "masked": masked, "compare_en": cmp_en, "event_ns": ev_ns})
            elif pdir == "Out":
                tg = tmpl["group_or_channel"].split("|")[0]
                act, masked, cmp_en, ev_ns = cc.encode_pin_event("Out", tg, "X")
                tmpl.update({"action": act, "expected_state": "X", "masked": masked, "compare_en": cmp_en, "event_ns": ev_ns})
            else:
                act, masked, cmp_en, ev_ns = cc.encode_pin_event("InOut", "_bidi_", "X")
                tmpl.update({"action": act, "expected_state": "X", "masked": masked, "compare_en": cmp_en, "event_ns": ev_ns})
            tmpl["label"] = "<synthetic_idle>"
            tmpl["source_kind"] = "IDLE"
            idle_bkt[p] = tmpl
        cycles = [{p: dict(r) for p, r in idle_bkt.items()} for _ in range(prepend_idle_cycles)] + cycles

    # Run-length compress consecutive identical cycles (across all pins) to simulate converter RPT compression
    def cycle_sig(bkt: Dict[str, Dict[str, str]]) -> Tuple:
        return tuple(
            (p, bkt[p]["pin_dir"], bkt[p]["action"], bkt[p]["expected_state"], bkt[p]["masked"], bkt[p]["compare_en"], bkt[p]["event_ns"], bkt[p]["period_ns"], bkt[p]["label"])
            for p in pins
        )

    runs: List[Tuple[int, Dict[str, Dict[str, str]]]] = []
    for bkt in cycles:
        sig = cycle_sig(bkt)
        if runs and cycle_sig(runs[-1][1]) == sig:
            runs[-1] = (runs[-1][0] + 1, runs[-1][1])
        else:
            runs.append((1, bkt))

    out_rle_csv.parent.mkdir(parents=True, exist_ok=True)
    with out_rle_csv.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(cc.RLE_TARGET_FIELDS)
        line_no = 2
        for idx, (rep, bkt) in enumerate(runs):
            addr = f"SYN_V{idx:06d}"
            for p in pins:
                r = bkt[p]
                w.writerow([
                    addr,
                    rep,
                    p,
                    r["pin_dir"],
                    r["action"],
                    r["expected_state"],
                    r["masked"],
                    r["compare_en"],
                    r["event_ns"],
                    r["period_ns"],
                    r["group_or_channel"],
                    r["label"],
                    "RPT" if rep > 1 else "VEC",
                    line_no,
                ])
                line_no += 1

    meta = {
        "schema_version": cc.SCHEMA_VERSION,
        "format": "rle_target_csv",
        "data_origin": "synthetic_test_target",
        "is_synthetic": True,
        "v93000_validated": False,
        "ref_file": str(out_rle_csv),
        "ref_sha256": cc.sha256_file(out_rle_csv),
        "derived_from_source_ref_sha256": src_meta["ref_sha256"],
        "pins": pins,
        "pin_count": len(pins),
        "compressed_vectors": len(runs),
        "expanded_cycles": len(cycles),
    }
    out_meta.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return meta


def main() -> int:
    ap = argparse.ArgumentParser(description="DFT-005 synthetic interface regression suite")
    ap.add_argument("--pkg-root", type=Path, default=Path(__file__).resolve().parents[3])
    ap.add_argument("--out-dir", type=Path, required=True)
    args = ap.parse_args()

    B = args.pkg_root.resolve()
    out_dir = args.out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    tool = Path(__file__).resolve().parent / "cycle_compare.py"
    stil_3 = B / "xiazai/dft_examples_pr/DFT工程/DFT-002/croc_chip_stuck.stil"
    stil_64 = B / "xiazai/dft_examples_pr/DFT工程/证据/regression_2018/dft93k_02/run/5.generate_atpg_patterns/patterns/croc_chip_stuck.stil"

    summary: Dict = {
        "tool": str(tool),
        "tool_sha256": cc.sha256_file(tool),
        "provenance_notice": "ALL target tables in DFT-005 regression are SYNTHETIC (data_origin=synthetic_test_target); NOT V93000/SmarTest 8 validated.",
        "v93000_validated": False,
        "source_exports": {},
        "positive_synthetic_cases": [],
        "negative_synthetic_cases": [],
    }

    # 1. Export canonical locked sources across progressive scopes:
    #    stuck_3: single (unused4_o), all_po (12 pins), po_gpio_clocks (49 pins)
    #    stuck_64: single (unused4_o), all_po (12 pins)
    export_specs = [
        ("stuck_3_single", stil_3, "stuck_3", "single"),
        ("stuck_3_all_po", stil_3, "stuck_3", "all_po"),
        ("stuck_3_po_gpio_clocks", stil_3, "stuck_3", "po_gpio_clocks"),
        ("stuck_64_single", stil_64, "stuck_64", "single"),
        ("stuck_64_all_po", stil_64, "stuck_64", "all_po"),
    ]
    exported: Dict[str, Tuple[Path, Path, Dict]] = {}
    for key, stil_p, prof, scope in export_specs:
        c_csv = out_dir / f"src_{key}.csv"
        c_meta = out_dir / f"src_{key}.meta.json"
        cp = run_cmd(
            [
                sys.executable, "-B", "-X", "utf8", str(tool), "export-source",
                str(stil_p), str(c_csv), "--meta-out", str(c_meta),
                "--scope", scope, "--profile", prof, "--verify-sha256",
            ],
            B,
        )
        assert cp.returncode == 0, f"export {key} failed: {cp.stderr}"
        mdata = json.loads(c_meta.read_text(encoding="utf-8"))
        exported[key] = (c_csv, c_meta, mdata)
        summary["source_exports"][key] = {
            "rc": cp.returncode,
            "scope": scope,
            "pin_count": mdata["pin_count"],
            "total_cycles": mdata["total_cycles"],
            "total_rows": mdata["total_rows"],
            "action_counts": mdata["action_counts"],
            "csv_sha256": mdata["csv_sha256"],
            "ref_sha256": mdata["ref_sha256"],
        }

    # 2. Positive synthetic RLE target comparisons (proving RLE compression + progressive pin scopes + explicit idle map)
    with tempfile.TemporaryDirectory(dir=out_dir) as td:
        td_path = Path(td)

        for key in ("stuck_3_single", "stuck_3_all_po", "stuck_3_po_gpio_clocks", "stuck_64_single", "stuck_64_all_po"):
            src_csv, src_meta_p, src_meta = exported[key]
            tgt_csv = td_path / f"syn_rle_{key}.csv"
            tgt_meta_p = td_path / f"syn_rle_{key}.meta.json"
            tmeta = build_synthetic_rle_target(src_csv, src_meta, tgt_csv, tgt_meta_p)
            j_out = out_dir / f"cmp_pos_{key}.json"
            cp = run_cmd(
                [
                    sys.executable, "-B", "-X", "utf8", str(tool), "compare",
                    "--source-csv", str(src_csv), "--source-meta", str(src_meta_p),
                    "--target-csv", str(tgt_csv), "--target-meta", str(tgt_meta_p),
                    "--json-out", str(j_out),
                ],
                B,
            )
            assert cp.returncode == 0, f"pos {key} failed: {cp.stderr}"
            rep = json.loads(j_out.read_text(encoding="utf-8"))
            assert rep["verdict"] == "MATCH" and rep["is_synthetic_target"] is True and rep["v93000_validated"] is False
            summary["positive_synthetic_cases"].append({
                "case": f"pos_rle_{key}",
                "rc": cp.returncode,
                "verdict": rep["verdict"],
                "is_synthetic_target": rep["is_synthetic_target"],
                "pin_count": rep["summary"]["pin_count"],
                "compared_cycles": rep["summary"]["compared_cycles"],
                "compared_pin_cycles": rep["summary"]["compared_pin_cycles"],
                "compressed_target_vectors": tmeta["compressed_vectors"],
                "total_diffs": rep["summary"]["total_diffs"],
                "unresolved_count": rep["summary"]["unresolved_count"],
            })

        # Positive case with explicit documented idle-cycle map (2 header idle cycles before cycle 0)
        src_csv, src_meta_p, src_meta = exported["stuck_3_single"]
        tgt_idle_csv = td_path / "syn_rle_idle2.csv"
        tgt_idle_meta = td_path / "syn_rle_idle2.meta.json"
        tmeta_idle = build_synthetic_rle_target(src_csv, src_meta, tgt_idle_csv, tgt_idle_meta, prepend_idle_cycles=2)
        idle_map_p = td_path / "idle_map_2.json"
        idle_map_p.write_text(
            json.dumps({"insertions": [{"after_source_cycle": -1, "count": 2, "reason": "synthetic_converter_header_pad"}]}),
            encoding="utf-8",
        )
        j_idle = out_dir / "cmp_pos_stuck_3_single_explicit_idle_map.json"
        cp_idle = run_cmd(
            [
                sys.executable, "-B", "-X", "utf8", str(tool), "compare",
                "--source-csv", str(src_csv), "--source-meta", str(src_meta_p),
                "--target-csv", str(tgt_idle_csv), "--target-meta", str(tgt_idle_meta),
                "--idle-map", str(idle_map_p), "--json-out", str(j_idle),
            ],
            B,
        )
        assert cp_idle.returncode == 0, f"explicit idle map failed: {cp_idle.stderr}"
        rep_idle = json.loads(j_idle.read_text(encoding="utf-8"))
        assert rep_idle["target"]["idle_cycles_verified"] == 2
        summary["positive_synthetic_cases"].append({
            "case": "pos_rle_stuck_3_single_with_explicit_idle_map",
            "rc": cp_idle.returncode,
            "verdict": rep_idle["verdict"],
            "is_synthetic_target": rep_idle["is_synthetic_target"],
            "idle_cycles_verified": rep_idle["target"]["idle_cycles_verified"],
            "compressed_target_vectors": tmeta_idle["compressed_vectors"],
            "total_diffs": rep_idle["summary"]["total_diffs"],
        })

        # 3. Mandatory negative counterexamples (10 cases)
        def mut_flip_hl_204(cyc: int, bkt: Dict[str, Dict[str, str]]):
            if cyc == 204:
                bkt["unused4_o"]["expected_state"] = "H"
                bkt["unused4_o"]["event_ns"] = "10ns:H"
            return bkt

        def mut_x_miscompare_100(cyc: int, bkt: Dict[str, Dict[str, str]]):
            if cyc == 100:
                bkt["unused4_o"].update({"action": "compare", "expected_state": "H", "masked": "0", "compare_en": "1", "event_ns": "10ns:H"})
            return bkt

        def mut_timing_edge_204(cyc: int, bkt: Dict[str, Dict[str, str]]):
            if cyc == 204:
                bkt["unused4_o"]["event_ns"] = "15ns:L"
            return bkt

        def mut_gpio0_dir_4116(cyc: int, bkt: Dict[str, Dict[str, str]]):
            if cyc == 4116:
                bkt["gpio0_io"].update({"action": "compare", "expected_state": "L", "masked": "0", "compare_en": "1", "event_ns": "0ns:Z;10ns:L"})
            return bkt

        def mut_clk_pulse_100(cyc: int, bkt: Dict[str, Dict[str, str]]):
            if cyc == 100:
                bkt["unused2_i"].update({"action": "drive", "expected_state": "0", "event_ns": "0ns:D;20ns:D;30ns:D"})
            return bkt

        def mut_unresolved_t_100(cyc: int, bkt: Dict[str, Dict[str, str]]):
            if cyc == 100:
                bkt["unused4_o"].update({"action": "unresolved", "expected_state": "T", "masked": "0", "compare_en": "0", "event_ns": "10ns:T"})
            return bkt

        def mut_64_flip_last_cmp(cyc: int, bkt: Dict[str, Dict[str, str]]):
            if cyc == 10756:
                bkt["unused4_o"]["expected_state"] = "H"
                bkt["unused4_o"]["event_ns"] = "10ns:H"
            return bkt

        neg_specs = [
            # (name, src_key, mut_fn, prepend_idle, drop_last, exp_rc, exp_verdict, exp_cat)
            ("syn_neg_flip_hl_cycle204", "stuck_3_single", mut_flip_hl_204, 0, 0, 2, "MISMATCH", "hl_flip"),
            ("syn_neg_x_miscompare_cycle100", "stuck_3_single", mut_x_miscompare_100, 0, 0, 2, "MISMATCH", "x_miscompare"),
            ("syn_neg_shift_one_cycle_no_idle_map", "stuck_3_single", None, 1, 0, 2, "MISMATCH", "compare_masked_out"),
            ("syn_neg_drop_final_unload_102cycles", "stuck_3_single", None, 0, 102, 2, "MISMATCH", "length_or_truncation"),
            ("syn_neg_timing_edge_15ns_cycle204", "stuck_3_single", mut_timing_edge_204, 0, 0, 2, "MISMATCH", "timing_edge_mismatch"),
            ("syn_neg_gpio0_direction_cycle4116", "stuck_3_po_gpio_clocks", mut_gpio0_dir_4116, 0, 0, 2, "MISMATCH", "direction_or_action_mismatch"),
            ("syn_neg_test_clock_pulse_missing_cycle100", "stuck_3_po_gpio_clocks", mut_clk_pulse_100, 0, 0, 2, "MISMATCH", "direction_or_action_mismatch"),
            ("syn_neg_unresolved_T_cycle100", "stuck_3_single", mut_unresolved_t_100, 0, 0, 3, "UNRESOLVED", None),
            ("syn_neg_64pat_flip_final_unload_cycle10756", "stuck_64_single", mut_64_flip_last_cmp, 0, 0, 2, "MISMATCH", "hl_flip"),
        ]

        for name, src_key, mut_fn, prep, drop, exp_rc, exp_verdict, exp_cat in neg_specs:
            src_csv, src_meta_p, src_meta = exported[src_key]
            tgt_csv = td_path / f"{name}.csv"
            tgt_meta_p = td_path / f"{name}.meta.json"
            build_synthetic_rle_target(
                src_csv, src_meta, tgt_csv, tgt_meta_p,
                mutate_cycle=mut_fn, prepend_idle_cycles=prep, drop_last_cycles=drop,
            )
            j_out = out_dir / f"cmp_{name}.json"
            cp = run_cmd(
                [
                    sys.executable, "-B", "-X", "utf8", str(tool), "compare",
                    "--source-csv", str(src_csv), "--source-meta", str(src_meta_p),
                    "--target-csv", str(tgt_csv), "--target-meta", str(tgt_meta_p),
                    "--json-out", str(j_out),
                ],
                B,
            )
            assert cp.returncode == exp_rc, f"{name}: expected rc={exp_rc}, got {cp.returncode}\n{cp.stderr}\n{cp.stdout}"
            rep = json.loads(j_out.read_text(encoding="utf-8"))
            assert rep["verdict"] == exp_verdict and rep["is_synthetic_target"] is True and rep["v93000_validated"] is False
            if exp_cat is not None:
                assert rep["first_diff"] is not None and rep["first_diff"]["category"] == exp_cat, (
                    f"{name}: expected category {exp_cat}, got {rep['first_diff']}"
                )
            summary["negative_synthetic_cases"].append({
                "case": name,
                "rc": cp.returncode,
                "verdict": rep["verdict"],
                "total_diffs": rep["summary"]["total_diffs"],
                "unresolved_count": rep["summary"]["unresolved_count"],
                "first_diff": rep["first_diff"],
                "first_unresolved": rep["first_unresolved"],
            })

        # 10th negative case: refuse self-comparison of the exact same source file
        src_csv, src_meta_p, _ = exported["stuck_3_single"]
        cp_self = run_cmd(
            [
                sys.executable, "-B", "-X", "utf8", str(tool), "compare",
                "--source-csv", str(src_csv), "--source-meta", str(src_meta_p),
                "--target-csv", str(src_csv), "--target-meta", str(src_meta_p),
            ],
            B,
        )
        assert cp_self.returncode == 1, f"expected self-compare rc=1, got {cp_self.returncode}"
        summary["negative_synthetic_cases"].append({
            "case": "neg_refuse_self_comparison",
            "rc": cp_self.returncode,
            "verdict": "INPUT_ERROR",
            "message": cp_self.stderr.strip(),
        })

    sum_p = out_dir / "dft005_regression_summary.json"
    sum_p.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        f"DFT-005 ALL PASSED (SYNTHETIC TARGET INTERFACE ONLY, NOT 93K VALIDATED): "
        f"exports={len(summary['source_exports'])}, pos={len(summary['positive_synthetic_cases'])}, neg={len(summary['negative_synthetic_cases'])}"
    )
    print(f"Summary JSON: {sum_p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
