#!/usr/bin/env python3
"""DFT-008: Build traceable V93000 / SmarTest 8 offline preparation bundle (pre-conversion readiness only).

Strictly separates offline source/reference preparation from site-dependent V93000 resources:
- Freezes pin list, directions, DFT roles, STIL waveform events, H/L/X/T/Z semantics, and sample SHA-256s
  directly from verified Croc Example 1 stuck-at and transition STIL files.
- Leaves all site-specific electrical/hardware fields explicitly marked TBD_BY_SITE_ENGINEER
  (NEVER fabricates SmarTest 8 version, licenses, voltage levels, pin-card numbers, or conversion logs).
- Gates transition pattern V93000 conversion behind DFT-006 VM PatDB confirmation and fast-clock architecture.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Dict, List

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import stil_pin_trace as spt  # noqa: E402


PIN_ROLES = {
    "clk_i": "SOC_FAST_CLOCK_10NS (omitted in transition STIL; free-running/OCC fast clock)",
    "jtag_tck_i": "SOC_DEBUG_JTAG_CLOCK_100NS (distinct from BSCAN tck_p; omitted in transition STIL)",
    "ref_clk_i": "SOC_REF_CLOCK_INPUT",
    "rst_ni": "SOC_ASYNC_RESET_N",
    "jtag_trst_ni": "SOC_DEBUG_JTAG_TRST_N",
    "jtag_tms_i": "SOC_DEBUG_JTAG_TMS",
    "jtag_tdi_i": "SOC_DEBUG_JTAG_TDI",
    "jtag_tdo_o": "SOC_DEBUG_JTAG_TDO (distinct from BSCAN tdo_p; omitted in transition STIL)",
    "uart_rx_i": "SOC_UART_RX",
    "uart_tx_o": "SOC_UART_TX (omitted in transition STIL)",
    "fetch_en_i": "SOC_CORE_FETCH_EN",
    "status_o": "SOC_STATUS_OUT (omitted in transition STIL)",
    "unused0_i": "DFT_SCAN_EN (scan_en)",
    "unused1_i": "DFT_EDT_UPDATE (edt_update)",
    "unused2_i": "DFT_TEST_CLOCK (ScanMasterClock, input_time_gen_1 20ns-30ns pulse)",
    "unused3_i": "DFT_EDT_CH1_SCAN_IN (paired with unused4_o, ScanLength=102)",
    "unused4_i": "DFT_EDT_CH2_SCAN_IN (paired with unused5_o, ScanLength=102)",
    "unused5_i": "DFT_EDT_CH3_SCAN_IN (paired with unused6_o, ScanLength=102)",
    "unused4_o": "DFT_EDT_CH1_SCAN_OUT (primary P0 compare pin, output_time_gen_0 @ 10ns)",
    "unused5_o": "DFT_EDT_CH2_SCAN_OUT (output_time_gen_0 @ 10ns)",
    "unused6_o": "DFT_EDT_CH3_SCAN_OUT (output_time_gen_0 @ 10ns)",
    "tms_p": "BSCAN_IJTAG_TAP_TMS",
    "trst_p": "BSCAN_IJTAG_TAP_TRST",
    "tdi_p": "BSCAN_IJTAG_TAP_TDI",
    "tck_p": "BSCAN_IJTAG_TAP_TCK (distinct from jtag_tck_i, input_time_gen_1 20ns-30ns pulse)",
    "tdo_p": "BSCAN_IJTAG_TAP_TDO (distinct from jtag_tdo_o, output_time_gen_1 @ 29ns)",
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_stil_signal_names(stil_path: Path) -> Dict[str, str]:
    txt = spt.strip_comments_preserve_lines(stil_path.read_text(encoding="utf-8"))
    blk, _, _ = spt.extract_block(txt, r"\bSignals\s*\{", "Signals")
    return dict(re.findall(r'"([^"]+)"\s+(In|Out|InOut)\s*;', blk))


def main() -> int:
    ap = argparse.ArgumentParser(description="Build DFT-008 V93000 offline preparation bundle")
    ap.add_argument("--pkg-root", type=Path, default=Path(__file__).resolve().parents[3])
    ap.add_argument("--out-dir", type=Path, required=True)
    args = ap.parse_args()

    B = args.pkg_root.resolve()
    out_dir = args.out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    stil_3 = B / "xiazai/dft_examples_pr/DFT工程/DFT-002/croc_chip_stuck.stil"
    stil_64 = B / "xiazai/dft_examples_pr/DFT工程/证据/regression_2018/dft93k_02/run/5.generate_atpg_patterns/patterns/croc_chip_stuck.stil"
    stil_full_stuck = B / "xiazai/dft_examples_pr/Croc_第二轮_20261217/regression_2018/1.croc_soc_mbist_edt_flat/5.generate_atpg_patterns/patterns/croc_chip_stuck.stil"
    stil_full_trans = B / "xiazai/dft_examples_pr/Croc_第二轮_20261217/regression_2018/1.croc_soc_mbist_edt_flat/5.generate_atpg_patterns/patterns/croc_chip_transition.stil"
    vg_main = B / "xiazai/dft_examples_pr/Croc_第二轮_20261217/regression_2018/1.croc_soc_mbist_edt_flat/tsdb_outdir/dft_inserted_designs/croc_chip_gate.dft_inserted_design/croc_chip.vg"

    # Strictly validate 3-pat and 64-pat stuck-at STIL via stil_pin_trace
    _, rep_3 = spt.parse_and_expand(stil_3, "unused4_o")
    assert spt.check_profile(rep_3, "stuck_3", verify_sha256=True) is None
    _, rep_64 = spt.parse_and_expand(stil_64, "unused4_o")
    assert spt.check_profile(rep_64, "stuck_64", verify_sha256=True) is None

    # Parse pin lists & signal groups directly from stuck-at and transition STIL
    raw_s3 = stil_3.read_text(encoding="utf-8")
    txt_s3 = spt.strip_comments_preserve_lines(raw_s3)
    stuck_sigs = spt.parse_signals(txt_s3, raw_s3)
    stuck_groups, _ = spt.parse_signal_groups(txt_s3, raw_s3, stuck_sigs)
    trans_sigs = parse_stil_signal_names(stil_full_trans)

    assert len(stuck_sigs) == 63 and len(trans_sigs) == 53
    omitted_in_trans = sorted(set(stuck_sigs) - set(trans_sigs))
    assert omitted_in_trans == sorted([
        "clk_i", "jtag_tck_i", "jtag_tdo_o", "uart_tx_o", "status_o",
        "unused0_o", "unused1_o", "unused2_o", "unused3_o", "unused7_o",
    ])

    pin_rows: List[Dict] = []
    for idx, (pname, pdir) in enumerate(stuck_sigs.items()):
        if pdir == "In":
            tg = "input_time_gen_1" if pname in stuck_groups["input_time_gen_1"] else "input_time_gen_0"
            wf = spt.EXPECTED_WAVEFORMS[tg]
        elif pdir == "Out":
            tg = "output_time_gen_1" if pname in stuck_groups["output_time_gen_1"] else "output_time_gen_0"
            wf = spt.EXPECTED_WAVEFORMS[tg]
        else:
            tg = "_bidi_"
            wf = spt.EXPECTED_WAVEFORMS["_bidi_"]

        if pname in PIN_ROLES:
            role = PIN_ROLES[pname]
        elif pname.startswith("gpio"):
            role = "SOC_GPIO_BIDI (output_pad_disable=1 during ATPG; tester drives 0/1 in capture, X in shift)"
        else:
            role = "SOC_EXTERNAL_OUTPUT (omitted in transition STIL)"

        pin_rows.append({
            "pin_index_stuck": idx,
            "pin_name": pname,
            "direction": pdir,
            "in_stuck_stil": "yes",
            "in_transition_stil": "yes" if pname in trans_sigs else "no_omitted",
            "stuck_time_group": tg,
            "stuck_waveform_40ns": wf,
            "role": role,
            "site_tester_channel": "TBD_BY_SITE_ENGINEER",
            "site_levels_vih_vil_voh_vol": "TBD_BY_SITE_ENGINEER",
        })

    # Write frozen_pin_manifest.csv & .json
    pin_csv = out_dir / "frozen_pin_manifest.csv"
    with pin_csv.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(pin_rows[0].keys()))
        w.writeheader()
        w.writerows(pin_rows)
    (out_dir / "frozen_pin_manifest.json").write_text(
        json.dumps({"pin_count_stuck": 63, "pin_count_transition": 53, "omitted_in_transition": omitted_in_trans, "pins": pin_rows}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    # Write waveform_and_clock_spec.json
    wf_spec = {
        "v93000_offline_compile_status": "NOT_RUN_PENDING_SITE_SMARTEST8",
        "hardware_validated": False,
        "stuck_at_nominal_timing": {
            "waveform_table": spt.EXPECTED_TSET,
            "period_ns": spt.EXPECTED_PERIOD_NS,
            "waveforms": spt.EXPECTED_WAVEFORMS,
            "symbol_semantics": {
                "0/1": "drive low/high (or return-to-zero pulse 20ns..30ns for input_time_gen_1)",
                "H/L": "active compare high/low at 10ns (output_time_gen_0 & _bidi_) or 29ns (output_time_gen_1 tdo_p)",
                "X": "masked (no compare; tester driver tri-stated Z on _bidi_)",
                "T": "unresolved tri-state/floating check (must NOT be treated as H/L; exits rc=3 in comparator)",
                "Z": "high-impedance drive/tri-state (encoded separately as Z_highz)",
            },
            "caution": "Nominal STIL relative event times are NOT hardware voltage levels or PCB/loadboard delay budgets.",
        },
        "transition_fast_clock_gate": {
            "ready_for_93k_conversion": False,
            "blockers": [
                "clk_i (10 ns) and jtag_tck_i (100 ns) are omitted from transition STIL and require explicit V93000 free-running/synchronized clock-source architecture (cannot simply share a single 40 ns digital period).",
                "jtag_tck_i (SoC debug JTAG) MUST NOT be conflated with tck_p (BSCAN/IJTAG TAP); jtag_tdo_o MUST NOT be conflated with tdo_p.",
                "DFT-006 CLOSED (2026-12-18): 3 single-pulse patterns (1240, 3117, 4388) on jtag_tck_i Edge#2 (+315 ns) are confirmed intentional in Tessent PatDB (pat1240/3117/4388.ascii) and 4735/4735 .0.vec post-shift bijection; do NOT add a 2nd pulse.",
            ],
        },
    }
    (out_dir / "waveform_and_clock_spec.json").write_text(json.dumps(wf_spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Write sample_manifest.json
    sample_manifest = {
        "v93000_offline_compile_status": "NOT_RUN_PENDING_SITE_SMARTEST8",
        "silicon_available": False,
        "mainline_gate_netlist": {"path": str(vg_main), "sha256": sha256_file(vg_main)},
        "recommended_bringup_order": ["stuck_3", "stuck_64"],
        "samples": {
            "stuck_3": {
                "role": "Stage-1 minimal STIL format & single-pin (unused4_o) bringup sample (NOT dual-domain OCC signoff)",
                "stil_path": str(stil_3),
                "stil_sha256": rep_3["input_sha256"],
                "counts": rep_3["counts"],
                "anchors_unused4_o": rep_3["anchors"],
                "gate_replay_evidence": {"source": "dft93k_01/replay.log", "questa_errors": 0, "occ_slow_captures": [3, 0], "outer_rc": 1, "note": "2nd clock domain absent in 0..2 slice; rc=1 preserved honestly"},
                "dft005_source_refs": {
                    "single": "work/DFT-005/run_20261218/src_stuck_3_single.csv",
                    "all_po": "work/DFT-005/run_20261218/src_stuck_3_all_po.csv",
                    "po_gpio_clocks": "work/DFT-005/run_20261218/src_stuck_3_po_gpio_clocks.csv",
                },
            },
            "stuck_64": {
                "role": "Stage-2 dual-domain OCC regression sample (0..63 + 37 chain tests)",
                "stil_path": str(stil_64),
                "stil_sha256": rep_64["input_sha256"],
                "counts": rep_64["counts"],
                "anchors_unused4_o": rep_64["anchors"],
                "gate_replay_evidence": {"source": "dft93k_02/serial.log", "questa_errors": 0, "occ_slow_captures": [62, 2], "serial_rc": 0, "marker": "OCC_MONITOR_PASSED"},
                "dft005_source_refs": {
                    "single": "work/DFT-005/run_20261218/src_stuck_64_single.csv",
                    "all_po": "work/DFT-005/run_20261218/src_stuck_64_all_po.csv",
                },
            },
            "stuck_full": {
                "role": "Full 2nd-round stuck-at baseline (do NOT truncate to fabricate smaller slices)",
                "stil_path": str(stil_full_stuck),
                "stil_sha256": sha256_file(stil_full_stuck),
                "data_patterns": 1289,
                "tester_cycles": 138341,
            },
        },
        "four_layer_acceptance_matrix": {
            "layer1_functional_and_dft_simulation": "PASSED_ON_MAINLINE_EVIDENCE (12 main transcripts + 4 ATPG sets + 64-pat serial OCC_MONITOR_PASSED; 3-pat dual-domain rc=1 preserved)",
            "layer2_static_timing_and_physical_signoff": "OPEN_NOT_CONVERGED (clk_i -576.31ns pre-layout 500k wireload; 37 in / 40 out board budget gaps; ECO +1741 bufs awaiting fault re-grade)",
            "layer3_v93000_conversion_and_smartest8_offline_compile": "NOT_STARTED_PENDING_SITE_TOOLS (offline source refs & cycle_compare.py ready; awaiting SmarTest 8 version, converter, pin/level spec)",
            "layer4_hardware_poweron_and_silicon_test": "NOT_APPLICABLE_NO_SILICON (no physical chip/wafer or hardware authorization)",
        },
    }
    (out_dir / "sample_manifest.json").write_text(json.dumps(sample_manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Write site_intake_checklist.md
    checklist = """# Advantest V93000 / SmarTest 8 离线接入交接清单（DFT-008 预备包）

