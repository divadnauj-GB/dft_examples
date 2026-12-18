#!/usr/bin/env python3
"""Formal Tessent STIL 1.0 subset verifier and cycle-by-cycle pin tracer for Croc Example 1 (stuck-at).

Features:
- Strictly parses and validates the Croc stuck-at Tessent STIL 1.0 subset from syntax
  (never trusts footer counts blindly).
- Enforces structural capture and final-unload anchors on both chain tests and data patterns,
  preventing truncated-and-recounted STIL files from passing.
- Supports explicit trusted sample profiles (stuck_3, stuck_64, stuck_full) and independent
  reference CSV / SHA-256 comparison with exact first-difference reporting.
- Classifies outcomes into 4 distinct exit codes:
    0 = ok
    1 = syntax_error (grammar, subset, waveform, width, label, or structural anchor error)
    2 = reference_mismatch (syntactically valid, but violates profile, SHA-256, or ref CSV)
    3 = unresolved (contains T / undecidable compare state)
- Backward-compatible with legacy 2-argument invocation:
    python -B -X utf8 stil_pin_trace.py <in.stil> <out.csv>
"""

from __future__ import annotations

import argparse
import bisect
import csv
import hashlib
import json
import re
import sys
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Dict, List, Optional, Tuple

EXIT_OK = 0
EXIT_SYNTAX_ERROR = 1
EXIT_REFERENCE_MISMATCH = 2
EXIT_UNRESOLVED = 3

EXPECTED_TSET = "tset_gen_tp1"
EXPECTED_PERIOD_NS = 40
EXPECTED_MACRO = "scan_edt_grp1"
EXPECTED_CHAIN_COUNT = 37
EXPECTED_SCAN_WIDTH = 102
EXPECTED_COUNTS_DIR = {"In": 19, "Out": 12, "InOut": 32}

EXPECTED_SCAN_CHAINS = [
    ("edt_croc_chip_rtl2_tessent_edt_c1_inst__edt_block_channel1", "unused3_i", "unused4_o"),
    ("edt_croc_chip_rtl2_tessent_edt_c1_inst__edt_block_channel2", "unused4_i", "unused5_o"),
    ("edt_croc_chip_rtl2_tessent_edt_c1_inst__edt_block_channel3", "unused5_i", "unused6_o"),
]

EXPECTED_CHANNEL_GROUPS = {
    "_edt_croc_chip_rtl2_tessent_edt_c1_inst__edt_block_channel1_unused3_i_": ("ScanIn", "unused3_i", 102),
    "_edt_croc_chip_rtl2_tessent_edt_c1_inst__edt_block_channel1_unused4_o_": ("ScanOut", "unused4_o", 102),
    "_edt_croc_chip_rtl2_tessent_edt_c1_inst__edt_block_channel2_unused4_i_": ("ScanIn", "unused4_i", 102),
    "_edt_croc_chip_rtl2_tessent_edt_c1_inst__edt_block_channel2_unused5_o_": ("ScanOut", "unused5_o", 102),
    "_edt_croc_chip_rtl2_tessent_edt_c1_inst__edt_block_channel3_unused5_i_": ("ScanIn", "unused5_i", 102),
    "_edt_croc_chip_rtl2_tessent_edt_c1_inst__edt_block_channel3_unused6_o_": ("ScanOut", "unused6_o", 102),
}

EXPECTED_WAVEFORMS = {
    "input_time_gen_0": "01 { '0ns' D/U; }",
    "input_time_gen_1": "01 { '0ns' D; '20ns' D/U; '30ns' D; }",
    "output_time_gen_0": "LHXT { '10ns' L/H/X/T; }",
    "output_time_gen_1": "LHXT { '29ns' L/H/X/T; }",
    "_bidi_": "LHXT { '0ns' Z; '10ns' L/H/X/T; } 01Z { '0ns' D/U/Z; }",
}

OUTPUT_TIME_OFFSETS = {
    "output_time_gen_0": 10,
    "output_time_gen_1": 29,
}

# Trusted sample profiles for Croc Example 1 stuck-at native exports (2nd-round baseline).
TRUSTED_PROFILES = {
    "stuck_3": {
        "description": "Native PatDB slice 0..2 (DFT-002 / dft93k_01)",
        "chain_patterns": 37,
        "data_patterns": 3,
        "simple_v": 144,
        "macros": 42,
        "vectors": 186,
        "tester_cycles": 4428,
        "preamble_v": 99,
        "sha256": "c224be17bd1333fea0561f3cda4ccb8eac89758c795a94a865132dd742c64524",
        "expected_pin_time_group": {"unused4_o": "output_time_gen_0", "unused5_o": "output_time_gen_0", "unused6_o": "output_time_gen_0", "tdo_p": "output_time_gen_1"},
    },
    "stuck_64": {
        "description": "Native PatDB slice 0..63 (dft93k_02)",
        "chain_patterns": 37,
        "data_patterns": 64,
        "simple_v": 266,
        "macros": 103,
        "vectors": 369,
        "tester_cycles": 10772,
        "preamble_v": 99,
        "sha256": "33ec1dba6bf4f98ffd4a9cc3bcffa7c5194da04f5cf756b098a40596fba02c7f",
        "expected_pin_time_group": {"unused4_o": "output_time_gen_0", "unused5_o": "output_time_gen_0", "unused6_o": "output_time_gen_0", "tdo_p": "output_time_gen_1"},
    },
    "stuck_full": {
        "description": "Full 2nd-round stuck-at STIL (0..1288)",
        "chain_patterns": 37,
        "data_patterns": 1289,
        "simple_v": 2885,
        "macros": 1328,
        "vectors": 4213,
        "tester_cycles": 138341,
        "preamble_v": 99,
        "sha256": "1b71799ebd183672f9e02bb9558d8e88b453b68d7b5da45546a16eb950677bf5",
        "expected_pin_time_group": {"unused4_o": "output_time_gen_0", "unused5_o": "output_time_gen_0", "unused6_o": "output_time_gen_0", "tdo_p": "output_time_gen_1"},
    },
}


class StilError(Exception):
    def __init__(self, code: str, message: str, line: Optional[int] = None, exit_code: int = EXIT_SYNTAX_ERROR):
        super().__init__(message)
        self.code = code
        self.message = message
        self.line = line
        self.exit_code = exit_code


@dataclass
class CycleRow:
    cycle0: int
    abs_start_ns: int
    abs_compare_ns: Optional[int]
    rel_compare_ns: Optional[int]
    period_ns: int
    source: str
    stmt_index: int
    label: str
    bit_in_macro: Optional[int]
    pin: str
    time_group: str
    symbol: str
    compared: str
    src_line: int


class LineIndex:
    """O(log N) 1-based line number lookup from character offset."""

    def __init__(self, text: str):
        self.nl = [i for i, ch in enumerate(text) if ch == "\n"]

    def line_of(self, offset: int) -> int:
        return bisect.bisect_right(self.nl, max(0, offset) - 1) + 1


def line_of(text: str, offset: int, lidx: Optional[LineIndex] = None) -> int:
    if lidx is not None:
        return lidx.line_of(offset)
    return text.count("\n", 0, max(0, offset)) + 1


_WS_RE = re.compile(r"\s*")


def skip_ws(text: str, pos: int) -> int:
    m = _WS_RE.match(text, pos)
    return m.end() if m else pos


def norm_ws(s: str) -> str:
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"\s*([{};])\s*", r" \1 ", s)
    return re.sub(r"\s+", " ", s).strip()


