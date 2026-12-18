# Croc Example 1 (`1.croc_soc_mbist_edt_flat`) — DFT Flow, Timing, SDF Simulation & Coverage Audit

This document summarizes the engineering verification, timing root-cause analysis and fixes, SDF timing-annotated gate simulation study, and coverage/warning audit performed on `1.croc_soc_mbist_edt_flat` (`croc_chip`, IHP SG13G2).

Tool versions used for verification: Tessent 2025.4, Synopsys Design Compiler X-2025.06-SP3, PrimeTime X-2025.06, Formality X-2025.06, and QuestaSim 2024.2.

---

## 1. Timing Root-Cause Analysis & Synthesis / Post-Scan Recovery

### 1.1 Root Causes of the Legacy `-576.31 ns` Violation

Quantitative decomposition on the baseline synthesized netlist identified four compounding causes:

1. **`500k` top-mode wire-load model (WLM) distortion (97.4% of `-576.31 ns`)**:
   - The 79 top-level IO pads (`sg13g2_IOPad*`) contribute `1,137,600 um²` (52.3% of total cell area `2,173,336 um²`), pushing `croc_chip` over the `1,270,080 um²` threshold of `sg13g2`'s `4_metls_routing` table into `wire_load("500k")`.
   - Under `wire_load("500k")` (`capacitance=0.0027 pF`, `resistance=0.076 kOhm`, `fanout_length(1)=141.4`), even a fanout-1 local net gets `C = 0.382 pF > default_max_capacitance (0.300 pF)` and `R = 10.75 kOhm` (~4.1 ns wire RC per hop). With `default_wire_load_mode: "top"`, plain `compile` inserted `17,740` buffers/inverters trying to fix impossible max-cap violations.
2. **Missing asynchronous CDC clock group (`clk_i` vs `jtag_tck_i`)**:
   - RTL inspection (`croc/rtl/riscv-dbg/dmi_cdc.sv`) and DC cross-domain path verification confirmed **0 non-CDC paths** across all 375 crossings (`175` `clk_i -> jtag_tck_i`, `200` `jtag_tck_i -> clk_i`); every crossing goes through `i_dmi_cdc` or `occ`.
   - Declaring `set_clock_groups -asynchronous -name croc_func_jtag_async -group [get_clocks clk_i] -group [get_clocks jtag_tck_i]` in `checks/timing/croc_test_clocks.tcl` removes the false 10 ns cross-domain capture (`-96.97 ns` -> `+48+ ns` MET).
3. **Plain `compile` vs `compile_ultra`**:
   - Even at `Zero` WLM (pure cell-delay floor), the legacy `compile` netlist had `clk_i = 11.81 ns` (`-1.93 ns`, 84.7 MHz).
   - `3.synthesize_rtl/to_dc_synthesis.tcl` now uses official hierarchical `set_wire_load_mode enclosed` and a **2-stage synthesis flow**:
     - **Stage 1**: Standard `compile` on `tessent_get_preserve_instances icl_extract` (keeping `compile_seqmap_enable_output_inversion true` for SG13G2 async-SET flip-flops while avoiding `compile_ultra` sequential polarity inversions inside IJTAG/BSCAN/OCC segments that otherwise trigger Tessent `T3-1..T3-4` DRC errors), followed by `set_dont_touch $preserve_instances true`.
     - **Stage 2**: `compile_ultra -no_autoungroup -no_boundary_optimization` on the functional SoC with `set_svf croc_chip.svf`.
4. **Post-scan drive degradation & `scan_en` high fanout**:
   - Step 4 replaces 2x/4x functional FFs with 1x `sg13g2_sdfrbpq_1` scan FFs and leaves `scan_en` (`5,831` loads) unbuffered. `checks/timing/postscan_opt.tcl` links `RM_IHPSG13_1P_256x64_c2_bm_bist.db`, protects all `tessent_persistent_cell*` and all sequential cells, balances `scan_en`, and runs incremental combinational optimization.

### 1.2 Before vs After Quantitative Results

