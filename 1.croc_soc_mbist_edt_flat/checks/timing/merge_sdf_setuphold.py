#!/usr/bin/env python3
"""Merge separate Synopsys DC (SETUP ...)/(HOLD ...) SDF entries into (SETUPHOLD ...).

Why this exists:
  IHP SG13G2 standard-cell Verilog models (sg13g2_stdcell.v) declare combined
  $setuphold(...) timing checks inside their specify blocks, whereas Synopsys
  Design Compiler write_sdf -version 2.1 emits separate (SETUP ...) and (HOLD ...)
  lines inside (TIMINGCHECK ...). Without merging, Questa reports vsim-SDF-12090
  and skips back-annotating those timing checks.

Usage:
  python3 merge_sdf_setuphold.py <input.sdf> <output.sdf>
"""
from __future__ import annotations

import argparse
import pathlib
import re
import sys

_ENTRY_RE = re.compile(
    r"^\s*\((SETUP|HOLD)\s+(\([^)]+\)|\S+)\s+(\([^)]+\)|\S+)\s+(\([^)]+\))\s*\)\s*$"
)
_TC_BLOCK_RE = re.compile(r"\(TIMINGCHECK\r?\n(.*?)\r?\n(\s*)\)", re.S)


def merge_sdf_text(text: str) -> tuple[str, dict[str, int]]:
    stats = {
        "blocks": 0,
        "setup_in": 0,
        "hold_in": 0,
        "merged_setuphold": 0,
        "unmatched_setup": 0,
        "unmatched_hold": 0,
    }

    def _replace_block(match: re.Match[str]) -> str:
        stats["blocks"] += 1
        body = match.group(1)
        close_indent = match.group(2)
        setups: dict[tuple[str, str], str] = {}
        holds: dict[tuple[str, str], str] = {}
        others: list[str] = []

        for line in body.splitlines():
            m = _ENTRY_RE.match(line)
            if not m:
                others.append(line)
                continue
            kind, p1, p2, val = m.groups()
            key = (p1, p2)
            if kind == "SETUP":
                stats["setup_in"] += 1
                setups[key] = val
            else:
                stats["hold_in"] += 1
                holds[key] = val

        out: list[str] = []
        used_holds: set[tuple[str, str]] = set()
        for key, sval in setups.items():
            if key in holds:
                out.append(f"    (SETUPHOLD {key[0]} {key[1]} {sval} {holds[key]})")
                used_holds.add(key)
                stats["merged_setuphold"] += 1
            else:
                out.append(f"    (SETUP {key[0]} {key[1]} {sval})")
                stats["unmatched_setup"] += 1
        for key, hval in holds.items():
            if key not in used_holds:
                out.append(f"    (HOLD {key[0]} {key[1]} {hval})")
                stats["unmatched_hold"] += 1
        out.extend(others)
        return "(TIMINGCHECK\n" + "\n".join(out) + f"\n{close_indent})"

    merged = _TC_BLOCK_RE.sub(_replace_block, text)
    return merged, stats


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input_sdf", type=pathlib.Path)
    ap.add_argument("output_sdf", type=pathlib.Path)
    args = ap.parse_args(argv)

    src_text = args.input_sdf.read_text(encoding="utf-8")
    merged, stats = merge_sdf_text(src_text)
    args.output_sdf.write_text(merged, encoding="utf-8", newline="\n")
    print(
        f"SDF_MERGE_OK input={args.input_sdf} output={args.output_sdf} "
        f"blocks={stats['blocks']} setup_in={stats['setup_in']} hold_in={stats['hold_in']} "
        f"merged_setuphold={stats['merged_setuphold']} "
        f"unmatched_setup={stats['unmatched_setup']} unmatched_hold={stats['unmatched_hold']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