def mask_keep_newlines(m: re.Match) -> str:
    return "".join("\n" if ch == "\n" else " " for ch in m.group(0))


def strip_comments_preserve_lines(raw: str) -> str:
    # Replace Ann {* ... *} first, then // comments, preserving exact length and line numbers.
    txt = re.sub(r"Ann\s*\{\*.*?\*\}", mask_keep_newlines, raw, flags=re.S)
    txt = re.sub(r"//[^\n]*", mask_keep_newlines, txt)
    return txt


def match_brace(text: str, open_idx: int) -> int:
    if open_idx >= len(text) or text[open_idx] != "{":
        raise StilError("SYNTAX_BRACE", "expected '{'", line_of(text, open_idx))
    depth = 0
    for idx in range(open_idx, len(text)):
        ch = text[idx]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return idx
    raise StilError("SYNTAX_UNBALANCED_BRACE", "unbalanced '{'", line_of(text, open_idx))


def extract_block(text: str, pattern: str, what: str, base_offset: int = 0, raw: Optional[str] = None) -> Tuple[str, int, int]:
    matches = list(re.finditer(pattern, text))
    if not matches:
        raise StilError("MISSING_BLOCK", f"missing {what}", line_of(raw or text, base_offset))
    if len(matches) > 1:
        raise StilError("DUPLICATE_BLOCK", f"duplicate {what}", line_of(raw or text, base_offset + matches[1].start()))
    m = matches[0]
    open_idx = m.end() - 1
    close_idx = match_brace(text, open_idx)
    return text[m.end():close_idx], m.end(), close_idx


def expand_vector_str(val_str: str, allowed_chars: str, src_line: int, ctx: str) -> List[str]:
    out: List[str] = []
    pos = 0
    n = len(val_str)
    while pos < n:
        ch = val_str[pos]
        if ch.isspace():
            pos += 1
            continue
        if ch == "\\":
            m = re.match(r"\\r(\d+)\s+(\S)", val_str[pos:])
            if not m:
                raise StilError(
                    "MALFORMED_REPEAT",
                    f"malformed repeat syntax in {ctx}: {val_str[pos:pos+16]!r}",
                    src_line,
                )
            rep = int(m.group(1))
            sym = m.group(2)
            if rep <= 0 or rep > 1024:
                raise StilError("BAD_REPEAT_COUNT", f"repeat count {rep} out of range in {ctx}", src_line)
            if sym not in allowed_chars:
                raise StilError("UNSUPPORTED_SYMBOL", f"unsupported symbol {sym!r} in {ctx}", src_line)
            out.extend([sym] * rep)
            pos += m.end()
        else:
            if ch not in allowed_chars:
                raise StilError("UNSUPPORTED_SYMBOL", f"unsupported symbol {ch!r} in {ctx}", src_line)
            out.append(ch)
            pos += 1
    return out


def classify_symbol(sym: str, rel_compare_ns: int) -> Tuple[str, Optional[int]]:
    if sym in ("H", "L"):
        return "yes", rel_compare_ns
    if sym == "X":
        return "no_mask", None
    if sym == "T":
        return "T_unresolved", None
    if sym == "Z":
        return "Z_highz", None
    raise ValueError(f"unexpected symbol {sym!r}")


def parse_header_verify(raw: str) -> Dict[str, str]:
    info: Dict[str, str] = {}
    for m in re.finditer(r"Ann\s*\{\*\s*([A-Za-z0-9_]+)\s*[:=]\s*([^\*]+?)\s*\*\}", raw):
        k, v = m.group(1).strip(), m.group(2).strip()
        if k in {"Fault", "pattern_begin", "pattern_end", "edt_external", "pattern_checksum", "test_set_type"}:
            info[k] = v
    return info


def parse_signals(txt: str, raw: str) -> Dict[str, str]:
    blk, start, _ = extract_block(txt, r"\bSignals\s*\{", "Signals", 0, raw)
    signals: Dict[str, str] = {}
    pos = 0
    tok = re.compile(r'\s*"([^"]+)"\s+(In|Out|InOut)\s*;')
    while blk[pos:].strip():
        m = tok.match(blk, pos)
        if not m:
            raise StilError("SYNTAX_SIGNALS", f"unsupported Signals entry: {blk[pos:].strip()[:40]}", line_of(raw, start + pos))
        name, direction = m.group(1), m.group(2)
        if name in signals:
            raise StilError("DUPLICATE_SIGNAL", f"duplicate signal {name!r}", line_of(raw, start + pos))
        signals[name] = direction
        pos = m.end()
    counts = {d: sum(1 for v in signals.values() if v == d) for d in ("In", "Out", "InOut")}
    if counts != EXPECTED_COUNTS_DIR:
        raise StilError("SIGNAL_COUNTS", f"unexpected signal direction counts {counts}, expected {EXPECTED_COUNTS_DIR}", line_of(raw, start))
    if "tck_p" not in signals or signals["tck_p"] != "In":
        raise StilError("MISSING_CLOCK", "pattern clock 'tck_p' (In) not declared in Signals", line_of(raw, start))
    return signals


def parse_signal_groups(txt: str, raw: str, signals: Dict[str, str]) -> Tuple[Dict[str, List[str]], Dict[str, Tuple[str, str, int]]]:
    blk, start, _ = extract_block(txt, r"\bSignalGroups\s*\{", "SignalGroups", 0, raw)
    groups: Dict[str, List[str]] = {}
    scan_groups: Dict[str, Tuple[str, str, int]] = {}
    pos = 0
    tok = re.compile(
        r"""\s*(?:"([^"]+)"|([A-Za-z_]\w*))\s*=\s*'([^']*)'\s*(?:\{\s*(ScanIn|ScanOut)\s+(\d+)\s*;\s*\}|;)"""
    )
    while blk[pos:].strip():
        m = tok.match(blk, pos)
        if not m:
            raise StilError(
                "SYNTAX_SIGNALGROUPS",
                f"unsupported SignalGroups entry: {blk[pos:].strip()[:50]}",
                line_of(raw, start + pos),
            )
        gname = m.group(1) or m.group(2)
        members = re.findall(r'"([^"]+)"', m.group(3))
        if not members:
            raise StilError("EMPTY_SIGNALGROUP", f"empty SignalGroup {gname!r}", line_of(raw, start + pos))
        if len(set(members)) != len(members):
            raise StilError("DUPLICATE_GROUP_MEMBER", f"duplicate member in SignalGroup {gname!r}", line_of(raw, start + pos))
        for mem in members:
            if mem not in signals:
                raise StilError("UNKNOWN_SIGNAL_IN_GROUP", f"signal {mem!r} in {gname!r} not in Signals", line_of(raw, start + pos))
        if gname in groups:
            raise StilError("DUPLICATE_SIGNALGROUP", f"duplicate SignalGroup {gname!r}", line_of(raw, start + pos))
        groups[gname] = members
        if m.group(4):
            if len(members) != 1:
                raise StilError("SCAN_GROUP_MULTI_PIN", f"scan group {gname!r} must map to 1 pin", line_of(raw, start + pos))
            scan_groups[gname] = (m.group(4), members[0], int(m.group(5)))
        pos = m.end()

    for gname, expected_dir in [("_pi_", "In"), ("_po_", "Out"), ("_bidi_", "InOut")]:
        if gname not in groups:
            raise StilError("MISSING_GROUP", f"missing SignalGroup {gname}", line_of(raw, start))
        expected_pins = sorted(k for k, v in signals.items() if v == expected_dir)
        if sorted(groups[gname]) != expected_pins:
            raise StilError("GROUP_MEMBERS_MISMATCH", f"SignalGroup {gname} does not match Signals ({expected_dir})", line_of(raw, start))

    in_gen = groups.get("input_time_gen_0", []) + groups.get("input_time_gen_1", [])
    out_gen = groups.get("output_time_gen_0", []) + groups.get("output_time_gen_1", [])
    if len(in_gen) != len(set(in_gen)) or sorted(in_gen) != sorted(groups["_pi_"]):
        raise StilError("INPUT_TIME_GEN_PARTITION", "input_time_gen_0/1 must cleanly partition _pi_", line_of(raw, start))
    if len(out_gen) != len(set(out_gen)) or sorted(out_gen) != sorted(groups["_po_"]):
        raise StilError("OUTPUT_TIME_GEN_PARTITION", "output_time_gen_0/1 must cleanly partition _po_", line_of(raw, start))

    if scan_groups != EXPECTED_CHANNEL_GROUPS:
        raise StilError(
            "EDT_CHANNEL_GROUPS_MISMATCH",
            f"EDT scan SignalGroups mismatch: got {len(scan_groups)} groups",
            line_of(raw, start),
        )
    return groups, scan_groups