| Metric | Legacy Baseline (`compile` + `500k top`) | Updated 2-Stage Flow + `postscan_opt.tcl` |
|---|---:|---:|
| Pre-scan combinational / Buf-Inv area | `710,547` / `345,044 um²` | `340,853` (**-52.0%**) / `80,084 um²` (**-76.8%**) |
| Pre-scan `clk_i` (10 ns, `enclosed` WLM) | `-576.31 ns` (`encl`: `-14.87 ns`) | **`+0.0101 ns` (`9.84 ns`, MET, 0 violations)** |
| Post-scan func `clk_i` (`scan_en=0`, `Zero` floor + SRAM `.db`) | `-1.93 ns` (`11.81 ns`, 84.7 MHz) | **`+2.16 ns` (`7.64 ns`, ~130 MHz, 0 violations)** |
| Post-scan func `clk_i` (`scan_en=0`, `enclosed` + SRAM `.db`, `typ`) | `-576.31 ns` (`585.99 ns`) | `15.40 ns` (`-5.62 ns`, ~64.9 MHz, **38x faster**) |
| Post-scan func `clk_i` (`slow_1p08V_125C`, `enclosed` + SRAM `.db`) | n/a | `21.57 ns` (`-11.95 ns`, ~46.4 MHz) |
| Post-scan hold (`fast_1p32V_m40C`, `enclosed` + SRAM `.db`) | n/a | **0 hold violations across all clock groups** |
| `jtag_tck_i` (100 ns, `typ` / `slow`, `enclosed`) | `-96.97 ns` | **`+48.38 ns` / `+47.60 ns` (MET all corners)** |
| DFT `shift` / `slow` / `scan_en` (`enclosed`) | `-85.64` / `-548.32` / `-1902.85 ns` | `-11.05` / `-19.05` / `-19.05 ns` (0 hold viol) |
| Formality (`gate` vs `postscan_opt`) | `7,184` pass / `0` fail / `4` unread | **`7,071` pass / `0` fail / `4` unread (`CROC_EQ 1`)** |
| `checks/check_hartinfo.sh` | `0x00212380` PASS | **`0x00212380` (`HARTINFO_PASS`, rc=0)** |
| Step 6 MBIST / IJTAG / BSCAN (4 gate sims) | `4 pass / 0 fail` | **`4 pass / 0 fail`** |
| Step 5 Stuck-at ATPG (TC / FC / patterns / AU) | `97.19%` / `83.83%` / `1,289` / `9,295` | **`97.52%` / `93.09%` (+9.26%) / `1,270` / `7,707`** |
| Step 5 Transition ATPG (TC / FC / patterns / AU) | `93.43%` / `87.44%` / `4,735` / `16,933` | **`94.69%` / `94.00%` (+6.56%) / `4,579` / `13,221`** |
| Step 5 Questa 4-sim (`stuck/trans x serial/parallel`) | `ALL PASSED`, 0 errors | **`SIM_CHECK: ALL PASSED`, 0 errors** |

> **Physical signoff boundary**: All timing numbers above are pre-layout wire-load / cell-delay evaluations. Final physical timing signoff requires backend P&R, unified CTS, SPEF parasitic extraction, real board I/O delay budgets (`checks/timing/board_io_budget_template.tcl`), and multi-corner STA.

---

## 2. SDF / `specify` Timing-Annotated Gate Simulation Study

Running Questa without `+nospecify` on pre-layout SDFs revealed two concrete mechanisms explaining why pre-CTS gate simulations require `+nospecify`:

1. **Unbuffered pre-CTS clock skew (`22.3535 ns`)**:
   - Under `set_propagated_clock` (even at `Zero` WLM), `occ_clk_i_inst/tessent_persistent_cell_clock_out_mux` (`sg13g2_mux2_2`) directly drives `5,167` clock pins (`soc_clk_i`), incurring `22.3535 ns` single-cell delay (`43.01 ns` arrival vs `20.35 ns` for `edt_clock` = `22.66 ns` skew across a `40 ns` STIL cycle). This causes immediate shift-chain desynchronization at `8,210 ns` (`chain_pattern 0`).
   - Adding a balanced pre-CTS buffer tree on `soc_clk_i`, `soc_jtag_tck_i`, and `scan_en` (Formality verified `7,184` pass / `0` fail) reduced zero-WLM SDF mismatches by **77.2%** (`stuck`: `4,365 -> 997`) and **90.3%** (`transition`: `7,645 -> 745`), passing the first 4 chain tests cleanly up to `24,690 ns` where residual ~`0.6 ns` inter-clock-tree skew remains until physical unified CTS.
