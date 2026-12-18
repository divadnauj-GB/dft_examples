#!/usr/bin/env python3
"""DFT-004 regression harness and independent second-method verifier for stil_pin_trace.py.

Runs:
1. work/DFT-004/reproduce.py against both legacy pin_trace.py (bug reproduces) and new stil_pin_trace.py (bug rejected).
2. Positive regression on 3-pattern, 64-pattern, and full stuck-at STIL files (plus multi-pin checks).
3. Independent line-oriented second-method spot-check across 5 landmark classes
   (start, first compare, cross-pattern boundaries, last compare, final unload end) on 3-pat and 64-pat.
4. Full 24-case negative/combined counterexample suite verifying 3-way classification:
   syntax_error (rc=1), reference_mismatch (rc=2), unresolved (rc=3), plus Z_highz handling.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple


CH1_OUT = "_edt_croc_chip_rtl2_tessent_edt_c1_inst__edt_block_channel1_unused4_o_"
CH2_OUT = "_edt_croc_chip_rtl2_tessent_edt_c1_inst__edt_block_channel2_unused5_o_"


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_cmd(cmd: List[str], cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")


# ---------------------------------------------------------------------------
# Independent second-method spot-checker (line-oriented, NO shared code with stil_pin_trace.py)
# ---------------------------------------------------------------------------
def _indep_expand(expr: str) -> str:
    tokens = expr.strip().split()
    out: List[str] = []
    i = 0
    while i < len(tokens):
        t = tokens[i]
        if t.startswith("\\r"):
            cnt = int(t[2:])
            ch = tokens[i + 1]
            assert len(ch) == 1
            out.append(ch * cnt)
            i += 2
        else:
            out.append(t)
            i += 1
    return "".join(out)


def independent_spotcheck(stil_path: Path, csv_path: Path, expected_total_cycles: int, last_data_idx: int) -> Dict:
    """Independently inspects raw STIL lines across 5 landmark classes and compares against csv_path."""
    lines = stil_path.read_text(encoding="utf-8").splitlines()
    with csv_path.open("r", newline="", encoding="utf-8") as f:
        csv_rows = list(csv.DictReader(f))

    # Locate _po_ index of unused4_o directly from SignalGroups line
    po_line = next(ln for ln in lines if ln.strip().startswith("_po_ ="))
    po_members = re.findall(r'"([^"]+)"', po_line)
    u4_idx = po_members.index("unused4_o")

    # Locate output_time_gen_0 waveform strobe directly
    wf_line = next(ln for ln in lines if "output_time_gen_0 {" in ln)
    rel_ns = re.search(r"'(\d+)ns'", wf_line).group(1)

    # Build marker table directly from raw '//Chain Pattern:' and '//Pattern:' comments
    anchor_lines: Dict[str, Tuple[int, int]] = {}  # label -> (0-based line_idx, cycle0)
    for idx, ln in enumerate(lines):
        m = re.match(r"\s*//(Chain Pattern|Pattern):(\d+)\s+Vector:(\d+)\s+TesterCycle:(\d+)", ln)
        if m:
            key = ("chain_pattern " if m.group(1) == "Chain Pattern" else "pattern ") + m.group(2)
            anchor_lines[key] = (idx, int(m.group(4)))

    def read_next_ch1_bits(start_line_idx: int) -> Tuple[str, int]:
        for k in range(start_line_idx, len(lines)):
            if f'"{CH1_OUT}"' in lines[k]:
                rhs = lines[k].split("=", 1)[1].split(";", 1)[0]
                return _indep_expand(rhs), k + 1  # 1-based line
        raise RuntimeError(f"channel1 not found after line {start_line_idx}")

    def read_next_v_po_sym(start_line_idx: int) -> Tuple[str, int]:
        for k in range(start_line_idx, len(lines)):
            if "_po_=" in lines[k]:
                rhs = lines[k].split("_po_=", 1)[1].split(";", 1)[0]
                return _indep_expand(rhs)[u4_idx], k + 1
        raise RuntimeError(f"_po_ not found after line {start_line_idx}")

    def expect_row(cyc: int, source: str, sym: str) -> Dict[str, str]:
        if sym in ("H", "L"):
            return {"cycle0": str(cyc), "source": source, "symbol": sym, "compared": "yes", "rel_compare_ns": rel_ns}
        if sym == "X":
            return {"cycle0": str(cyc), "source": source, "symbol": sym, "compared": "no_mask", "rel_compare_ns": ""}
        if sym == "T":
            return {"cycle0": str(cyc), "source": source, "symbol": sym, "compared": "T_unresolved", "rel_compare_ns": ""}
        return {"cycle0": str(cyc), "source": source, "symbol": sym, "compared": "Z_highz", "rel_compare_ns": ""}

    checks: List[Dict] = []

    # 1. Start landmark: cycle 0 (first V after W tset_gen_tp1;) and chain_pattern 0 V + Macro bit 0
    w_idx = next(i for i, ln in enumerate(lines) if ln.strip() == "W tset_gen_tp1;")
    sym0, ln0 = read_next_v_po_sym(w_idx)
    checks.append({"landmark": "start_cycle0", "cycle0": 0, "src_line": ln0, "expected": expect_row(0, "V", sym0)})

    cp0_idx, cp0_cyc = anchor_lines["chain_pattern 0"]
    cp0_vsym, cp0_vln = read_next_v_po_sym(cp0_idx)
    cp0_bits, cp0_mln = read_next_ch1_bits(cp0_idx)
    checks.append({"landmark": "start_chain0_V", "cycle0": cp0_cyc, "src_line": cp0_vln, "expected": expect_row(cp0_cyc, "V", cp0_vsym)})
    checks.append({"landmark": "start_chain0_Macro_bit0", "cycle0": cp0_cyc + 1, "src_line": cp0_mln, "expected": expect_row(cp0_cyc + 1, "Macro", cp0_bits[0])})

    # 2. First deterministic compare landmark: scan raw lines forward from chain_pattern 0 for first H/L in CH1_OUT
    first_cmp_found = None
    for k in range(cp0_idx, len(lines)):
        if f'"{CH1_OUT}"' in lines[k]:
            bits = _indep_expand(lines[k].split("=", 1)[1].split(";", 1)[0])
            for b_idx, ch in enumerate(bits):
                if ch in ("H", "L"):
                    # Find nearest preceding anchor comment
                    prev_lbl, (prev_li, prev_cyc) = max(
                        ((lbl, val) for lbl, val in anchor_lines.items() if val[0] < k),
                        key=lambda kv: kv[1][0],
                    )
                    # Count V blocks between prev_li and k (in chain_pattern 0..35, 1 V before Macro)
                    v_between = sum(1 for j in range(prev_li, k) if lines[j].lstrip().startswith("V {"))
                    m_between = sum(1 for j in range(prev_li, k) if lines[j].lstrip().startswith('Macro "scan_edt_grp1"')) - 1
                    cyc = prev_cyc + v_between + 102 * m_between + b_idx
                    first_cmp_found = (cyc, ch, k + 1, prev_lbl, b_idx)
                    break
            if first_cmp_found:
                break
    assert first_cmp_found is not None
    fc_cyc, fc_sym, fc_ln, fc_lbl, fc_bit = first_cmp_found
    checks.append({
        "landmark": f"first_compare ({fc_lbl} bit {fc_bit})",
        "cycle0": fc_cyc,
        "src_line": fc_ln,
        "expected": expect_row(fc_cyc, "Macro", fc_sym),
    })

    # 3. Cross-pattern boundary landmarks: chain_pattern 36 (incl. chain final unload), pattern 0, pattern 1, last-1, last
    boundary_labels = ["chain_pattern 36", "pattern 0", "pattern 1", f"pattern {last_data_idx - 1}", f"pattern {last_data_idx}"]
    seen_lbls = set()
    for lbl in boundary_labels:
        if lbl in seen_lbls or lbl not in anchor_lines:
            continue
        seen_lbls.add(lbl)
        li, cyc = anchor_lines[lbl]
        vsym, vln = read_next_v_po_sym(li)
        bits, mln = read_next_ch1_bits(li)
        checks.append({"landmark": f"boundary_{lbl}_V", "cycle0": cyc, "src_line": vln, "expected": expect_row(cyc, "V", vsym)})
        checks.append({"landmark": f"boundary_{lbl}_Macro_bit0", "cycle0": cyc + 1, "src_line": mln, "expected": expect_row(cyc + 1, "Macro", bits[0])})
        checks.append({"landmark": f"boundary_{lbl}_Macro_bit101", "cycle0": cyc + 102, "src_line": mln, "expected": expect_row(cyc + 102, "Macro", bits[101])})
        if lbl.startswith("pattern "):
            # Capture V right after load Macro at cyc + 103
            cap_sym, cap_ln = read_next_v_po_sym(mln)  # mln is 1-based, so starts after ch1 line inside Macro
            checks.append({"landmark": f"boundary_{lbl}_capture_V", "cycle0": cyc + 103, "src_line": cap_ln, "expected": expect_row(cyc + 103, "V", cap_sym)})

    # 4. Last deterministic compare landmark: backward scan from the last CH1_OUT line in the file
    last_ch1_idx = max(i for i, ln in enumerate(lines) if f'"{CH1_OUT}"' in ln)
    last_bits = _indep_expand(lines[last_ch1_idx].split("=", 1)[1].split(";", 1)[0])
    assert len(last_bits) == 102
    last_hl_bit = max(i for i, ch in enumerate(last_bits) if ch in ("H", "L"))
    final_unload_start = expected_total_cycles - 102
    lc_cyc = final_unload_start + last_hl_bit
    checks.append({
        "landmark": f"last_compare (final_unload bit {last_hl_bit})",
        "cycle0": lc_cyc,
        "src_line": last_ch1_idx + 1,
        "expected": expect_row(lc_cyc, "Macro", last_bits[last_hl_bit]),
    })

    # 5. Final unload end landmark: final Macro bit 0, bit 101 (cycle total-1), plus preceding pre-unload V
    pre_v_idx = max(i for i in range(last_ch1_idx) if lines[i].lstrip().startswith("V {"))
    pre_vsym, pre_vln = read_next_v_po_sym(pre_v_idx)
    checks.append({"landmark": "final_pre_unload_V", "cycle0": final_unload_start - 1, "src_line": pre_vln, "expected": expect_row(final_unload_start - 1, "V", pre_vsym)})
    checks.append({"landmark": "final_unload_bit0", "cycle0": final_unload_start, "src_line": last_ch1_idx + 1, "expected": expect_row(final_unload_start, "Macro", last_bits[0])})
    checks.append({"landmark": "final_unload_end_bit101", "cycle0": expected_total_cycles - 1, "src_line": last_ch1_idx + 1, "expected": expect_row(expected_total_cycles - 1, "Macro", last_bits[101])})

    # Compare every spot-checked point against CSV
    first_diff = None
    matched = 0
    for chk in checks:
        c = chk["cycle0"]
        obs = csv_rows[c] if 0 <= c < len(csv_rows) else None
        if obs != chk["expected"]:
            if first_diff is None:
                first_diff = {
                    "landmark": chk["landmark"],
                    "cycle0": c,
                    "src_line": chk["src_line"],
                    "expected_indep": chk["expected"],
                    "observed_csv": obs,
                }
        else:
            matched += 1

    return {
        "method": "independent_line_anchor_spotcheck",
        "total_csv_rows": len(csv_rows),
        "expected_total_cycles": expected_total_cycles,
        "length_ok": len(csv_rows) == expected_total_cycles,
        "checked_points": len(checks),
        "matched_points": matched,
        "first_diff": first_diff,
        "landmarks": [
            {"landmark": chk["landmark"], "cycle0": chk["cycle0"], "src_line": chk["src_line"], "symbol": chk["expected"]["symbol"], "source": chk["expected"]["source"]}
            for chk in checks
        ],
    }


def bump_all_markers_and_footer(text: str, d_vec: int, d_cyc: int, after_pos: int = 0) -> str:
    prefix, suffix = text[:after_pos], text[after_pos:]

    def bump_marker(m: re.Match) -> str:
        return f"{m.group(1)}{int(m.group(2))+d_vec}  TesterCycle:{int(m.group(3))+d_cyc}"

    suffix = re.sub(r"(//(?:Chain Pattern|Pattern):\d+\s+Vector:)(\d+)\s+TesterCycle:(\d+)", bump_marker, suffix)
    suffix = re.sub(r"(Ann \{\*\s*(?:Chain Pattern|Pattern):\d+\s+Vector:)(\d+)\s+TesterCycle:(\d+)", bump_marker, suffix)

    def bump_tc(m: re.Match) -> str:
        return f"{m.group(1)}{int(m.group(2))+d_vec}  TesterCycles:{int(m.group(3))+d_cyc}"

    suffix = re.sub(r"(Total count\s+Patterns:\d+\s+Vectors:)(\d+)\s+TesterCycles:(\d+)", bump_tc, suffix)
    return prefix + suffix


def make_truncated_recounted(text: str) -> str:
    macros = list(re.finditer(r'Macro "scan_edt_grp1"\s*\{[^}]+\}', text))
    tail = text[text.rindex("Ann {* Total count Patterns:"):]
    cut = text[:macros[-2].end()] + "\n  " + tail
    m = re.search(r"Vectors:(\d+)\s+TesterCycles:(\d+)", cut)
    assert m
    nv, nc = int(m.group(1)), int(m.group(2))
    return cut.replace(f"Vectors:{nv}", f"Vectors:{nv-3}").replace(f"TesterCycles:{nc}", f"TesterCycles:{nc-104}")


def make_drop_full_last_pattern_valid(text: str) -> str:
    """Produces a syntactically valid 2-pattern STIL by cleanly dropping pattern 2 and keeping pattern 1's capture + final unload."""
    p2_marker = text.index("  //Pattern:2")
    p2_cap_end = text.index("  V {  _bidi_=\\r32 X;\n       _pi_=0101110101111010100;")
    # Keep everything up to pattern 2 marker (which ends right after pattern 1's capture V),
    # then append the pre-unload V + final unload Macro + footer, and adjust Header pattern_end & footer counts.
    rebuilt = text[:p2_marker] + text[p2_cap_end:]
    rebuilt = rebuilt.replace("pattern_end       = 2", "pattern_end       = 1")
    rebuilt = rebuilt.replace("Patterns:3  Vectors:186  TesterCycles:4428", "Patterns:2  Vectors:183  TesterCycles:4324")
    return rebuilt


