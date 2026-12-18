#!/usr/bin/env python3
"""DFT-005: Canonical pre/post-import cycle-by-cycle exporter and comparator for Croc Example 1.

Design goals:
- Exports a canonical, pin-resolved cycle table from a strictly validated Croc stuck-at STIL file
  (reusing stil_pin_trace.py structural validation; never skips capture/final-unload anchor checks).
- Supports progressive pin scopes:
    single         : unused4_o (1 EDT ScanOut compare pin)
    all_po         : all 12 _po_ outputs (incl. 3 EDT ScanOut + tdo_p + 8 functional outputs)
    po_gpio_clocks : 12 _po_ + 32 _bidi_ GPIO + 5 clocks (unused2_i, tck_p, clk_i, jtag_tck_i, ref_clk_i) = 49 pins
    all_63         : all 63 Croc stuck-at signals
- Compares a locked canonical source table against a target table (either expanded `canonical_csv`
  or run-length-compressed `rle_target_csv` with vector addresses and repeat counts).
- Supports optional explicit `--idle-map` JSON for documented converter-inserted idle cycles;
  NEVER silently shifts cycles to mask off-by-one errors.
- Enforces provenance transparency: synthetic target records are explicitly flagged with
  `is_synthetic_target=true` and `v93000_validated=false`; self-comparison of identical files is rejected.

Exit codes:
  0 = MATCH (0 diffs, 0 unresolved)
  1 = INPUT_ERROR (schema/provenance error, invalid idle map, or forbidden self-compare)
  2 = MISMATCH (>= 1 functional/timing/mask/direction/length difference; reports exact first_diff)
  3 = UNRESOLVED (0 hard mismatches, but >= 1 unresolved 'T' cycle)
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Dict, Iterable, Iterator, List, Optional, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import stil_pin_trace as spt  # noqa: E402

SCHEMA_VERSION = "croc-dft005-v1"

EXIT_MATCH = 0
EXIT_INPUT_ERROR = 1
EXIT_MISMATCH = 2
EXIT_UNRESOLVED = 3

CANONICAL_FIELDS = [
    "cycle0",
    "vec_addr",
    "repeat_pos",
    "pin",
    "pin_dir",
    "action",
    "expected_state",
    "masked",
    "compare_en",
    "event_ns",
    "period_ns",
    "group_or_channel",
    "label",
    "source_kind",
    "src_line",
]

RLE_TARGET_FIELDS = [
    "vec_addr",
    "repeat_count",
    "pin",
    "pin_dir",
    "action",
    "expected_state",
    "masked",
    "compare_en",
    "event_ns",
    "period_ns",
    "group_or_channel",
    "label",
    "source_kind",
    "src_line",
]

COMPARE_FIELDS = ("pin_dir", "action", "expected_state", "masked", "compare_en", "event_ns", "period_ns")

CLOCK_PINS = ["unused2_i", "tck_p", "clk_i", "jtag_tck_i", "ref_clk_i"]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def encode_pin_event(pin_dir: str, time_group: str, sym: str) -> Tuple[str, str, str, str]:
    """Maps (pin_dir, time_group, STIL symbol) -> (action, masked, compare_en, event_ns)."""
    if pin_dir == "In":
        if time_group == "input_time_gen_1":
            if sym == "1":
                return "drive_clock_pulse", "0", "0", "0ns:D;20ns:U;30ns:D"
            if sym == "0":
                return "drive", "0", "0", "0ns:D;20ns:D;30ns:D"
        else:  # input_time_gen_0
            if sym == "1":
                return "drive", "0", "0", "0ns:U"
            if sym == "0":
                return "drive", "0", "0", "0ns:D"
        raise ValueError(f"unsupported In symbol {sym!r} for {time_group}")

    if pin_dir == "Out":
        off = spt.OUTPUT_TIME_OFFSETS[time_group]
        if sym in ("H", "L"):
            return "compare", "0", "1", f"{off}ns:{sym}"
        if sym == "X":
            return "mask", "1", "0", f"{off}ns:X"
        if sym == "T":
            return "unresolved", "0", "0", f"{off}ns:T"
        if sym == "Z":
            return "highz", "0", "0", f"{off}ns:Z"
        raise ValueError(f"unsupported Out symbol {sym!r}")

    if pin_dir == "InOut":  # _bidi_
        if sym == "0":
            return "drive", "0", "0", "0ns:D"
        if sym == "1":
            return "drive", "0", "0", "0ns:U"
        if sym == "Z":
            return "highz", "0", "0", "0ns:Z"
        if sym in ("H", "L"):
            return "compare", "0", "1", f"0ns:Z;10ns:{sym}"
        if sym == "X":
            return "mask", "1", "0", "0ns:Z;10ns:X"
        if sym == "T":
            return "unresolved", "0", "0", "0ns:Z;10ns:T"
        raise ValueError(f"unsupported InOut symbol {sym!r}")

    raise ValueError(f"unknown direction {pin_dir!r}")


def resolve_pin_scope(scope: str, groups: Dict[str, List[str]], custom_pins: Optional[str]) -> List[str]:
    if custom_pins:
        pins = [p.strip() for p in custom_pins.split(",") if p.strip()]
        if not pins:
            raise ValueError("--pins is empty")
        return pins
    if scope == "single":
        return ["unused4_o"]
    if scope == "all_po":
        return list(groups["_po_"])
    if scope == "po_gpio_clocks":
        return list(groups["_po_"]) + list(groups["_bidi_"]) + list(CLOCK_PINS)
    if scope == "all_63":
        return list(groups["_pi_"]) + list(groups["_po_"]) + list(groups["_bidi_"])
    raise ValueError(f"unknown pin scope {scope!r}")


def export_canonical_source(
    stil_path: Path,
    out_csv: Path,
    meta_out: Path,
    scope: str,
    custom_pins: Optional[str],
    profile: Optional[str],
    verify_sha256: bool,
) -> Dict:
    # Step 1: Run full strict structural validation via stil_pin_trace.py first!
    _, base_report = spt.parse_and_expand(stil_path, "unused4_o")
    if profile:
        mismatch = spt.check_profile(base_report, profile, verify_sha256)
        if mismatch is not None:
            raise spt.StilError("PROFILE_MISMATCH", mismatch["reason"], None, EXIT_MISMATCH)

    raw_bytes = stil_path.read_bytes()
    raw = raw_bytes.decode("utf-8")
    txt = spt.strip_comments_preserve_lines(raw)
    lidx = spt.LineIndex(raw)
    signals = spt.parse_signals(txt, raw)
    groups, scan_groups = spt.parse_signal_groups(txt, raw, signals)

    target_pins = resolve_pin_scope(scope, groups, custom_pins)
    for p in target_pins:
        if p not in signals:
            raise ValueError(f"pin {p!r} not in STIL Signals")

    # Precompute pin metadata
    pin_info: Dict[str, Dict] = {}
    pin_to_scan_ch: Dict[str, Tuple[str, str]] = {}
    for ch_name, (ch_dir, ch_pin, _) in scan_groups.items():
        short_ch = re.sub(r"^_edt_croc_chip_rtl2_tessent_edt_c1_inst__edt_block_", "", ch_name).rstrip("_")
        pin_to_scan_ch[ch_pin] = (ch_name, short_ch)

    for p in target_pins:
        pdir = signals[p]
        if pdir == "In":
            tg = "input_time_gen_1" if p in groups["input_time_gen_1"] else "input_time_gen_0"
            gidx = groups["_pi_"].index(p)
        elif pdir == "Out":
            tg = "output_time_gen_1" if p in groups["output_time_gen_1"] else "output_time_gen_0"
            gidx = groups["_po_"].index(p)
        else:
            tg = "_bidi_"
            gidx = groups["_bidi_"].index(p)
        ch_entry = pin_to_scan_ch.get(p)
        pin_info[p] = {
            "dir": pdir,
            "time_group": tg,
            "group_idx": gidx,
            "scan_ch": ch_entry[0] if ch_entry else None,
            "group_or_channel": f"{tg}|{ch_entry[1]}" if ch_entry else tg,
        }

    pi_names = groups["_pi_"]
    se_idx = pi_names.index("unused0_i")
    upd_idx = pi_names.index("unused1_i")
    tclk_idx = pi_names.index("unused2_i")

    body, body_start, _ = spt.extract_block(txt, r'\bPattern\s+"?scan_test"?\s*\{', "Pattern scan_test", 0, raw)
    stmt_re = re.compile(
        r'\s*(?:W\s+(?P<w_name>\w+)\s*;|(?P<v>V)\s*\{|Macro\s+"(?P<macro_name>[^"]*)"\s*\{|"(?P<label>[^"]+)"\s*:)'
    )

    out_csv.parent.mkdir(parents=True, exist_ok=True)
    meta_out.parent.mkdir(parents=True, exist_ok=True)

    pos = spt.skip_ws(body, 0)
    body_len = len(body)
    last_pi: Optional[List[str]] = None
    last_po: Optional[List[str]] = None
    last_bidi: Optional[List[str]] = None
    cycle0 = 0
    stmt_idx = 0
    current_label = "<preamble>"
    rows_written = 0
    action_counts: Counter = Counter()

    with out_csv.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(CANONICAL_FIELDS)

        while pos < body_len:
            m = stmt_re.match(body, pos)
            assert m is not None
            tok_ws = len(m.group(0)) - len(m.group(0).lstrip())
            stmt_line = lidx.line_of(body_start + m.start() + tok_ws)
            pos = m.end()

            if m.group("w_name") is not None:
                pass
            elif m.group("label") is not None:
                current_label = m.group("label")
            else:
                close_idx = spt.match_brace(body, pos - 1)
                blk = body[pos:close_idx]
                blk_offset = body_start + pos
                pos = close_idx + 1

                if m.group("v") is not None:
                    assigns = spt.parse_v_assignments(blk, blk_offset, raw, lidx)
                    if "_pi_" in assigns:
                        last_pi = spt.expand_vector_str(assigns["_pi_"], "01", stmt_line, "V._pi_")
                    if "_po_" in assigns:
                        last_po = spt.expand_vector_str(assigns["_po_"], "HLXTZ", stmt_line, "V._po_")
                    if "_bidi_" in assigns:
                        last_bidi = spt.expand_vector_str(assigns["_bidi_"], "01HLXTZ", stmt_line, "V._bidi_")
                    assert last_pi is not None and last_po is not None and last_bidi is not None

                    for p in target_pins:
                        pi = pin_info[p]
                        if pi["dir"] == "In":
                            sym = last_pi[pi["group_idx"]]
                        elif pi["dir"] == "Out":
                            sym = last_po[pi["group_idx"]]
                        else:
                            sym = last_bidi[pi["group_idx"]]
                        act, masked, cmp_en, ev_ns = encode_pin_event(pi["dir"], pi["time_group"], sym)
                        action_counts[act] += 1
                        w.writerow([
                            cycle0, stmt_idx, 0, p, pi["dir"], act, sym, masked, cmp_en,
                            ev_ns, spt.EXPECTED_PERIOD_NS, pi["group_or_channel"], current_label, "V", stmt_line,
                        ])
                        rows_written += 1

                    cycle0 += 1
                    stmt_idx += 1
                else:
                    massigns = spt.parse_macro_assignments(blk, blk_offset, raw, lidx)
                    expanded_ch: Dict[str, Tuple[List[str], int]] = {}
                    for ch_name, (ch_dir, _, _) in spt.EXPECTED_CHANNEL_GROUPS.items():
                        raw_val, ch_line = massigns[ch_name]
                        allowed = "01" if ch_dir == "ScanIn" else "HLXTZ"
                        expanded_ch[ch_name] = (spt.expand_vector_str(raw_val, allowed, ch_line, f"Macro.{ch_name}"), ch_line)

                    assert last_pi is not None and last_po is not None and last_bidi is not None
                    macro_pi = list(last_pi)
                    macro_pi[se_idx] = "1"
                    macro_pi[upd_idx] = "0"
                    macro_pi[tclk_idx] = "1"

                    # Pre-extract per-pin 102-bit sequences for this Macro
                    per_pin_seq: List[Tuple[str, Dict, List[str], int]] = []
                    for p in target_pins:
                        pi = pin_info[p]
                        if pi["scan_ch"] is not None:
                            seq, pline = expanded_ch[pi["scan_ch"]]
                        elif pi["dir"] == "In":
                            seq, pline = [macro_pi[pi["group_idx"]]] * spt.EXPECTED_SCAN_WIDTH, stmt_line
                        elif pi["dir"] == "Out":
                            seq, pline = [last_po[pi["group_idx"]]] * spt.EXPECTED_SCAN_WIDTH, stmt_line
                        else:
                            seq, pline = [last_bidi[pi["group_idx"]]] * spt.EXPECTED_SCAN_WIDTH, stmt_line
                        per_pin_seq.append((p, pi, seq, pline))

                    for bit_i in range(spt.EXPECTED_SCAN_WIDTH):
                        c_now = cycle0 + bit_i
                        for p, pi, seq, pline in per_pin_seq:
                            sym = seq[bit_i]
                            act, masked, cmp_en, ev_ns = encode_pin_event(pi["dir"], pi["time_group"], sym)
                            action_counts[act] += 1
                            w.writerow([
                                c_now, stmt_idx, bit_i, p, pi["dir"], act, sym, masked, cmp_en,
                                ev_ns, spt.EXPECTED_PERIOD_NS, pi["group_or_channel"], current_label, "Macro", pline,
                            ])
                            rows_written += 1

                    last_pi = macro_pi
                    cycle0 += spt.EXPECTED_SCAN_WIDTH
                    stmt_idx += 1

            pos = spt.skip_ws(body, pos)

    assert cycle0 == base_report["counts"]["tester_cycles"]
    meta = {
        "schema_version": SCHEMA_VERSION,
        "format": "canonical_csv",
        "data_origin": "source_stil_locked",
        "is_synthetic": False,
        "v93000_validated": False,
        "ref_file": str(stil_path),
        "ref_sha256": base_report["input_sha256"],
        "csv_file": str(out_csv),
        "csv_sha256": sha256_file(out_csv),
        "profile": profile,
        "pin_scope": scope if not custom_pins else "custom",
        "pins": target_pins,
        "pin_count": len(target_pins),
        "total_cycles": cycle0,
        "total_rows": rows_written,
        "action_counts": dict(action_counts),
        "anchors": base_report["anchors"],
    }
    meta_out.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return meta


def iter_canonical_cycles(csv_path: Path, expected_pins: List[str]) -> Iterator[Tuple[int, Dict[str, Dict[str, str]]]]:
    """Streams canonical CSV grouped by cycle0 -> {pin: row}."""
    pin_set = set(expected_pins)
    with csv_path.open("r", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != CANONICAL_FIELDS:
            raise ValueError(f"canonical CSV header mismatch in {csv_path}: {reader.fieldnames}")
        cur_cyc: Optional[int] = None
        bucket: Dict[str, Dict[str, str]] = {}
        for row in reader:
            c = int(row["cycle0"])
            if cur_cyc is None:
                cur_cyc = c
            elif c != cur_cyc:
                yield cur_cyc, bucket
                cur_cyc = c
                bucket = {}
            p = row["pin"]
            if p in pin_set:
                if p in bucket:
                    raise ValueError(f"duplicate pin {p!r} at cycle0={c} in {csv_path}")
                bucket[p] = row
        if cur_cyc is not None:
            yield cur_cyc, bucket


def iter_rle_target_cycles(csv_path: Path, expected_pins: List[str]) -> Iterator[Tuple[int, Dict[str, Dict[str, str]]]]:
    """Streams run-length-compressed target CSV grouped by vec_addr and expands repeat_count cycles."""
    pin_set = set(expected_pins)
    with csv_path.open("r", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != RLE_TARGET_FIELDS:
            raise ValueError(f"RLE target CSV header mismatch in {csv_path}: {reader.fieldnames}")
        cur_addr: Optional[str] = None
        cur_rep: Optional[int] = None
        bucket: Dict[str, Dict[str, str]] = {}
        tgt_cyc = 0

        def flush(addr: str, rep: int, bkt: Dict[str, Dict[str, str]], start_cyc: int) -> Iterator[Tuple[int, Dict[str, Dict[str, str]]]]:
            for rpos in range(rep):
                out_bkt: Dict[str, Dict[str, str]] = {}
                for p, r in bkt.items():
                    row_copy = dict(r)
                    row_copy["cycle0"] = str(start_cyc + rpos)
                    row_copy["repeat_pos"] = str(rpos)
                    out_bkt[p] = row_copy
                yield start_cyc + rpos, out_bkt

        for row in reader:
            addr = row["vec_addr"]
            rep = int(row["repeat_count"])
            if rep <= 0:
                raise ValueError(f"invalid repeat_count={rep} at vec_addr={addr} in {csv_path}")
            if cur_addr is None:
                cur_addr, cur_rep = addr, rep
            elif addr != cur_addr:
                assert cur_rep is not None
                yield from flush(cur_addr, cur_rep, bucket, tgt_cyc)
                tgt_cyc += cur_rep
                cur_addr, cur_rep = addr, rep
                bucket = {}
            else:
                if rep != cur_rep:
                    raise ValueError(f"inconsistent repeat_count within vec_addr={addr}: {rep} != {cur_rep}")
            p = row["pin"]
            if p in pin_set:
                if p in bucket:
                    raise ValueError(f"duplicate pin {p!r} in vec_addr={addr} in {csv_path}")
                bucket[p] = row

        if cur_addr is not None and cur_rep is not None:
            yield from flush(cur_addr, cur_rep, bucket, tgt_cyc)


def classify_diff(src: Dict[str, str], tgt: Dict[str, str], diff_fields: List[str]) -> str:
    if src["masked"] == "1" and tgt["compare_en"] == "1":
        return "x_miscompare"
    if src["compare_en"] == "1" and tgt["masked"] == "1":
        return "compare_masked_out"
    if src["action"] == "compare" and tgt["action"] == "compare" and src["expected_state"] != tgt["expected_state"]:
        return "hl_flip"
    if "action" in diff_fields or "pin_dir" in diff_fields:
        return "direction_or_action_mismatch"
    if "event_ns" in diff_fields or "period_ns" in diff_fields:
        return "timing_edge_mismatch"
    return "state_mismatch"


def compare_tables(
    src_csv: Path,
    src_meta_path: Path,
    tgt_csv: Path,
    tgt_meta_path: Path,
    idle_map_path: Optional[Path],
    json_out: Optional[Path],
) -> Tuple[int, Dict]:
    # Guard: forbid comparing the exact same file against itself
    if src_csv.resolve() == tgt_csv.resolve():
        return EXIT_INPUT_ERROR, {
            "verdict": "INPUT_ERROR",
            "exit_code": EXIT_INPUT_ERROR,
            "reason": "refused self-comparison: source_csv and target_csv are the same file",
        }

    src_meta = json.loads(src_meta_path.read_text(encoding="utf-8"))
    tgt_meta = json.loads(tgt_meta_path.read_text(encoding="utf-8"))

    if src_meta.get("schema_version") != SCHEMA_VERSION or tgt_meta.get("schema_version") != SCHEMA_VERSION:
        return EXIT_INPUT_ERROR, {
            "verdict": "INPUT_ERROR",
            "exit_code": EXIT_INPUT_ERROR,
            "reason": f"schema_version must be {SCHEMA_VERSION}",
        }

    tgt_origin = tgt_meta.get("data_origin", "")
    if not tgt_origin:
        return EXIT_INPUT_ERROR, {
            "verdict": "INPUT_ERROR",
            "exit_code": EXIT_INPUT_ERROR,
            "reason": "target metadata missing required 'data_origin'",
        }

    # Guard: refuse comparing two identically generated source_stil_locked tables with identical CSV SHA-256 as tester signoff
    if src_meta.get("data_origin") == "source_stil_locked" and tgt_origin == "source_stil_locked":
        return EXIT_INPUT_ERROR, {
            "verdict": "INPUT_ERROR",
            "exit_code": EXIT_INPUT_ERROR,
            "reason": "refused comparing two source_stil_locked exports; target must be converter export or explicitly labeled synthetic_test_target",
        }

    is_synthetic = bool(tgt_meta.get("is_synthetic")) or tgt_origin.startswith("synthetic")

    pins: List[str] = list(src_meta["pins"])
    if set(pins) - set(tgt_meta.get("pins", [])):
        missing_p = sorted(set(pins) - set(tgt_meta.get("pins", [])))
        return EXIT_INPUT_ERROR, {
            "verdict": "INPUT_ERROR",
            "exit_code": EXIT_INPUT_ERROR,
            "reason": f"target metadata missing pins required by source: {missing_p[:10]}",
        }

    # Load optional explicit idle-cycle map: {after_source_cycle: (count, reason)}
    idle_insertions: Dict[int, Tuple[int, str]] = {}
    if idle_map_path is not None:
        imap = json.loads(idle_map_path.read_text(encoding="utf-8"))
        for entry in imap.get("insertions", []):
            after_c = int(entry["after_source_cycle"])
            cnt = int(entry["count"])
            reason = str(entry.get("reason", "documented_idle"))
            if cnt <= 0 or after_c in idle_insertions:
                return EXIT_INPUT_ERROR, {
                    "verdict": "INPUT_ERROR",
                    "exit_code": EXIT_INPUT_ERROR,
                    "reason": f"invalid idle_map entry: {entry}",
                }
            idle_insertions[after_c] = (cnt, reason)

    src_iter = iter_canonical_cycles(src_csv, pins)
    tgt_fmt = tgt_meta.get("format", "canonical_csv")
    if tgt_fmt == "canonical_csv":
        tgt_iter = iter_canonical_cycles(tgt_csv, pins)
    elif tgt_fmt == "rle_target_csv":
        tgt_iter = iter_rle_target_cycles(tgt_csv, pins)
    else:
        return EXIT_INPUT_ERROR, {
            "verdict": "INPUT_ERROR",
            "exit_code": EXIT_INPUT_ERROR,
            "reason": f"unsupported target format {tgt_fmt!r}",
        }

    total_diffs = 0
    unresolved_count = 0
    first_diff: Optional[Dict] = None
    first_unresolved: Optional[Dict] = None
    diffs_by_pin: Counter = Counter()
    diffs_by_category: Counter = Counter()
    compared_cycles = 0
    compared_pin_cycles = 0
    idle_cycles_verified = 0

    def consume_documented_idles(after_src_cyc: int) -> None:
        nonlocal total_diffs, first_diff, idle_cycles_verified
        if after_src_cyc not in idle_insertions:
            return
        cnt, reason = idle_insertions[after_src_cyc]
        for k in range(cnt):
            nxt = next(tgt_iter, None)
            if nxt is None:
                total_diffs += 1
                diffs_by_category["length_or_truncation"] += 1
                if first_diff is None:
                    first_diff = {
                        "category": "length_or_truncation",
                        "source_cycle0": after_src_cyc,
                        "reason": f"target ended early during documented idle insertion ({reason}, step {k+1}/{cnt})",
                    }
                return
            t_cyc, t_bkt = nxt
            # Verify documented idle cycles do NOT compare or pulse clocks unexpectedly
            for p in pins:
                tr = t_bkt.get(p)
                if tr is None:
                    continue
                if tr["compare_en"] == "1" or tr["action"] == "drive_clock_pulse":
                    total_diffs += 1
                    diffs_by_pin[p] += 1
                    diffs_by_category["illegal_active_in_idle_cycle"] += 1
                    if first_diff is None:
                        first_diff = {
                            "category": "illegal_active_in_idle_cycle",
                            "source_cycle0": None,
                            "target_cycle0": t_cyc,
                            "target_vec_addr": tr["vec_addr"],
                            "target_repeat_pos": int(tr["repeat_pos"]),
                            "pin": p,
                            "target_line": int(tr["src_line"]),
                            "reason": f"documented idle cycle ({reason}) had active compare/clock pulse on {p}",
                            "target_record": tr,
                        }
            idle_cycles_verified += 1

    # Optional pre-cycle-0 idle cycles (after_source_cycle = -1)
    consume_documented_idles(-1)

    for s_cyc, s_bkt in src_iter:
        tgt_item = next(tgt_iter, None)
        if tgt_item is None:
            total_diffs += len(pins)
            diffs_by_category["length_or_truncation"] += len(pins)
            for p in pins:
                diffs_by_pin[p] += 1
            if first_diff is None:
                sample_p = pins[0]
                sr = s_bkt[sample_p]
                first_diff = {
                    "category": "length_or_truncation",
                    "source_cycle0": s_cyc,
                    "target_cycle0": None,
                    "target_vec_addr": None,
                    "target_repeat_pos": None,
                    "pin": sample_p,
                    "pin_dir": sr["pin_dir"],
                    "label": sr["label"],
                    "source_kind": sr["source_kind"],
                    "source_line": int(sr["src_line"]),
                    "target_line": None,
                    "reason": f"target truncated early at source_cycle0={s_cyc} (label={sr['label']}, source_kind={sr['source_kind']})",
                    "source_record": sr,
                    "target_record": None,
                }
            continue

        t_cyc, t_bkt = tgt_item
        compared_cycles += 1
        for p in pins:
            sr = s_bkt[p]
            tr = t_bkt.get(p)
            compared_pin_cycles += 1
            if tr is None:
                total_diffs += 1
                diffs_by_pin[p] += 1
                diffs_by_category["missing_pin_in_target_cycle"] += 1
                if first_diff is None:
                    first_diff = {
                        "category": "missing_pin_in_target_cycle",
                        "source_cycle0": s_cyc,
                        "target_cycle0": t_cyc,
                        "pin": p,
                        "label": sr["label"],
                        "source_line": int(sr["src_line"]),
                        "reason": f"pin {p} missing in target at target_cycle0={t_cyc}",
                    }
                continue

            if sr["action"] == "unresolved" or tr["action"] == "unresolved" or sr["expected_state"] == "T" or tr["expected_state"] == "T":
                unresolved_count += 1
                if first_unresolved is None:
                    first_unresolved = {
                        "source_cycle0": s_cyc,
                        "target_cycle0": t_cyc,
                        "target_vec_addr": tr["vec_addr"],
                        "target_repeat_pos": int(tr["repeat_pos"]),
                        "pin": p,
                        "label": sr["label"],
                        "source_line": int(sr["src_line"]),
                        "target_line": int(tr["src_line"]),
                        "source_state": sr["expected_state"],
                        "target_state": tr["expected_state"],
                    }
                continue

            diff_fields = [k for k in COMPARE_FIELDS if sr[k] != tr[k]]
            if diff_fields:
                cat = classify_diff(sr, tr, diff_fields)
                total_diffs += 1
                diffs_by_pin[p] += 1
                diffs_by_category[cat] += 1
                if first_diff is None:
                    first_diff = {
                        "category": cat,
                        "source_cycle0": s_cyc,
                        "target_cycle0": t_cyc,
                        "target_vec_addr": tr["vec_addr"],
                        "target_repeat_pos": int(tr["repeat_pos"]),
                        "pin": p,
                        "pin_dir": sr["pin_dir"],
                        "label": sr["label"],
                        "source_kind": sr["source_kind"],
                        "source_line": int(sr["src_line"]),
                        "target_line": int(tr["src_line"]),
                        "diff_fields": diff_fields,
                        "source_record": {k: sr[k] for k in COMPARE_FIELDS},
                        "target_record": {k: tr[k] for k in COMPARE_FIELDS},
                    }

        consume_documented_idles(s_cyc)

    # Check if target has extra trailing cycles beyond source
    extra_tgt_cycles = 0
    for t_cyc, t_bkt in tgt_iter:
        extra_tgt_cycles += 1
        total_diffs += len(pins)
        diffs_by_category["extra_trailing_target_cycles"] += len(pins)
        if first_diff is None:
            sample_p = pins[0]
            tr = t_bkt.get(sample_p)
            first_diff = {
                "category": "extra_trailing_target_cycles",
                "source_cycle0": None,
                "target_cycle0": t_cyc,
                "target_vec_addr": tr["vec_addr"] if tr else None,
                "target_repeat_pos": int(tr["repeat_pos"]) if tr else None,
                "pin": sample_p,
                "target_line": int(tr["src_line"]) if tr else None,
                "reason": f"target has extra trailing cycle(s) starting at target_cycle0={t_cyc}",
            }

    if total_diffs > 0:
        verdict, exit_code = "MISMATCH", EXIT_MISMATCH
    elif unresolved_count > 0:
        verdict, exit_code = "UNRESOLVED", EXIT_UNRESOLVED
    else:
        verdict, exit_code = "MATCH", EXIT_MATCH

    report = {
        "schema_version": SCHEMA_VERSION,
        "verdict": verdict,
        "exit_code": exit_code,
        "is_synthetic_target": is_synthetic,
        "v93000_validated": False,
        "provenance_notice": (
            "SYNTHETIC_TARGET_INTERFACE_TEST_ONLY: NOT V93000/SmarTest 8 validated"
            if is_synthetic
            else "OFFLINE_CONVERTER_TABLE_COMPARISON: hardware/silicon not validated"
        ),
        "source": {
            "csv": str(src_csv),
            "ref_file": src_meta.get("ref_file"),
            "ref_sha256": src_meta.get("ref_sha256"),
            "data_origin": src_meta.get("data_origin"),
            "profile": src_meta.get("profile"),
            "pin_scope": src_meta.get("pin_scope"),
            "total_cycles": src_meta.get("total_cycles"),
        },
        "target": {
            "csv": str(tgt_csv),
            "format": tgt_fmt,
            "ref_file": tgt_meta.get("ref_file"),
            "ref_sha256": tgt_meta.get("ref_sha256"),
            "data_origin": tgt_origin,
            "idle_map_used": str(idle_map_path) if idle_map_path else None,
            "idle_cycles_verified": idle_cycles_verified,
            "extra_trailing_cycles": extra_tgt_cycles,
        },
        "summary": {
            "pin_count": len(pins),
            "pins_preview": pins[:6] if len(pins) > 6 else pins,
            "compared_cycles": compared_cycles,
            "compared_pin_cycles": compared_pin_cycles,
            "total_diffs": total_diffs,
            "unresolved_count": unresolved_count,
            "diffs_by_category": dict(diffs_by_category),
            "diffs_by_pin_top10": dict(diffs_by_pin.most_common(10)),
        },
        "first_diff": first_diff,
        "first_unresolved": first_unresolved,
    }

    if json_out:
        json_out.parent.mkdir(parents=True, exist_ok=True)
        json_out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    return exit_code, report


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="DFT-005 canonical source exporter and pre/post-import cycle comparator")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_exp = sub.add_parser("export-source", help="Export canonical multi-pin source cycle table from STIL")
    p_exp.add_argument("stil", type=Path)
    p_exp.add_argument("out_csv", type=Path)
    p_exp.add_argument("--meta-out", type=Path, required=True)
    p_exp.add_argument("--scope", choices=["single", "all_po", "po_gpio_clocks", "all_63"], default="single")
    p_exp.add_argument("--pins", help="Comma-separated explicit pin list (overrides --scope)")
    p_exp.add_argument("--profile", choices=sorted(spt.TRUSTED_PROFILES.keys()))
    p_exp.add_argument("--verify-sha256", action="store_true")

    p_cmp = sub.add_parser("compare", help="Compare canonical source table against target converter/synthetic table")
    p_cmp.add_argument("--source-csv", type=Path, required=True)
    p_cmp.add_argument("--source-meta", type=Path, required=True)
    p_cmp.add_argument("--target-csv", type=Path, required=True)
    p_cmp.add_argument("--target-meta", type=Path, required=True)
    p_cmp.add_argument("--idle-map", type=Path, help="Optional explicit idle-cycle insertion map JSON")
    p_cmp.add_argument("--json-out", type=Path, help="Output JSON comparison report")

    args = ap.parse_args(argv)

    if args.cmd == "export-source":
        try:
            meta = export_canonical_source(
                args.stil, args.out_csv, args.meta_out, args.scope, args.pins, args.profile, args.verify_sha256
            )
        except spt.StilError as err:
            print(f"ERROR [{err.code}] (line {err.line}): {err.message}", file=sys.stderr)
            return err.exit_code
        except Exception as exc:
            print(f"ERROR [export-source]: {exc}", file=sys.stderr)
            return EXIT_INPUT_ERROR
        print(
            f"OK export-source scope={meta['pin_scope']} pins={meta['pin_count']} "
            f"cycles={meta['total_cycles']} rows={meta['total_rows']} ref_sha256={meta['ref_sha256'][:12]}"
        )
        return EXIT_MATCH

    rc, report = compare_tables(
        args.source_csv, args.source_meta, args.target_csv, args.target_meta, args.idle_map, args.json_out
    )
    if rc == EXIT_MATCH:
        tag = "[SYNTHETIC]" if report["is_synthetic_target"] else "[TARGET]"
        s = report["summary"]
        print(f"MATCH {tag} pins={s['pin_count']} cycles={s['compared_cycles']} pin_cycles={s['compared_pin_cycles']} diffs=0 unresolved=0")
    elif rc == EXIT_MISMATCH:
        s = report["summary"]
        print(f"MISMATCH diffs={s['total_diffs']} unresolved={s['unresolved_count']} first_diff={json.dumps(report['first_diff'], ensure_ascii=False)}", file=sys.stderr)
    elif rc == EXIT_UNRESOLVED:
        s = report["summary"]
        print(f"UNRESOLVED unresolved={s['unresolved_count']} first_unresolved={json.dumps(report['first_unresolved'], ensure_ascii=False)}", file=sys.stderr)
    else:
        print(f"INPUT_ERROR: {report.get('reason')}", file=sys.stderr)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