def parse_timing(txt: str, raw: str) -> int:
    t_blk, t_start, _ = extract_block(txt, r"\bTiming\s+STUCK_timing\s*\{", "Timing STUCK_timing", 0, raw)
    wt_names = re.findall(r'\bWaveformTable\s+"?(\w+)"?\s*\{', txt)
    if wt_names != [EXPECTED_TSET]:
        raise StilError(
            "WAVEFORMTABLE_MISMATCH",
            f"expected single WaveformTable {EXPECTED_TSET!r}, got {wt_names}",
            line_of(raw, t_start),
        )
    wb, w_start, _ = extract_block(t_blk, rf'\bWaveformTable\s+"?{EXPECTED_TSET}"?\s*\{{', f"WaveformTable {EXPECTED_TSET}", t_start, raw)
    pm = re.search(r"\bPeriod\s+'(\d+)ns'\s*;", wb)
    if not pm or int(pm.group(1)) != EXPECTED_PERIOD_NS:
        raise StilError("PERIOD_MISMATCH", f"expected Period '{EXPECTED_PERIOD_NS}ns'", line_of(raw, w_start))

    wf_blk, wf_start, _ = extract_block(wb, r"\bWaveforms\s*\{", "Waveforms", w_start, raw)
    pos = 0
    seen: Dict[str, str] = {}
    head_re = re.compile(r"\s*([A-Za-z_]\w*)\s*\{")
    while wf_blk[pos:].strip():
        m = head_re.match(wf_blk, pos)
        if not m:
            raise StilError("SYNTAX_WAVEFORMS", f"unsupported Waveforms entry: {wf_blk[pos:].strip()[:40]}", line_of(raw, wf_start + pos))
        gname = m.group(1)
        close_idx = match_brace(wf_blk, m.end() - 1)
        seen[gname] = norm_ws(wf_blk[m.end():close_idx])
        pos = close_idx + 1

    if set(seen.keys()) != set(EXPECTED_WAVEFORMS.keys()):
        raise StilError("WAVEFORM_GROUPS_MISMATCH", f"Waveforms keys mismatch: {sorted(seen.keys())}", line_of(raw, wf_start))
    for gname, expected_norm in EXPECTED_WAVEFORMS.items():
        if seen[gname] != norm_ws(expected_norm):
            raise StilError(
                "WAVEFORM_DEF_CHANGED",
                f"Waveform for {gname} changed: got {seen[gname]!r}, expected {norm_ws(expected_norm)!r}",
                line_of(raw, wf_start),
            )
    return EXPECTED_PERIOD_NS


def parse_scan_structures(txt: str, raw: str) -> None:
    blk, start, _ = extract_block(txt, r"\bScanStructures\s*\{", "ScanStructures", 0, raw)
    chains = []
    pos = 0
    head_re = re.compile(r"\s*ScanChain\s+([A-Za-z_]\w*)\s*\{")
    while blk[pos:].strip():
        m = head_re.match(blk, pos)
        if not m:
            raise StilError("SYNTAX_SCANSTRUCTURES", f"unsupported ScanStructures entry: {blk[pos:].strip()[:40]}", line_of(raw, start + pos))
        cname = m.group(1)
        close_idx = match_brace(blk, m.end() - 1)
        cbody = blk[m.end():close_idx]
        sl = re.search(r"\bScanLength\s+(\d+)\s*;", cbody)
        inv = re.search(r"\bScanInversion\s+(\d+)\s*;", cbody)
        sin = re.search(r'\bScanIn\s+"([^"]+)"\s*;', cbody)
        sout = re.search(r'\bScanOut\s+"([^"]+)"\s*;', cbody)
        sclk = re.search(r'\bScanMasterClock\s+"([^"]+)"\s*;', cbody)
        if not all([sl, inv, sin, sout, sclk]):
            raise StilError("INCOMPLETE_SCANCHAIN", f"incomplete ScanChain {cname}", line_of(raw, start + pos))
        if int(sl.group(1)) != EXPECTED_SCAN_WIDTH or int(inv.group(1)) != 0 or sclk.group(1) != "unused2_i":
            raise StilError("SCANCHAIN_PARAMS_CHANGED", f"ScanChain {cname} params changed", line_of(raw, start + pos))
        chains.append((cname, sin.group(1), sout.group(1)))
        pos = close_idx + 1
    if chains != EXPECTED_SCAN_CHAINS:
        raise StilError("SCANCHAINS_MISMATCH", f"ScanStructures mismatch: {chains}", line_of(raw, start))


def parse_macro_defs(txt: str, raw: str) -> None:
    blk, start, _ = extract_block(txt, r"\bMacroDefs\s*\{", "MacroDefs", 0, raw)
    m_re = re.compile(r'\s*"([^"]+)"\s*\{')
    pos = 0
    macros = {}
    while blk[pos:].strip():
        m = m_re.match(blk, pos)
        if not m:
            raise StilError("SYNTAX_MACRODEFS", f"unsupported MacroDefs entry: {blk[pos:].strip()[:40]}", line_of(raw, start + pos))
        close_idx = match_brace(blk, m.end() - 1)
        macros[m.group(1)] = blk[m.end():close_idx]
        pos = close_idx + 1
    if list(macros.keys()) != [EXPECTED_MACRO]:
        raise StilError("MACRODEFS_MISMATCH", f"expected only MacroDef {EXPECTED_MACRO!r}, got {list(macros.keys())}", line_of(raw, start))
    mbody = macros[EXPECTED_MACRO]
    ws = re.findall(r"\bW\s+(\w+)\s*;", mbody)
    if ws != [EXPECTED_TSET, EXPECTED_TSET]:
        raise StilError("MACRODEF_W_MISMATCH", f"MacroDef {EXPECTED_MACRO} W statements mismatch: {ws}", line_of(raw, start))
    sh_blk, _, _ = extract_block(mbody, r"\bShift\s*\{", "Shift in MacroDef", start, raw)
    v_blk, _, _ = extract_block(sh_blk, r"\bV\s*\{", "V in MacroDef Shift", start, raw)
    assigns = dict(re.findall(r'"([^"]+)"\s*=\s*([^;\s]+)\s*;', v_blk))
    expected_assigns = {"unused0_i": "1", "unused1_i": "0", "unused2_i": "1"}
    for ch in EXPECTED_CHANNEL_GROUPS:
        expected_assigns[ch] = "#"
    if assigns != expected_assigns:
        raise StilError("MACRODEF_SHIFT_MISMATCH", f"MacroDef Shift V assignments changed", line_of(raw, start))