def swap_ch1_ch2_outputs(text: str) -> str:
    def repl_macro(m: re.Match) -> str:
        blk = m.group(0)
        m1 = re.search(rf'("{re.escape(CH1_OUT)}"\s*=\s*)([^;]+)(;)', blk)
        m2 = re.search(rf'("{re.escape(CH2_OUT)}"\s*=\s*)([^;]+)(;)', blk)
        assert m1 and m2
        v1, v2 = m1.group(2), m2.group(2)
        blk = blk[:m1.start(2)] + "__TMP_V2__" + blk[m1.end(2):]
        m2b = re.search(rf'("{re.escape(CH2_OUT)}"\s*=\s*)([^;]+)(;)', blk)
        blk = blk[:m2b.start(2)] + v1 + blk[m2b.end(2):]
        return blk.replace("__TMP_V2__", v2, 1)

    return re.sub(r'Macro "scan_edt_grp1"\s*\{[^}]+\}', repl_macro, text, count=2)


def reverse_ch1_in_macro(text: str, which_macro_idx: int) -> str:
    macros = list(re.finditer(r'Macro "scan_edt_grp1"\s*\{[^}]+\}', text))
    m = macros[which_macro_idx]
    blk = m.group(0)
    m1 = re.search(rf'("{re.escape(CH1_OUT)}"\s*=\s*)([^;]+)(;)', blk)
    assert m1
    bits = _indep_expand(m1.group(2))
    assert len(bits) == 102
    rev = bits[::-1]
    assert rev != bits, "selected macro channel1 is palindromic"
    new_blk = blk[:m1.start(2)] + rev + blk[m1.end(2):]
    return text[:m.start()] + new_blk + text[m.end():]