> **重要声明**：本预备包仅含源端锁定向量清单、引脚/波形规范与离线逐拍比对接口。**尚未执行 SmarTest 8 转换与离线编译，无实体芯片，严禁将本包内的 STIL 相对时刻当作硬件上电电平或板级时序预算。**

## 1. 四层独立验收当前状态

| 验收层 | 当前状态 | 依据 / 缺口 |
|---|---|---|
| 1. 功能与 DFT 门级仿真 | **已有主线证据通过** | 12 份主流程 transcript 零错；64 条固定样本 `serial.rc=0`（`OCC_MONITOR_PASSED`，慢捕获 62/2）；3 条样本保留 `replay.rc=1`（3/0） |
| 2. 静态时序与物理签核 | **未收敛（OPEN）** | 综合主时钟 `-576.31 ns`（典型库+500k 线负载）；缺 37 输入 / 40 输出板级预算；ECO 候选（+1,741 缓冲）待 Linux 故障重评 |
| 3. 93K 向量转换与 SmarTest 8 离线编译 | **未运行（待现场资源）** | 源端 3 条 / 64 条参考表及 `cycle_compare.py` 已就绪；缺授权 SmarTest 8 环境与转换器导出表 |
| 4. 真实硬件与硅片测试 | **未开展（无实体芯片）** | 无对应版次硅片/负载板，且无硬件上电授权 |