def parse_pattern_exec(txt: str, raw: str) -> None:
    pb_m = re.search(r"\bPatternBurst\s+(\w+)\s*\{", txt)
    if not pb_m:
        raise StilError("MISSING_PATTERNBURST", "missing PatternBurst", 1)
    pb_name = pb_m.group(1)
    pb_close = match_brace(txt, pb_m.end() - 1)
    pb_body = txt[pb_m.end():pb_close]
    if not re.search(r"\bPatList\s*\{\s*scan_test\s*;\s*\}", pb_body):
        raise StilError("PATTERNBURST_MISMATCH", "PatternBurst must reference scan_test", line_of(raw, pb_m.start()))

    pe_blk, pe_start, _ = extract_block(txt, r"\bPatternExec\s*\{", "PatternExec", 0, raw)
    if not re.search(r"\bTiming\s+STUCK_timing\s*;", pe_blk):
        raise StilError("PATTERNEXEC_TIMING", "PatternExec must reference STUCK_timing", line_of(raw, pe_start))
    if not re.search(rf"\bPatternBurst\s+{re.escape(pb_name)}\s*;", pe_blk):
        raise StilError("PATTERNEXEC_BURST", f"PatternExec must reference PatternBurst {pb_name}", line_of(raw, pe_start))


def parse_v_assignments(v_blk: str, v_offset: int, raw: str, lidx: Optional[LineIndex] = None) -> Dict[str, str]:
    assigns: Dict[str, str] = {}
    pos = skip_ws(v_blk, 0)
    n = len(v_blk)
    tok = re.compile(r"\s*(_pi_|_po_|_bidi_)\s*=([^;]*);")
    while pos < n:
        m = tok.match(v_blk, pos)
        if not m:
            raise StilError(
                "SYNTAX_V_ASSIGN",
                f"unsupported V assignment: {v_blk[pos:pos+50].strip()}",
                line_of(raw, v_offset + pos, lidx),
            )
        k = m.group(1)
        if k in assigns:
            raise StilError("DUPLICATE_V_KEY", f"duplicate {k} assignment in V", line_of(raw, v_offset + pos, lidx))
        assigns[k] = m.group(2)
        pos = skip_ws(v_blk, m.end())
    return assigns


def parse_macro_assignments(m_blk: str, m_offset: int, raw: str, lidx: Optional[LineIndex] = None) -> Dict[str, Tuple[str, int]]:
    assigns: Dict[str, Tuple[str, int]] = {}
    pos = skip_ws(m_blk, 0)
    n = len(m_blk)
    tok = re.compile(r'\s*"([^"]+)"\s*=([^;]*);')
    while pos < n:
        m = tok.match(m_blk, pos)
        if not m:
            raise StilError(
                "SYNTAX_MACRO_ASSIGN",
                f"unsupported Macro assignment: {m_blk[pos:pos+50].strip()}",
                line_of(raw, m_offset + pos, lidx),
            )
        ch = m.group(1)
        if ch in assigns:
            raise StilError("DUPLICATE_MACRO_CHANNEL", f"duplicate channel {ch!r} in Macro", line_of(raw, m_offset + pos, lidx))
        assigns[ch] = (m.group(2), line_of(raw, m_offset + m.start(), lidx))
        pos = skip_ws(m_blk, m.end())
    return assigns


def extract_pattern_markers(raw_body: str, body_offset: int, raw: str, lidx: Optional[LineIndex] = None) -> Dict[str, Tuple[int, int, int]]:
    markers: Dict[str, Tuple[int, int, int]] = {}
    for m in re.finditer(r"//(Chain Pattern|Pattern):(\d+)\s+Vector:(\d+)\s+TesterCycle:(\d+)", raw_body):
        kind = "chain_pattern" if m.group(1) == "Chain Pattern" else "pattern"
        lbl = f"{kind} {int(m.group(2))}"
        if lbl in markers:
            raise StilError("DUPLICATE_MARKER", f"duplicate marker comment for {lbl!r}", line_of(raw, body_offset + m.start(), lidx))
        markers[lbl] = (int(m.group(3)), int(m.group(4)), line_of(raw, body_offset + m.start(), lidx))
    return markers