def main() -> int:
    ap = argparse.ArgumentParser(description="DFT-004 full regression suite")
    ap.add_argument("--pkg-root", type=Path, default=Path(__file__).resolve().parents[3], help="Croc_DFT package root")
    ap.add_argument("--out-dir", type=Path, required=True, help="Output directory for DFT-004 regression artifacts")
    args = ap.parse_args()

    B = args.pkg_root.resolve()
    out_dir = args.out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    checker = Path(__file__).resolve().parent / "stil_pin_trace.py"
    reproduce = B / "work/DFT-004/reproduce.py"
    stil_3 = B / "xiazai/dft_examples_pr/DFT工程/DFT-002/croc_chip_stuck.stil"
    ref_csv_3 = B / "xiazai/dft_examples_pr/DFT工程/DFT-002/trace.csv"
    stil_64 = B / "xiazai/dft_examples_pr/DFT工程/证据/regression_2018/dft93k_02/run/5.generate_atpg_patterns/patterns/croc_chip_stuck.stil"
    stil_full = B / "xiazai/dft_examples_pr/Croc_第二轮_20261217/regression_2018/1.croc_soc_mbist_edt_flat/5.generate_atpg_patterns/patterns/croc_chip_stuck.stil"

    summary: Dict = {
        "checker": str(checker),
        "checker_sha256": sha256_file(checker),
        "inputs": {
            "stil_3": {"path": str(stil_3), "sha256": sha256_file(stil_3)},
            "ref_csv_3": {"path": str(ref_csv_3), "sha256": sha256_file(ref_csv_3)},
            "stil_64": {"path": str(stil_64), "sha256": sha256_file(stil_64)},
            "stil_full": {"path": str(stil_full), "sha256": sha256_file(stil_full)},
        },
        "reproduce": {},
        "positive": {},
        "independent_spotcheck": {},
        "cross_3_vs_64": {},
        "negative_cases": [],
    }

    # 1. Run reproduce.py against legacy pin_trace.py AND new stil_pin_trace.py
    cp_old = run_cmd([sys.executable, "-B", "-X", "utf8", str(reproduce)], B)
    cp_new = run_cmd([sys.executable, "-B", "-X", "utf8", str(reproduce), str(checker)], B)
    summary["reproduce"]["legacy_pin_trace"] = {"rc": cp_old.returncode, "output": (cp_old.stdout + cp_old.stderr).strip()}
    summary["reproduce"]["new_stil_pin_trace"] = {"rc": cp_new.returncode, "output": (cp_new.stdout + cp_new.stderr).strip()}
    assert cp_old.returncode == 1, f"expected legacy reproduce rc=1, got {cp_old.returncode}"
    assert cp_new.returncode == 0, f"expected new reproduce rc=0, got {cp_new.returncode}\n{cp_new.stdout}\n{cp_new.stderr}"

    # 2. Positive regression: 3-pattern, 64-pattern, full stuck-at + multi-pin checks
    csv_3 = out_dir / "trace_3pat_unused4_o.csv"
    det_3 = out_dir / "trace_3pat_unused4_o_detailed.csv"
    rep_3 = out_dir / "report_3pat_unused4_o.json"
    cp = run_cmd(
        [
            sys.executable, "-B", "-X", "utf8", str(checker),
            str(stil_3), str(csv_3),
            "--pin", "unused4_o", "--profile", "stuck_3", "--verify-sha256",
            "--ref-csv", str(ref_csv_3),
            "--detailed-csv", str(det_3), "--json-out", str(rep_3),
        ],
        B,
    )
    assert cp.returncode == 0, f"3-pat failed: {cp.stdout}\n{cp.stderr}"
    # Verify exact row-by-row / byte equality with historical DFT-002/trace.csv
    byte_eq_3 = csv_3.read_bytes() == ref_csv_3.read_bytes()
    assert byte_eq_3, "3-pat compat CSV does not match DFT-002/trace.csv byte-for-byte!"
    summary["positive"]["stuck_3_unused4_o"] = {
        "rc": cp.returncode,
        "stdout": cp.stdout.strip(),
        "csv_sha256": sha256_file(csv_3),
        "byte_equal_to_dft002_trace_csv": byte_eq_3,
        "report": json.loads(rep_3.read_text(encoding="utf-8")),
    }

    # Multi-pin positive checks on 3-pattern: unused5_o, unused6_o, tdo_p
    for extra_pin in ("unused5_o", "unused6_o", "tdo_p"):
        ecsv = out_dir / f"trace_3pat_{extra_pin}.csv"
        erep = out_dir / f"report_3pat_{extra_pin}.json"
        ecp = run_cmd(
            [
                sys.executable, "-B", "-X", "utf8", str(checker),
                str(stil_3), str(ecsv),
                "--pin", extra_pin, "--profile", "stuck_3", "--verify-sha256",
                "--json-out", str(erep),
            ],
            B,
        )
        assert ecp.returncode == 0, f"3-pat {extra_pin} failed: {ecp.stderr}"
        summary["positive"][f"stuck_3_{extra_pin}"] = {
            "rc": ecp.returncode,
            "stdout": ecp.stdout.strip(),
            "time_group": json.loads(erep.read_text(encoding="utf-8"))["time_group"],
            "rel_compare_ns": json.loads(erep.read_text(encoding="utf-8"))["rel_compare_ns"],
        }

    # 64-pattern positive regression
    csv_64 = out_dir / "trace_64pat_unused4_o.csv"
    det_64 = out_dir / "trace_64pat_unused4_o_detailed.csv"
    rep_64 = out_dir / "report_64pat_unused4_o.json"
    cp64 = run_cmd(
        [
            sys.executable, "-B", "-X", "utf8", str(checker),
            str(stil_64), str(csv_64),
            "--pin", "unused4_o", "--profile", "stuck_64", "--verify-sha256",
            "--detailed-csv", str(det_64), "--json-out", str(rep_64),
        ],
        B,
    )
    assert cp64.returncode == 0, f"64-pat failed: {cp64.stdout}\n{cp64.stderr}"
    summary["positive"]["stuck_64_unused4_o"] = {
        "rc": cp64.returncode,
        "stdout": cp64.stdout.strip(),
        "csv_sha256": sha256_file(csv_64),
        "report": json.loads(rep_64.read_text(encoding="utf-8")),
    }

    # Full 1289-pattern positive regression (into scratch inside out_dir)
    csv_full = out_dir / "trace_full_unused4_o.csv"
    rep_full = out_dir / "report_full_unused4_o.json"
    cp_full = run_cmd(
        [
            sys.executable, "-B", "-X", "utf8", str(checker),
            str(stil_full), str(csv_full),
            "--pin", "unused4_o", "--profile", "stuck_full", "--verify-sha256",
            "--json-out", str(rep_full),
        ],
        B,
    )
    assert cp_full.returncode == 0, f"full failed: {cp_full.stdout}\n{cp_full.stderr}"
    summary["positive"]["stuck_full_unused4_o"] = {
        "rc": cp_full.returncode,
        "stdout": cp_full.stdout.strip(),
        "csv_sha256": sha256_file(csv_full),
        "counts": json.loads(rep_full.read_text(encoding="utf-8"))["counts"],
        "anchors": json.loads(rep_full.read_text(encoding="utf-8"))["anchors"],
    }

    # Cross-check 3-pat vs 64-pat prefix & exact first divergence
    rows3 = list(csv.DictReader(csv_3.open(encoding="utf-8")))
    rows64 = list(csv.DictReader(csv_64.open(encoding="utf-8")))
    first_div = next((i for i in range(len(rows3)) if rows3[i] != rows64[i]), None)
    assert first_div is not None and first_div >= 4326, f"unexpected early divergence between 3-pat and 64-pat at {first_div}"
    summary["cross_3_vs_64"] = {
        "prefix_identical_cycles": f"0..{first_div - 1}",
        "first_divergence_cycle0": first_div,
        "in_final_unload_of_3pat": first_div >= 4326,
        "row_3pat": rows3[first_div],
        "row_64pat": rows64[first_div],
        "explanation": "Cycles 0..4325 match identically; divergence begins inside block 185 (final unload of 3-pat vs load of pattern 3 in 64-pat), proving native export cannot be replaced by truncating.",
    }

    # 3. Independent 2nd-method spot-check on 3-pat and 64-pat
    sc3 = independent_spotcheck(stil_3, csv_3, 4428, 2)
    sc64 = independent_spotcheck(stil_64, csv_64, 10772, 63)
    assert sc3["length_ok"] and sc3["first_diff"] is None, f"3-pat independent spotcheck failed: {sc3['first_diff']}"
    assert sc64["length_ok"] and sc64["first_diff"] is None, f"64-pat independent spotcheck failed: {sc64['first_diff']}"
    summary["independent_spotcheck"]["stuck_3"] = sc3
    summary["independent_spotcheck"]["stuck_64"] = sc64

    # 4. Negative & combined counterexample suite (24 cases covering all 3 error classes + Z_highz)
    s3 = stil_3.read_text(encoding="utf-8")
    s64 = stil_64.read_text(encoding="utf-8")

    # Helper mutations
    # X -> H in pattern 0 Macro of 3-pat (cycle 4014 is bit 0 of pattern 0 Macro, which is \r102 X)
    p0_macro_3 = s3.replace(f'"{CH1_OUT}" = \\r102 X;', f'"{CH1_OUT}" = H \\r101 X;', 1)
    p0_macro_64 = s64.replace(f'"{CH1_OUT}" = \\r102 X;', f'"{CH1_OUT}" = H \\r101 X;', 1)
    # Drop 1 shift cycle + recount footer
    drop_1_shift = s3.replace("\\r15 X;", "\\r14 X;", 1).replace("TesterCycles:4428", "TesterCycles:4427")
    # Insert idle V inside chain_pattern 0 + recount markers/footer
    cp0_pos = s3.index('"chain_pattern 0":')
    idle_v_stmt = "\n  V {  _bidi_=\\r32 X;\n       _pi_=0100100001110000100;\n       _po_=\\r12 X;\n  }"
    ins_pos_in_cp0 = s3.index('  Macro "scan_edt_grp1"', cp0_pos)
    idle_in_pattern = bump_all_markers_and_footer(s3[:ins_pos_in_cp0] + idle_v_stmt + "\n" + s3[ins_pos_in_cp0:], 1, 1, ins_pos_in_cp0)
    # Insert idle V in preamble (inside Pattern scan_test) + recount all markers/footer (syntactically valid, caught by profile/ref)
    ps_pos = s3.index("Pattern scan_test")
    w_end = s3.index("W tset_gen_tp1;", ps_pos) + len("W tset_gen_tp1;")
    idle_in_preamble = bump_all_markers_and_footer(
        s3[:w_end] + "\n  V {  _bidi_=\\r32 X;\n       _pi_=\\r18 0 1;\n       _po_=\\r12 X;\n  }" + s3[w_end:],
        1, 1, w_end,
    )
    # Move unused4_o from output_time_gen_0 to output_time_gen_1 (leave _po_ intact!)
    moved_time_grp = s3.replace(
        'output_time_gen_0 = \'"jtag_tdo_o" + "uart_tx_o" + "status_o" + "unused0_o" + "unused1_o" + "unused2_o" + "unused3_o" + "unused4_o" + "unused5_o" + "unused6_o" + "unused7_o"\';',
        'output_time_gen_0 = \'"jtag_tdo_o" + "uart_tx_o" + "status_o" + "unused0_o" + "unused1_o" + "unused2_o" + "unused3_o" + "unused5_o" + "unused6_o" + "unused7_o"\';',
    ).replace(
        'output_time_gen_1 = \'"tdo_p"\';',
        'output_time_gen_1 = \'"tdo_p" + "unused4_o"\';',
    )
    # Duplicate label
    dup_label = s3.replace('"pattern 2":', '"pattern 1":', 1)
    # Skip label
    skip_label = s3.replace('"chain_pattern 5":', '"chain_pattern 6":', 1)
    # Duplicate channel inside Macro
    dup_ch = s3.replace(
        f'"{CH1_OUT}" = \\r102 X;',
        f'"{CH1_OUT}" = \\r102 X;\n    "{CH1_OUT}" = \\r102 X;',
        1,
    )
    # Unknown control flow (Loop)
    unknown_cf = s3.replace('"pattern 0":', '"pattern 0":\n  Loop 2 { V { _po_=\\r12 X; } }', 1)
    # Unresolved T symbol in unused4_o
    t_sym = s3.replace(f'"{CH1_OUT}" = \\r102 X;', f'"{CH1_OUT}" = T \\r101 X;', 1)
    # High-Z Z symbol in unused4_o
    z_sym = s3.replace(f'"{CH1_OUT}" = \\r102 X;', f'"{CH1_OUT}" = Z \\r101 X;', 1)

    neg_specs = [
        # (name, text, extra_args, expected_rc, expected_verdict)
        ("legacy_label", s3.replace('"pattern 2":', '"pattern 3":'), [], 1, "syntax_error"),
        ("legacy_wave", s3.replace("LHXT { '10ns' L/H/X/T;", "LHXT { '11ns' L/H/X/T;"), [], 1, "syntax_error"),
        ("legacy_tail", s3[:s3.rindex('  Macro "scan_edt_grp1"')] + s3[s3.rindex("  Ann {* Total count"):], [], 1, "syntax_error"),
        ("legacy_width", s3.replace("\\r102 X", "\\r101 X", 1), [], 1, "syntax_error"),
        ("legacy_group", s3.replace("W tset_gen_tp1;", "W tset_other;"), [], 1, "syntax_error"),
        ("legacy_count", s3.replace("TesterCycles:4428", "TesterCycles:4427"), [], 1, "syntax_error"),
        ("comb_truncate_recounted_3pat", make_truncated_recounted(s3), [], 1, "syntax_error"),
        ("comb_truncate_recounted_64pat", make_truncated_recounted(s64), [], 1, "syntax_error"),
        ("comb_drop_full_last_pattern_recounted_syntax_ok", make_drop_full_last_pattern_valid(s3), [], 0, "ok"),
        ("comb_drop_full_last_pattern_recounted_profile_caught", make_drop_full_last_pattern_valid(s3), ["--profile", "stuck_3"], 2, "reference_mismatch"),
        ("comb_drop_full_last_pattern_recounted_ref_caught", make_drop_full_last_pattern_valid(s3), ["--ref-csv", str(ref_csv_3)], 2, "reference_mismatch"),
        ("comb_swap_two_outputs_3pat", swap_ch1_ch2_outputs(s3), ["--ref-csv", str(ref_csv_3)], 2, "reference_mismatch"),
        ("comb_x_to_compare_3pat", p0_macro_3, ["--ref-csv", str(ref_csv_3)], 2, "reference_mismatch"),
        ("comb_x_to_compare_64pat", p0_macro_64, ["--ref-csv", str(csv_64)], 2, "reference_mismatch"),
        ("comb_reverse_channel_order_3pat", reverse_ch1_in_macro(s3, 1), ["--ref-csv", str(ref_csv_3)], 2, "reference_mismatch"),
        ("comb_reverse_channel_order_64pat", reverse_ch1_in_macro(s64, -1), ["--ref-csv", str(csv_64)], 2, "reference_mismatch"),
        ("comb_drop_one_shift_cycle_recounted", drop_1_shift, [], 1, "syntax_error"),
        ("comb_insert_idle_cycle_in_pattern_recounted", idle_in_pattern, [], 1, "syntax_error"),
        ("comb_insert_idle_cycle_in_preamble_recounted", idle_in_preamble, ["--profile", "stuck_3", "--ref-csv", str(ref_csv_3)], 2, "reference_mismatch"),
        ("comb_tamper_sample_time_group_profile", moved_time_grp, ["--profile", "stuck_3"], 2, "reference_mismatch"),
        ("comb_tamper_sample_time_group_ref", moved_time_grp, ["--ref-csv", str(ref_csv_3)], 2, "reference_mismatch"),
        ("comb_duplicate_label", dup_label, [], 1, "syntax_error"),
        ("comb_skip_label", skip_label, [], 1, "syntax_error"),
        ("comb_duplicate_channel_in_macro", dup_ch, [], 1, "syntax_error"),
        ("comb_unknown_control_flow", unknown_cf, [], 1, "syntax_error"),
        ("comb_unresolved_T_symbol", t_sym, [], 3, "unresolved"),
        ("comb_Z_highz_symbol_vs_ref", z_sym, ["--ref-csv", str(ref_csv_3)], 2, "reference_mismatch"),
    ]

    with tempfile.TemporaryDirectory(dir=out_dir) as td:
        td_path = Path(td)
        for name, mutated, extra_args, exp_rc, exp_verdict in neg_specs:
            assert mutated != s3 and mutated != s64, f"mutation {name} had no effect!"
            in_p = td_path / f"{name}.stil"
            out_p = td_path / f"{name}.csv"
            j_p = td_path / f"{name}.json"
            in_p.write_text(mutated, encoding="utf-8")
            rc_cp = run_cmd(
                [sys.executable, "-B", "-X", "utf8", str(checker), str(in_p), str(out_p), "--json-out", str(j_p)] + extra_args,
                B,
            )
            jdata = json.loads(j_p.read_text(encoding="utf-8"))
            assert rc_cp.returncode == exp_rc, f"{name}: expected rc={exp_rc}, got {rc_cp.returncode}\n{rc_cp.stderr}\n{rc_cp.stdout}"
            assert jdata["verdict_class"] == exp_verdict, f"{name}: expected verdict={exp_verdict}, got {jdata['verdict_class']}"
            entry = {
                "case": name,
                "expected_rc": exp_rc,
                "actual_rc": rc_cp.returncode,
                "verdict_class": jdata["verdict_class"],
                "error_code": jdata.get("error_code"),
                "error_line": jdata.get("error_line"),
                "first_diff": jdata.get("first_diff"),
                "unresolved_cycles": jdata.get("unresolved_cycles") if exp_verdict == "unresolved" else None,
                "message": (rc_cp.stderr or rc_cp.stdout).strip()[:220],
            }
            summary["negative_cases"].append(entry)

    # Also verify Z_highz syntax-only row encoding directly
    with tempfile.TemporaryDirectory(dir=out_dir) as td:
        td_path = Path(td)
        in_z = td_path / "z_only.stil"
        out_z = td_path / "z_only.csv"
        in_z.write_text(z_sym, encoding="utf-8")
        cp_z = run_cmd([sys.executable, "-B", "-X", "utf8", str(checker), str(in_z), str(out_z)], B)
        assert cp_z.returncode == 0
        z_rows = list(csv.DictReader(out_z.open(encoding="utf-8")))
        z_hits = [r for r in z_rows if r["symbol"] == "Z"]
        assert len(z_hits) == 1 and z_hits[0]["compared"] == "Z_highz" and z_hits[0]["rel_compare_ns"] == ""
        summary["z_highz_syntax_check"] = {"rc": cp_z.returncode, "hit": z_hits[0]}

    summary_path = out_dir / "regression_summary.json"
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        f"DFT-004 ALL PASSED: reproduce(old=1,new=0), 3-pat(4428, byte-eq=True), 64-pat(10772), full(138341), "
        f"indep_spotcheck(3pat={sc3['matched_points']}/{sc3['checked_points']}, 64pat={sc64['matched_points']}/{sc64['checked_points']}), "
        f"neg_cases={len(summary['negative_cases'])}/{len(neg_specs)}"
    )
    print(f"Summary JSON: {summary_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