## 2. 需现场 V93000 工程师确认的输入项（全项待填，未臆造）

1. **SmarTest 8 环境与许可**：站点 SmarTest 8 精确版本、可用 STIL 导入/转换工具及许可模块、支持的 STIL 1.0 语法子集（是否原生支持 `Macro "scan_edt_grp1"` + `Shift` + `\\rN C` 重复写法 + `_bidi_` 双向切换）。
2. **引脚与板卡映射**：数字板卡型号，为 `frozen_pin_manifest.csv` 中 63 根引脚（先 3 条/64 条固定故障）填入 `site_tester_channel`（禁止混淆 `jtag_tck_i` 与 `tck_p`、`jtag_tdo_o` 与 `tdo_p`）。
3. **安全电平与上电序列**：器件供电轨、安全 `VIH/VIL/VOH/VOL/VT` 限值、复位顺序、是否允许先用回环板核对波形（回环通过仅证机台输出波形，不代表 Croc 硅片通过）。
4. **负载板延时预算**：32 根 `gpio0_io..31_io` 与 8 根常规外部输出的实际板级延时预算（供 DFT-007 `board_io_budget_template.tcl` 回填）。

## 3. 拿到 SmarTest 8 转换输出后的两步离线验收流

1. **Stage 1（3 条固定故障最小样本，`stuck_3`，4,428 拍）**：
   - 输入：`xiazai/dft_examples_pr/DFT工程/DFT-002/croc_chip_stuck.stil`（SHA-256 `c224be17...64524`）。
   - 用现场转换器转换并编译，保存转换命令、站点版本、告警与构建日志。
   - 将转换器导出的可读向量/展开表转为 `rle_target_csv` 或 `canonical_csv`（标记 `data_origin="target_converter_export"`），运行：
     `python -B -X utf8 repo/1.croc_soc_mbist_edt_flat/checks/cycle_compare.py compare --source-csv work/DFT-005/run_20261218/src_stuck_3_single.csv --source-meta work/DFT-005/run_20261218/src_stuck_3_single.meta.json --target-csv <target.csv> --target-meta <target.meta.json> --json-out <out.json>`
   - 先核 `unused4_o`（首比 `cycle0=204 L @ 10ns`，末比 `cycle0=4412 H @ 10ns`，末次卸载 `4326..4427`），通过后再核 `all_po`（12 引脚）和 `po_gpio_clocks`（49 引脚），要求 `diffs=0`、`unresolved=0`。