def parse_and_expand(stil_path: Path, pin: str) -> Tuple[List[CycleRow], Dict]:
    raw_bytes = stil_path.read_bytes()
    sha256 = hashlib.sha256(raw_bytes).hexdigest()
    try:
        raw = raw_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise StilError("ENCODING_ERROR", f"UTF-8 decode failed: {exc}", 1)

    if not raw.lstrip().startswith("STIL 1.0;"):
        raise StilError("STIL_VERSION", "file must start with 'STIL 1.0;'", 1)

    hdr = parse_header_verify(raw)
    if hdr.get("Fault") and hdr["Fault"] != "STUCK":
        raise StilError("FAULT_MODEL", f"expected Fault STUCK, got {hdr['Fault']!r}", 1)
    if hdr.get("edt_external") and hdr["edt_external"] != "ON":
        raise StilError("EDT_EXTERNAL", f"expected edt_external ON, got {hdr['edt_external']!r}", 1)

    txt = strip_comments_preserve_lines(raw)
    signals = parse_signals(txt, raw)
    groups, scan_groups = parse_signal_groups(txt, raw, signals)
    period_ns = parse_timing(txt, raw)
    parse_scan_structures(txt, raw)
    parse_macro_defs(txt, raw)
    parse_pattern_exec(txt, raw)

    if pin not in groups["_po_"]:
        raise StilError("UNKNOWN_TARGET_PIN", f"target pin {pin!r} is not in _po_ ({groups['_po_']})", 1)
    pin_po_idx = groups["_po_"].index(pin)

    pin_time_groups = [g for g in ("output_time_gen_0", "output_time_gen_1") if pin in groups[g]]
    if len(pin_time_groups) != 1:
        raise StilError("PIN_TIME_GROUP", f"pin {pin!r} output_time_gen unresolved: {pin_time_groups}", 1)
    pin_time_group = pin_time_groups[0]
    rel_compare_ns = OUTPUT_TIME_OFFSETS[pin_time_group]

    pin_scan_channel: Optional[str] = None
    for ch_name, (ch_dir, ch_pin, _) in scan_groups.items():
        if ch_dir == "ScanOut" and ch_pin == pin:
            pin_scan_channel = ch_name
            break

    pi_names = groups["_pi_"]
    se_idx = pi_names.index("unused0_i")
    upd_idx = pi_names.index("unused1_i")
    tclk_idx = pi_names.index("unused2_i")

    lidx = LineIndex(raw)
    body, body_start, body_end = extract_block(txt, r'\bPattern\s+"?scan_test"?\s*\{', "Pattern scan_test", 0, raw)
    raw_body = raw[body_start:body_end]

    tc_matches = list(re.finditer(r"Ann\s*\{\*\s*Total count\s+Patterns:(\d+)\s+Vectors:(\d+)\s+TesterCycles:(\d+)\s*\*\}", raw_body))
    if len(tc_matches) != 1:
        raise StilError("FOOTER_TOTAL_COUNT", f"expected exactly 1 Total count annotation inside Pattern scan_test, found {len(tc_matches)}", lidx.line_of(body_start))
    tc_match = tc_matches[0]
    footer_pat, footer_vec, footer_cyc = map(int, tc_match.groups())
    footer_line = lidx.line_of(body_start + tc_match.start())

    markers = extract_pattern_markers(raw_body, body_start, raw, lidx)

    stmt_re = re.compile(
        r'\s*(?:W\s+(?P<w_name>\w+)\s*;|(?P<v>V)\s*\{|Macro\s+"(?P<macro_name>[^"]*)"\s*\{|"(?P<label>[^"]+)"\s*:)'
    )

    rows: List[CycleRow] = []
    pos = skip_ws(body, 0)
    body_len = len(body)
    seen_w = False
    last_pi: Optional[List[str]] = None
    last_po: Optional[List[str]] = None
    last_bidi: Optional[List[str]] = None
    nv = 0
    nm = 0
    stmt_idx = 0
    current_label = "<preamble>"
    label_order: List[Tuple[str, int, int, int]] = []  # (label, src_line, start_vec, start_cycle)
    per_label_events: Dict[str, List[Dict]] = {"<preamble>": []}

    while pos < body_len:
        m = stmt_re.match(body, pos)
        if not m:
            snippet = body[pos:pos + 60].strip()
            raise StilError("UNSUPPORTED_STATEMENT", f"unsupported statement or control flow: {snippet!r}", lidx.line_of(body_start + pos))
        stmt_start_abs = body_start + m.start()
        tok_ws = len(m.group(0)) - len(m.group(0).lstrip())
        stmt_line = lidx.line_of(stmt_start_abs + tok_ws)
        pos = m.end()

        if m.group("w_name") is not None:  # W <tset>;
            w_name = m.group("w_name")
            if w_name != EXPECTED_TSET:
                raise StilError("UNKNOWN_W_TABLE", f"unsupported WaveformTable {w_name!r}, expected {EXPECTED_TSET!r}", stmt_line)
            if seen_w or nv > 0 or nm > 0 or label_order:
                raise StilError("DUPLICATE_OR_LATE_W", f"only a single leading 'W {EXPECTED_TSET};' is allowed", stmt_line)
            seen_w = True
        elif m.group("label") is not None:  # "label":
            lbl = m.group("label")
            if not seen_w:
                raise StilError("LABEL_BEFORE_W", f"label {lbl!r} before 'W {EXPECTED_TSET};'", stmt_line)
            if lbl in per_label_events:
                raise StilError("DUPLICATE_LABEL", f"duplicate label {lbl!r}", stmt_line)
            current_label = lbl
            per_label_events[lbl] = []
            label_order.append((lbl, stmt_line, nv + nm, len(rows)))
            if lbl in markers:
                mk_vec, mk_cyc, mk_line = markers[lbl]
                if mk_vec != (nv + nm) or mk_cyc != len(rows):
                    raise StilError(
                        "MARKER_COORD_MISMATCH",
                        f"marker for {lbl!r} says Vector:{mk_vec} TesterCycle:{mk_cyc}, actual Vector:{nv+nm} Cycle:{len(rows)}",
                        mk_line,
                    )
        else:
            if not seen_w:
                raise StilError("STMT_BEFORE_W", f"V/Macro before 'W {EXPECTED_TSET};'", stmt_line)
            open_idx = pos - 1
            close_idx = match_brace(body, open_idx)
            blk = body[pos:close_idx]
            blk_offset = body_start + pos
            pos = close_idx + 1

            if m.group("v") is not None:  # V { ... }
                assigns = parse_v_assignments(blk, blk_offset, raw, lidx)
                if "_pi_" in assigns:
                    last_pi = expand_vector_str(assigns["_pi_"], "01", stmt_line, f"V._pi_ at cycle {len(rows)}")
                    if len(last_pi) != len(groups["_pi_"]):
                        raise StilError("PI_WIDTH", f"_pi_ width {len(last_pi)} != {len(groups['_pi_'])} at cycle {len(rows)}", stmt_line)
                elif last_pi is None:
                    raise StilError("MISSING_INIT_PI", f"no _pi_ value to inherit at cycle {len(rows)}", stmt_line)

                if "_po_" in assigns:
                    last_po = expand_vector_str(assigns["_po_"], "HLXTZ", stmt_line, f"V._po_ at cycle {len(rows)}")
                    if len(last_po) != len(groups["_po_"]):
                        raise StilError("PO_WIDTH", f"_po_ width {len(last_po)} != {len(groups['_po_'])} at cycle {len(rows)}", stmt_line)
                elif last_po is None:
                    raise StilError("MISSING_INIT_PO", f"no _po_ value to inherit at cycle {len(rows)}", stmt_line)

                if "_bidi_" in assigns:
                    last_bidi = expand_vector_str(assigns["_bidi_"], "01HLXTZ", stmt_line, f"V._bidi_ at cycle {len(rows)}")
                    if len(last_bidi) != len(groups["_bidi_"]):
                        raise StilError("BIDI_WIDTH", f"_bidi_ width {len(last_bidi)} != {len(groups['_bidi_'])} at cycle {len(rows)}", stmt_line)
                elif last_bidi is None:
                    raise StilError("MISSING_INIT_BIDI", f"no _bidi_ value to inherit at cycle {len(rows)}", stmt_line)

                cyc = len(rows)
                sym = last_po[pin_po_idx]
                cmp_state, rel_ns = classify_symbol(sym, rel_compare_ns)
                abs_start = cyc * period_ns
                rows.append(
                    CycleRow(
                        cycle0=cyc,
                        abs_start_ns=abs_start,
                        abs_compare_ns=(abs_start + rel_ns) if rel_ns is not None else None,
                        rel_compare_ns=rel_ns,
                        period_ns=period_ns,
                        source="V",
                        stmt_index=stmt_idx,
                        label=current_label,
                        bit_in_macro=None,
                        pin=pin,
                        time_group=pin_time_group,
                        symbol=sym,
                        compared=cmp_state,
                        src_line=stmt_line,
                    )
                )
                per_label_events[current_label].append(
                    {
                        "kind": "V",
                        "cycle0": cyc,
                        "src_line": stmt_line,
                        "stmt_index": stmt_idx,
                        "se": last_pi[se_idx],
                        "upd": last_pi[upd_idx],
                        "tclk": last_pi[tclk_idx],
                    }
                )
                nv += 1
                stmt_idx += 1
            else:  # Macro "<name>" { ... }
                mname = m.group("macro_name")
                if mname != EXPECTED_MACRO:
                    raise StilError("UNKNOWN_MACRO", f"unknown Macro {mname!r}, expected {EXPECTED_MACRO!r}", stmt_line)
                massigns = parse_macro_assignments(blk, blk_offset, raw, lidx)
                if set(massigns.keys()) != set(EXPECTED_CHANNEL_GROUPS.keys()):
                    missing = sorted(set(EXPECTED_CHANNEL_GROUPS.keys()) - set(massigns.keys()))
                    extra = sorted(set(massigns.keys()) - set(EXPECTED_CHANNEL_GROUPS.keys()))
                    raise StilError(
                        "MACRO_CHANNELS_MISMATCH",
                        f"Macro channels mismatch at cycle {len(rows)}: missing={missing}, extra={extra}",
                        stmt_line,
                    )
                expanded_ch: Dict[str, Tuple[List[str], int]] = {}
                for ch_name, (ch_dir, _, ch_width) in EXPECTED_CHANNEL_GROUPS.items():
                    raw_val, ch_line = massigns[ch_name]
                    allowed = "01" if ch_dir == "ScanIn" else "HLXTZ"
                    bits = expand_vector_str(raw_val, allowed, ch_line, f"Macro.{ch_name} at cycle {len(rows)}")
                    if len(bits) != ch_width:
                        raise StilError(
                            "MACRO_WIDTH_MISMATCH",
                            f"Macro channel {ch_name} width {len(bits)} != {ch_width} at cycle {len(rows)}",
                            ch_line,
                        )
                    expanded_ch[ch_name] = (bits, ch_line)

                start_cyc = len(rows)
                if pin_scan_channel is not None:
                    pin_bits, pin_line = expanded_ch[pin_scan_channel]
                else:
                    if last_po is None:
                        raise StilError("MISSING_INIT_PO", f"no _po_ value to inherit in Macro at cycle {start_cyc}", stmt_line)
                    pin_bits = [last_po[pin_po_idx]] * EXPECTED_SCAN_WIDTH
                    pin_line = stmt_line

                for bit_idx, sym in enumerate(pin_bits):
                    cyc = start_cyc + bit_idx
                    cmp_state, rel_ns = classify_symbol(sym, rel_compare_ns)
                    abs_start = cyc * period_ns
                    rows.append(
                        CycleRow(
                            cycle0=cyc,
                            abs_start_ns=abs_start,
                            abs_compare_ns=(abs_start + rel_ns) if rel_ns is not None else None,
                            rel_compare_ns=rel_ns,
                            period_ns=period_ns,
                            source="Macro",
                            stmt_index=stmt_idx,
                            label=current_label,
                            bit_in_macro=bit_idx,
                            pin=pin,
                            time_group=pin_time_group,
                            symbol=sym,
                            compared=cmp_state,
                            src_line=pin_line,
                        )
                    )
                if last_pi is not None:
                    last_pi = list(last_pi)
                    last_pi[se_idx] = "1"
                    last_pi[upd_idx] = "0"
                    last_pi[tclk_idx] = "1"
                per_label_events[current_label].append(
                    {
                        "kind": "Macro",
                        "start_cycle0": start_cyc,
                        "end_cycle0": start_cyc + EXPECTED_SCAN_WIDTH - 1,
                        "src_line": stmt_line,
                        "stmt_index": stmt_idx,
                    }
                )
                nm += 1
                stmt_idx += 1
        pos = skip_ws(body, pos)

    # --- Structural validation (independent of footer counts) ---
    if not seen_w:
        raise StilError("MISSING_W", f"missing 'W {EXPECTED_TSET};' in Pattern scan_test", line_of(raw, body_start))
    if not label_order:
        raise StilError("NO_LABELS", "no chain_pattern or pattern labels found", line_of(raw, body_start))

    preamble_evs = per_label_events["<preamble>"]
    if not preamble_evs or any(ev["kind"] != "V" for ev in preamble_evs):
        raise StilError("INVALID_PREAMBLE", "preamble before chain_pattern 0 must contain only V blocks (>=1)", line_of(raw, body_start))

    chain_labels: List[Tuple[int, str, int]] = []
    data_labels: List[Tuple[int, str, int]] = []
    seen_data = False
    for lbl, lline, _, _ in label_order:
        mc = re.fullmatch(r"chain_pattern (\d+)", lbl)
        md = re.fullmatch(r"pattern (\d+)", lbl)
        if mc:
            if seen_data:
                raise StilError("LABEL_ORDER", f"chain_pattern {lbl!r} appears after data patterns", lline)
            chain_labels.append((int(mc.group(1)), lbl, lline))
        elif md:
            seen_data = True
            data_labels.append((int(md.group(1)), lbl, lline))
        else:
            raise StilError("UNKNOWN_LABEL", f"unsupported label {lbl!r}", lline)

    if [idx for idx, _, _ in chain_labels] != list(range(EXPECTED_CHAIN_COUNT)):
        bad_line = chain_labels[-1][2] if chain_labels else line_of(raw, body_start)
        raise StilError(
            "CHAIN_LABEL_SEQUENCE",
            f"chain_pattern labels must be contiguous 0..{EXPECTED_CHAIN_COUNT-1}, got count={len(chain_labels)}",
            bad_line,
        )
    if not data_labels or [idx for idx, _, _ in data_labels] != list(range(len(data_labels))):
        bad_line = data_labels[-1][2] if data_labels else line_of(raw, body_start)
        raise StilError(
            "DATA_LABEL_SEQUENCE",
            f"data pattern labels must be contiguous 0..N-1 (N>=1), got {[idx for idx, _, _ in data_labels[:5]]}... (len={len(data_labels)})",
            bad_line,
        )

    n_data = len(data_labels)

    if "pattern_begin" in hdr and int(hdr["pattern_begin"]) != 0:
        raise StilError("HEADER_PATTERN_BEGIN", f"Header pattern_begin={hdr['pattern_begin']} != 0", 1)
    if "pattern_end" in hdr and int(hdr["pattern_end"]) != (n_data - 1):
        raise StilError("HEADER_PATTERN_END", f"Header pattern_end={hdr['pattern_end']} != {n_data - 1}", 1)

    def is_shift_setup_v(ev: Dict) -> bool:
        return ev["kind"] == "V" and ev["se"] == "1" and ev["upd"] == "1" and ev["tclk"] == "1"

    def is_capture_v(ev: Dict) -> bool:
        return ev["kind"] == "V" and ev["se"] == "0" and ev["upd"] == "0" and ev["tclk"] == "1"

    # Validate chain_pattern 0..35 => [V(shift_setup), Macro]
    # Validate chain_pattern 36 => [V(shift_setup), Macro, V(shift_setup), Macro] (chain final unload)
    for c_idx, lbl, lline in chain_labels:
        evs = per_label_events[lbl]
        if c_idx < EXPECTED_CHAIN_COUNT - 1:
            if not (len(evs) == 2 and is_shift_setup_v(evs[0]) and evs[1]["kind"] == "Macro"):
                raise StilError("CHAIN_PATTERN_SHAPE", f"{lbl!r} must be [V(se=1,upd=1), Macro], got {[e['kind'] for e in evs]}", lline)
        else:
            if not (
                len(evs) == 4
                and is_shift_setup_v(evs[0])
                and evs[1]["kind"] == "Macro"
                and is_shift_setup_v(evs[2])
                and evs[3]["kind"] == "Macro"
            ):
                raise StilError("CHAIN_FINAL_UNLOAD", f"{lbl!r} must include chain final unload [V, Macro, V, Macro], got {[e['kind'] for e in evs]}", lline)

    # Validate non-last data patterns 0..N-2 => [V(shift_setup), Macro, V(capture)+]
    for d_idx, lbl, lline in data_labels[:-1]:
        evs = per_label_events[lbl]
        if not (len(evs) >= 3 and is_shift_setup_v(evs[0]) and evs[1]["kind"] == "Macro" and all(is_capture_v(e) for e in evs[2:])):
            raise StilError(
                "DATA_PATTERN_SHAPE",
                f"{lbl!r} must be [V(se=1,upd=1), Macro, V(se=0,upd=0)+], got {[e['kind'] for e in evs]}",
                lline,
            )

    # Validate LAST data pattern N-1 => [V(shift_setup), Macro(load), V(capture)+, V(pre-unload se=1,upd=1), Macro(final unload)]
    last_d_idx, last_lbl, last_lline = data_labels[-1]
    last_evs = per_label_events[last_lbl]
    if len(last_evs) < 5:
        raise StilError(
            "MISSING_FINAL_CAPTURE_OR_UNLOAD",
            f"last label {last_lbl!r} has only {[e['kind'] for e in last_evs]}; requires [V(setup), Macro(load), V(capture)+, V(pre-unload), Macro(final unload)]",
            last_lline,
        )
    if not (is_shift_setup_v(last_evs[0]) and last_evs[1]["kind"] == "Macro"):
        raise StilError("LAST_PATTERN_LOAD_ANCHOR", f"{last_lbl!r} missing leading [V(setup), Macro(load)]", last_lline)
    if not (is_shift_setup_v(last_evs[-2]) and last_evs[-1]["kind"] == "Macro"):
        raise StilError(
            "MISSING_FINAL_UNLOAD_ANCHOR",
            f"{last_lbl!r} missing trailing [V(pre-unload se=1,upd=1), Macro(final unload)]",
            last_evs[-1]["src_line"],
        )
    cap_evs = last_evs[2:-2]
    if not cap_evs or not all(is_capture_v(e) for e in cap_evs):
        raise StilError(
            "MISSING_LAST_CAPTURE_ANCHOR",
            f"{last_lbl!r} missing valid capture V(se=0,upd=0) between load Macro and final unload Macro",
            last_lline,
        )

    expected_macros = EXPECTED_CHAIN_COUNT + 1 + n_data + 1
    if nm != expected_macros:
        raise StilError("MACRO_COUNT_INVARIANT", f"total Macros={nm} != chain({EXPECTED_CHAIN_COUNT}+1)+data({n_data}+1)={expected_macros}", footer_line)

    # Footer cross-check (syntax counts vs Total count annotation)
    if (n_data, nv + nm, len(rows)) != (footer_pat, footer_vec, footer_cyc):
        raise StilError(
            "FOOTER_COUNT_MISMATCH",
            f"syntax counts (Patterns={n_data}, Vectors={nv+nm}, Cycles={len(rows)}) != footer ({footer_pat}, {footer_vec}, {footer_cyc})",
            footer_line,
        )

    # Compute landmarks / anchors
    sym_counts = {k: sum(1 for r in rows if r.symbol == k) for k in ("H", "L", "X", "T", "Z")}
    first_cmp = next((r for r in rows if r.compared == "yes"), None)
    last_cmp = next((r for r in reversed(rows) if r.compared == "yes"), None)
    unresolved_cycles = [r.cycle0 for r in rows if r.compared == "T_unresolved"]

    first_data_lbl, first_data_line, first_data_vec, first_data_cyc = next(
        x for x in label_order if x[0] == "pattern 0"
    )
    first_chain_lbl, first_chain_line, first_chain_vec, first_chain_cyc = next(
        x for x in label_order if x[0] == "chain_pattern 0"
    )
    last_cap_ev = cap_evs[-1]
    pre_unload_ev = last_evs[-2]
    final_unload_ev = last_evs[-1]

    report = {
        "verdict_class": "ok",
        "exit_code": EXIT_OK,
        "input_file": str(stil_path),
        "input_sha256": sha256,
        "pin": pin,
        "pin_po_index": pin_po_idx,
        "pin_scan_channel": pin_scan_channel,
        "time_group": pin_time_group,
        "waveform_table": EXPECTED_TSET,
        "period_ns": period_ns,
        "rel_compare_ns": rel_compare_ns,
        "header_verify": hdr,
        "counts": {
            "preamble_v": len(preamble_evs),
            "chain_patterns": len(chain_labels),
            "data_patterns": n_data,
            "simple_v": nv,
            "macros": nm,
            "vectors": nv + nm,
            "tester_cycles": len(rows),
            "nominal_duration_ns": len(rows) * period_ns,
            "symbols": sym_counts,
            "compared_yes": sym_counts["H"] + sym_counts["L"],
            "masked_x": sym_counts["X"],
            "unresolved_t": sym_counts["T"],
            "highz_z": sym_counts["Z"],
        },
        "anchors": {
            "preamble_start": {"cycle0": 0, "src_line": preamble_evs[0]["src_line"]},
            "chain_test_start": {"label": first_chain_lbl, "cycle0": first_chain_cyc, "vector": first_chain_vec, "src_line": first_chain_line},
            "chain_final_unload": {
                "label": "chain_pattern 36",
                "start_cycle0": per_label_events["chain_pattern 36"][3]["start_cycle0"],
                "end_cycle0": per_label_events["chain_pattern 36"][3]["end_cycle0"],
                "src_line": per_label_events["chain_pattern 36"][3]["src_line"],
            },
            "data_pattern_0_start": {"label": first_data_lbl, "cycle0": first_data_cyc, "vector": first_data_vec, "src_line": first_data_line},
            "first_compare": (
                {
                    "cycle0": first_cmp.cycle0,
                    "symbol": first_cmp.symbol,
                    "source": first_cmp.source,
                    "label": first_cmp.label,
                    "rel_compare_ns": first_cmp.rel_compare_ns,
                    "abs_compare_ns": first_cmp.abs_compare_ns,
                    "src_line": first_cmp.src_line,
                }
                if first_cmp
                else None
            ),
            "last_capture": {
                "label": last_lbl,
                "cycle0": last_cap_ev["cycle0"],
                "abs_start_ns": last_cap_ev["cycle0"] * period_ns,
                "src_line": last_cap_ev["src_line"],
            },
            "pre_final_unload_v": {
                "label": last_lbl,
                "cycle0": pre_unload_ev["cycle0"],
                "src_line": pre_unload_ev["src_line"],
            },
            "final_unload_macro": {
                "label": last_lbl,
                "start_cycle0": final_unload_ev["start_cycle0"],
                "end_cycle0": final_unload_ev["end_cycle0"],
                "src_line": final_unload_ev["src_line"],
            },
            "last_compare": (
                {
                    "cycle0": last_cmp.cycle0,
                    "symbol": last_cmp.symbol,
                    "source": last_cmp.source,
                    "label": last_cmp.label,
                    "rel_compare_ns": last_cmp.rel_compare_ns,
                    "abs_compare_ns": last_cmp.abs_compare_ns,
                    "src_line": last_cmp.src_line,
                }
                if last_cmp
                else None
            ),
        },
        "unresolved_count": len(unresolved_cycles),
        "unresolved_cycles": unresolved_cycles[:20],
        "first_diff": None,
    }
    return rows, report


