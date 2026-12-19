# Croc Example 2 (`2.croc_soc_mbist_tk_lbist_flat`) — Flow Fixes, Full LBIST Signoff, Hybrid Top-up & Transition ATPG

This report documents the fixes and extensions validated on `2.croc_soc_mbist_tk_lbist_flat` (`croc_chip`, MBIST + Hybrid TK/LBIST, IHP SG13G2).

---

## 1. Fixes Applied

1. **Synthesis (`03.synthesis/run_tessent_synth.tcl`)**:
   - Replaced legacy `500k` top-mode WLM + single `compile` with official hierarchical `set_wire_load_mode enclosed`, verified async CDC clock group (`clk_i` vs `jtag_tck_i`), 2-stage synthesis (Stage 1 standard `compile` on Tessent preserved DFT subdesigns + nested `*tessent*synchronizer*` modules to prevent unmapped `SEQGEN`/`GTECH_NOT` cells; Stage 2 `compile_ultra -no_autoungroup -no_boundary_optimization` on functional SoC), and moved QoR/area/timing reports **before** `remove_design RM_IHPSG13_1P_256x64_c2_bm_bist`.
   - Timing result (`clk_i` 20 ns): WNS improved from **`-827.32 ns` to `-4.89 ns`** (169x reduction), TNS improved from **`-16,160,000 ns` to `-12,307 ns`** (1,313x reduction).
2. **Stuck-at ATPG (`06.atpg_generation/run_stuck`)**:
   - Fixed invalid `import_scan_mode lbist_mode` -> `import_scan_mode edt_mode`.
   - Moved full STIL and parallel Verilog `write_patterns` **before** `set_pattern_filtering -sample_per_type 2` so the exported STIL contains all `826` patterns instead of a 2-pattern sample.

---

## 2. Full End-to-End 01–08 Regression Results

| Step | Script / Scope | Verified Result |
|---|---|---|
| `01` MBIST + BSCAN | `01.mbist_insertion/run_insert_bscan_mbist` | `4/4` IJTAG/MBIST/BSCAN sims PASS |
| `02` Hybrid TK/LBIST + OCC | `02.dft_insertion/run_dft_insertion` | `4/4` sims PASS |
| `03` DC Synthesis | `03.synthesis/run_tessent_synth.tcl` | `0` unmapped cells, WNS `-4.89 ns` (was `-827.32 ns`) |
| `04` TPI Insertion | `04.tpi_insertion/run_tpi_insertion` | `500` TPIs inserted (projected LBIST FC `66.32% -> 90.73%`) |
| `05` Scan Insertion | `05.scan_insertion/run_scan_insertion` | `10` scan chains, `6,315` scan cells |
| `06` Standalone Stuck ATPG | `06.atpg_generation/run_stuck` | `826` patterns, `TC 92.06% / FC 79.94%`, Questa par/ser `0 errors` |
| `07` LBIST Fault Simulation | `07.lbist_fsim/run_fsim` | `1,024` pseudo-random patterns, `TC 89.91% / FC 78.23%` |
| `08` BIST Retargeting | `08.bist_retargeting/run_retargeting` | **`pass 5 fail 0`** including full `1,024`-pattern + warmup + diag `LogicBist_croc_chip` (`0 miscompares / 19,398 compares`) |

---

## 3. New Extensions Added

### 3.1 Hybrid LBIST + EDT Top-up Stuck-at ATPG (`06.atpg_generation/run_topup_stuck`)
Loads the Step 07 LBIST fault file (`croc_chip_lbist_stuck.faults.gz`) with `read_faults ... -retain` so EDT ATPG only generates deterministic patterns for faults missed by the 1,024-pattern on-chip LBIST run.

| Mode | External Patterns | External Cycles | Test Coverage (TC) | Fault Coverage (FC) | Questa Par / Ser |
|---|---:|---:|---:|---:|---|
| Standalone EDT Stuck (`run_stuck`) | `826` | `565,500` | `92.06%` | `79.94%` | `0` / `0` errors |
| **Hybrid LBIST + EDT Top-up (`run_topup_stuck`)** | **`219` (-73.5%)** | **`157,574` (-72.1%)** | **`95.94%`** | **`82.68%`** | **`0` / `0` errors** |

### 3.2 At-Speed Transition ATPG with TPI (`06.atpg_generation/run_transition`)
Uses `import_scan_mode edt_mode -fast_capture_mode on`, `set_fault_type transition -no_shift_launch`, `set_external_capture_options -pll_cycles 12 [lindex [get_timeplate_list] 0]`, and enables `control_test_point_en=1` and `observe_test_point_en=1`.

| Variant | Patterns | Cycles | Uncollapsed TC / FC | Collapsed TC / FC | Questa Par / Ser |
|---|---:|---:|---:|---:|---|
| Transition without TPI enabled | `3,161` | — | `83.80%` / `70.50%` | — | `0` / `0` errors |
| **Transition with TPI enabled (`run_transition`)** | **`1,247` (-60.6%)** | **`861,993`** | **`85.18%` / `71.70%`** | **`89.36%` / `74.63%`** | **`0` / `0` errors** |