2. **Stage 2（64 条双域回归样本，`stuck_64`，10,772 拍）**：
   - 输入：`dft93k_02/run/5.generate_atpg_patterns/patterns/croc_chip_stuck.stil`（SHA-256 `33ec1dba...a02c7f`）。
   - 同流程转换、编译并逐拍对比 `src_stuck_64_single.csv` 与 `src_stuck_64_all_po.csv`（首比 `cycle0=204 L`，末比 `cycle0=10756 L`，末次卸载 `10670..10771`）。
3. **过渡故障准入门槛（暂缓转换）**：
   - DFT-006 三处单沿（`1240/3117/4388`）已由 Tessent PatDB 证实为原生设计意图（已关闭，勿补脉冲）；剩余准入前提为明确 93K 上 `clk_i`（10 ns）与 `jtag_tck_i`（100 ns）两路快时钟的发生与同步机制，方可推进过渡向量离线编译。
"""
    (out_dir / "site_intake_checklist.md").write_text(checklist, encoding="utf-8")

    # Write bundle SHA-256 index
    bundle_files = sorted(p for p in out_dir.iterdir() if p.is_file() and p.name != "BUNDLE_SHA256.txt")
    lines = [f"{sha256_file(p)}  {p.name}" for p in bundle_files]
    (out_dir / "BUNDLE_SHA256.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"DFT-008 PREP BUNDLE READY (OFFLINE PRE-CONVERSION ONLY): {len(bundle_files)} files in {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