def write_compat_csv(path: Path, rows: List[CycleRow]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["cycle0", "source", "symbol", "compared", "rel_compare_ns"])
        for r in rows:
            w.writerow([r.cycle0, r.source, r.symbol, r.compared, "" if r.rel_compare_ns is None else r.rel_compare_ns])


def write_detailed_csv(path: Path, rows: List[CycleRow]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "cycle0", "abs_start_ns", "abs_compare_ns", "rel_compare_ns", "period_ns",
        "source", "stmt_index", "label", "bit_in_macro", "pin", "time_group",
        "symbol", "compared", "src_line",
    ]
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in rows:
            d = asdict(r)
            for k in ("abs_compare_ns", "rel_compare_ns", "bit_in_macro"):
                if d[k] is None:
                    d[k] = ""
            w.writerow(d)


def compare_with_ref_csv(rows: List[CycleRow], ref_csv: Path) -> Tuple[Optional[Dict], int]:
    with ref_csv.open("r", newline="", encoding="utf-8") as f:
        ref_rows = list(csv.DictReader(f))
    n_min = min(len(rows), len(ref_rows))
    diff_count = 0
    first_diff: Optional[Dict] = None

    for i in range(n_min):
        obs = rows[i]
        ref = ref_rows[i]
        obs_tuple = (
            str(obs.cycle0),
            obs.source,
            obs.symbol,
            obs.compared,
            "" if obs.rel_compare_ns is None else str(obs.rel_compare_ns),
        )
        ref_tuple = (
            ref["cycle0"],
            ref["source"],
            ref["symbol"],
            ref["compared"],
            ref["rel_compare_ns"],
        )
        if obs_tuple != ref_tuple:
            diff_count += 1
            if first_diff is None:
                first_diff = {
                    "kind": "cycle_mismatch",
                    "cycle0": obs.cycle0,
                    "pin": obs.pin,
                    "source": obs.source,
                    "label": obs.label,
                    "bit_in_macro": obs.bit_in_macro,
                    "src_line": obs.src_line,
                    "expected": {
                        "cycle0": ref["cycle0"],
                        "source": ref["source"],
                        "symbol": ref["symbol"],
                        "compared": ref["compared"],
                        "rel_compare_ns": ref["rel_compare_ns"],
                    },
                    "observed": {
                        "cycle0": str(obs.cycle0),
                        "source": obs.source,
                        "symbol": obs.symbol,
                        "compared": obs.compared,
                        "rel_compare_ns": "" if obs.rel_compare_ns is None else str(obs.rel_compare_ns),
                    },
                    "reason": "observed cycle differs from reference CSV",
                }
    if len(rows) != len(ref_rows):
        diff_count += abs(len(rows) - len(ref_rows))
        if first_diff is None:
            first_diff = {
                "kind": "length_mismatch",
                "cycle0": n_min,
                "pin": rows[0].pin if rows else "",
                "expected_rows": len(ref_rows),
                "observed_rows": len(rows),
                "reason": f"row count mismatch: observed {len(rows)} != expected {len(ref_rows)}",
            }
    return first_diff, diff_count