2. **SG13G2 `SETUPHOLD` SDF annotation compatibility**:
   - DC `write_sdf -version 2.1` emits separate `(SETUP ...)` and `(HOLD ...)` entries while `sg13g2_stdcell.v` declares combined `$setuphold(...)`. `checks/timing/merge_sdf_setuphold.py` merges matching pairs (`36,368` `SETUPHOLD` entries) so Questa executes real runtime `$setuphold` checks (`4,505` stuck / `4,071` transition checks observed in pre-CTS trial).

---

## 3. Audit of Non-Fatal Warnings, Unread Points, and Coverage Tail

- **Formality `4 unread` DFFs**: Verified via `report_matched_points -status unread` and gate netlist ports to be unconnected top-level DFT ports: `tap_main_inst.{extest_pulse, extest_train}` (unused IEEE 1149.6 AC-JTAG outputs) and `tdr_sri_ctrl_inst.{all_test, edt_mode}` (unconnected outputs). Zero functional or ECO impact.
- **`D5` (`418` non-scan elements) & `D6` (`4` uncontrollable latches)**: **0 functional flip-flops missed scan insertion.** All `418` `D5` elements are DFT infrastructure (`199` TLA including `86` BSCAN and `100` chain-end `ts_0_lockup_latchn`, `98` INIT-X in `edt_c1`, and `120` TIE/INIT registers in TAP/OCC/TDR/SIB/ICG). All `4` `D6` latches are OCC internal ICG latches (`cgc_SHIFT_REG_CLK` and `cgc_fast_clock` on both OCCs), expected in fast-capture mode.
- **`UART_RXFF` Transition AU (`2,278` baseline)**: Stuck-at AU in `UART_RXFF` is **0** (all `736` FFs are in scan chains). 100% (`2,278/2,278`) of transition AUs lie in the combinational write-enable/decode/mux cone because `apb_uart.sv` updates `iRXFIFOD` in `RXIDLE` and pulses `iRXFIFOWrite` one cycle later in `RXSAVE`, making simultaneous launch/write structurally impossible in 2-cycle LOC.
- **`FN4` (`6,548` baseline / `6,332` updated)**: Standard-cell `notifier` registers in `sg13g2_stdcell.v` for `$setuphold` X-propagation; documented rather than globally waived.
- **Transition single-pulse patterns (`1240`, `3117`, `4388`)**: Independently verified via `checks/audit_transition_pulses.py`, `.0.vec` post-shift OCC bit extraction (`4,735/4,735` exact bijection), and Tessent PatDB ASCII dump to be intentional single-edge `jtag_tck_i` captures (`+315.000 ns`).

---

## 4. Verification & Utility Scripts Added under `checks/`

- `checks/stil_pin_trace.py` & `checks/test_stil_pin_trace.py`: Cycle-accurate Tessent STIL pin expander & structural tail validator (27/27 negative & combined tests).
- `checks/cycle_compare.py` & `checks/test_cycle_compare.py`: Cycle-by-cycle source vs ATE target comparator (including RLE expansion and mismatch localization).
- `checks/audit_transition_pulses.py`: Independent transition OCC pulse & `.0.vec` post-shift cross-checker.
- `checks/build_v93k_prep_bundle.py`: Offline V93000 / SmarTest 8 intake bundle generator.
- `checks/timing/audit_timing_eco.py`, `board_io_budget_template.tcl`, `eco_regrade.sh`, `postscan_opt.tcl`, `merge_sdf_setuphold.py`: Timing/ECO audit, board budget template, post-scan timing recovery, and SDF `SETUPHOLD` merger.