def check_profile(report: Dict, profile_name: str, verify_sha256: bool) -> Optional[Dict]:
    prof = TRUSTED_PROFILES[profile_name]
    c = report["counts"]
    for key in ("preamble_v", "chain_patterns", "data_patterns", "simple_v", "macros", "vectors", "tester_cycles"):
        if c[key] != prof[key]:
            return {
                "kind": "profile_count_mismatch",
                "profile": profile_name,
                "field": key,
                "expected": prof[key],
                "observed": c[key],
                "reason": f"profile {profile_name} expects {key}={prof[key]}, got {c[key]}",
            }
    exp_tg = prof.get("expected_pin_time_group", {}).get(report["pin"])
    if exp_tg and report["time_group"] != exp_tg:
        return {
            "kind": "profile_time_group_mismatch",
            "profile": profile_name,
            "pin": report["pin"],
            "expected": exp_tg,
            "observed": report["time_group"],
            "reason": f"profile {profile_name} expects pin {report['pin']} in {exp_tg}, got {report['time_group']}",
        }
    if verify_sha256 and report["input_sha256"] != prof["sha256"]:
        return {
            "kind": "profile_sha256_mismatch",
            "profile": profile_name,
            "expected": prof["sha256"],
            "observed": report["input_sha256"],
            "reason": f"profile {profile_name} SHA-256 mismatch",
        }
    return None


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Croc Example 1 stuck-at STIL formal verifier and pin tracer")
    ap.add_argument("stil", type=Path, help="Input STIL file")
    ap.add_argument("out_csv", type=Path, help="Output 5-column cycle CSV (compatible with DFT-002 trace.csv)")
    ap.add_argument("--pin", default="unused4_o", help="Target _po_ pin (default: unused4_o)")
    ap.add_argument("--profile", choices=sorted(TRUSTED_PROFILES.keys()), help="Explicit trusted sample profile")
    ap.add_argument("--verify-sha256", action="store_true", help="Also enforce profile SHA-256 fingerprint")
    ap.add_argument("--expect-sha256", help="Enforce an explicit input SHA-256")
    ap.add_argument("--ref-csv", type=Path, help="Compare expanded trace against an independent reference CSV")
    ap.add_argument("--detailed-csv", type=Path, help="Write extended coordinate CSV")
    ap.add_argument("--json-out", type=Path, help="Write structured JSON audit report")
    ap.add_argument("--allow-unresolved", action="store_true", help="Do not exit with code 3 when T_unresolved is present")
    args = ap.parse_args(argv)

    try:
        rows, report = parse_and_expand(args.stil, args.pin)
    except StilError as err:
        err_report = {
            "verdict_class": "syntax_error",
            "exit_code": err.exit_code,
            "error_code": err.code,
            "error_message": err.message,
            "error_line": err.line,
            "input_file": str(args.stil),
            "pin": args.pin,
        }
        if args.json_out:
            args.json_out.parent.mkdir(parents=True, exist_ok=True)
            args.json_out.write_text(json.dumps(err_report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        loc = f" (line {err.line})" if err.line is not None else ""
        print(f"ERROR [syntax_error:{err.code}]{loc}: {err.message}", file=sys.stderr)
        return err.exit_code

    write_compat_csv(args.out_csv, rows)
    if args.detailed_csv:
        write_detailed_csv(args.detailed_csv, rows)

    # Reference & profile checks (exit code 2 on mismatch)
    mismatch: Optional[Dict] = None
    diff_count = 0
    if args.profile:
        mismatch = check_profile(report, args.profile, args.verify_sha256)
        if mismatch:
            diff_count = 1
    if mismatch is None and args.expect_sha256:
        if report["input_sha256"].lower() != args.expect_sha256.lower():
            mismatch = {
                "kind": "sha256_mismatch",
                "expected": args.expect_sha256.lower(),
                "observed": report["input_sha256"],
                "reason": "input SHA-256 differs from --expect-sha256",
            }
            diff_count = 1
    if mismatch is None and args.ref_csv:
        mismatch, diff_count = compare_with_ref_csv(rows, args.ref_csv)

    if mismatch is not None:
        report["verdict_class"] = "reference_mismatch"
        report["exit_code"] = EXIT_REFERENCE_MISMATCH
        report["first_diff"] = mismatch
        report["total_diffs"] = diff_count
        if args.json_out:
            args.json_out.parent.mkdir(parents=True, exist_ok=True)
            args.json_out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"ERROR [reference_mismatch] diffs={diff_count} first_diff={json.dumps(mismatch, ensure_ascii=False)}", file=sys.stderr)
        return EXIT_REFERENCE_MISMATCH

    # Unresolved state check (exit code 3 when T_unresolved is present)
    if report["unresolved_count"] > 0 and not args.allow_unresolved:
        report["verdict_class"] = "unresolved"
        report["exit_code"] = EXIT_UNRESOLVED
        if args.json_out:
            args.json_out.parent.mkdir(parents=True, exist_ok=True)
            args.json_out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(
            f"ERROR [unresolved] T_unresolved={report['unresolved_count']} first_cycle0={report['unresolved_cycles'][0]}",
            file=sys.stderr,
        )
        return EXIT_UNRESOLVED

    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    c = report["counts"]
    print(
        f"OK pin={args.pin} patterns={c['data_patterns']} V={c['simple_v']} Macro={c['macros']} "
        f"Vectors={c['vectors']} cycles={c['tester_cycles']} H={c['symbols']['H']} L={c['symbols']['L']} X={c['symbols']['X']}"
    )
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
