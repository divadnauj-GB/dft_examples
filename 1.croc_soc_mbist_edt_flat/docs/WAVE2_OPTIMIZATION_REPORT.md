# Croc Example 1 (`1.croc_soc_mbist_edt_flat`) — Wave 2 Optimization & Physical CTS/SDF Study

This report documents the post-scan timing recovery (`postscan_opt_s2`), Low-Power Capture ATPG, Lightweight 100-TP TPI, ICC2 Physical CTS/Route/Hold-Fix + Real-Delay SDF simulation, and SpyGlass structural check performed on `1.croc_soc_mbist_edt_flat` (`croc_chip`, IHP SG13G2).

Tool versions: Tessent 2025.4, Synopsys Design Compiler X-2025.06-SP3, Library Manager / IC Compiler II X-2025.06, PrimeTime X-2025.06, Formality X-2025.06, SpyGlass X-2025.06, QuestaSim 2024.2.

---

## 1. Post-Scan Scan-FF Resizing (`checks/timing/postscan_opt_s2.tcl`)

Step 4 scan insertion replaces functional flip-flops with `sg13g2_sdfrbpq_1` (`1x` drive). Allowing DC incremental optimization to resize critical launch scan flip-flops (`set_size_only` on `sg13g2_sdf*`, forbidding `sg13g2_df*` and `sg13g2_sdfbbp_1`) resized `89` critical-path scan FFs from `sdfrbpq_1` to `sdfrbpq_2` without changing scan chain topology.

| Metric | `postscan_opt` (S1) | `postscan_opt_s2` (S2, +89 `sdfrbpq_2`) |
|---|---:|---:|
| `clk_i` (`typ`, `enclosed` WLM + SRAM `.db`, `scan_en=0`) | `15.40 ns` (`64.9 MHz`, TNS `-13,984 ns`) | **`12.98 ns` (`77.0 MHz`, TNS `-7,490 ns`)** |
| `clk_i` (`typ`, `Zero` floor + SRAM `.db`, `scan_en=0`) | `7.64 ns` (`130.9 MHz`) | **`7.07 ns` (`141.4 MHz`, 0 viol)** |
| `clk_i` (`slow_1p08V_125C`, `enclosed` + SRAM `.db`) | `21.57 ns` (`46.4 MHz`) | **`18.68 ns` (`53.5 MHz`)** |
| `clk_i` (`fast_1p32V_m40C`, `enclosed` + SRAM `.db`) | — | **`10.25 ns` (`97.6 MHz`, 0 hold viol)** |
| Formality (`gate` vs `s2`) | `7,071` pass / `0` fail | **`7,071` pass / `0` fail / `4` unread** |
| Stuck-at ATPG (TC / FC / patterns / cycles) | `97.52%` / `93.09%` / `1,270` / `136,403` | **`97.54%` / `93.11%` / `1,249` / `134,011`** |
| Transition ATPG (TC / FC / patterns / cycles) | `94.69%` / `94.00%` / `4,579` / `531,203` | **`94.71%` / `94.01%` / `4,398` / `509,885`** |
| Questa 4-sim / Step 6 MBIST / `hartinfo` / `audit_stil.py` | ALL PASS | **4/4 PASS, 4/4 MBIST PASS, `0x00212380`, rc=0** |

---

## 2. Low-Power Capture ATPG (`checks/experiments/run_lp_*.do`)

Note on EDT hardware constraints: Example 1 EDT does not include a `low_power_shift_controller`, so `set_power_control shift on` is unsupported and `set_atpg_fill 0` is unavailable in EDT mode. A soft `-switching_threshold_percentage` alone did not significantly lower peak WSA; enforcing a hard rejection cap (`-switching_threshold_percentage 15 -rejection_threshold_percentage 20 -wsa_peak`) reduced capture peak switching by ~50%.

| Mode | Metric | Baseline | Hard-Cap WSA 20% | Delta |
|---|---|---:|---:|---:|
| Stuck-at | Peak WSA / Mean WSA | `26.28%` / `11.58%` | **`12.64%` / `6.66%`** | **-51.9% / -42.5%** |
| Stuck-at | Peak FF Toggle | `42.44%` | **`16.06%`** | **-62.2%** |
| Stuck-at | Patterns / TC / Questa | `1,249` / `97.15%` / `0 err` | `1,214` / `97.09%` / **`0 err`** | `-0.06%` TC |
| Transition (LOC) | Peak WSA / Mean WSA | `28.89%` / `12.39%` | **`15.62%` / `7.63%`** | **-45.9% / -38.4%** |
| Transition (LOC) | Peak FF Toggle | `42.30%` | **`15.71%`** | **-62.9%** |
| Transition (LOC) | Patterns / TC / Questa | `4,398` / `89.68%` / `0 err` | `4,527` / `87.62%` / **`0 err`** | `-2.06%` TC |

---

## 3. Lightweight 100-TP TPI (`checks/experiments/run_scan_insertion_tpi100`)

Inserting 100 EDT-targeted test points (`61` control + `39` observe, `+208` gates ≈ `0.5%` cell count, excluding `*tessent*` via `add_notest_point` and binding enables to `croc_chip_rtl2_tessent_tdr_sri_ctrl_inst/int_ltest_en`):

| Metric | Baseline (0 TP) | 100-TP TPI | Delta |
|---|---:|---:|---:|
| Stuck-at Patterns / TesterCycles | `1,289` / `138,341` | **`962` / `104,163`** | **-25.4% / -24.7%** |
| Stuck-at TC / FC | `97.19%` / `83.83%` | **`97.61%` / `93.24%`** | `+0.42%` / `+9.41%` |
| Transition Patterns / TesterCycles | `4,735` / `548,641` | **`3,093` / `359,810`** | **-34.7% / -34.4%** |
| Transition TC / FC / AU | `93.43%` / `87.44%` / `16,933` | **`96.56%` / `96.07%` / `8,512`** | **`+3.13%` / `+8.63%` / -49.7% AU** |
| Questa 4-sim & `hartinfo` | ALL PASS | **4/4 ALL PASSED & `0x00212380` PASS** | — |

> **Open item**: Step 6 gate-level MBIST and post-scan STA have not yet been re-run on the 100-TP candidate netlist; it is kept under `checks/experiments/` rather than replacing mainline `4.insert_scan/run_scan_insertion`.

---

## 4. ICC2 Physical CTS + Route + Hold-Fix + Zero-Mismatch Real-Delay SDF (`checks/icc2/`)

Using `sg13g2.tf` derived from `sg13g2_tech.lef`, Library Manager built 3 `.ndm` reference libraries (`sg13g2_stdcell.ndm`, `sg13g2_io.ndm`, `sg13g2_sram.ndm`), and ICC2 ran an `1800x1800 um` floorplan (`79` IO pads, `2` SRAM macros, `45,249` stdcells), placement (`place.coarse.continue_on_missing_scandef true`), `synthesize_clock_trees`, 3-iteration detail route, and iterative hold-buffer insertion (`475` `sg13g2_dlygate4sd3_1` cells until `WHS >= 0.00 ns` on all 4 clocks).

Real-delay Questa simulation progression (NO `+nospecify`, merged `SETUPHOLD` SDF with `35,776` timing-check pairs):

| Stage | Stuck Mismatches | Trans Mismatches | `$setuphold` Warnings (Stuck / Trans) | Key Finding |
|---|---:|---:|---:|---|
| 1. Pre-CTS baseline (no clock tree) | `4,365` | `7,645` | `4,505` / `4,071` | `22.66 ns` unbuffered OCC clock skew |
| 2. DC pre-CTS clock buffer tree | `997` | `745` | — | Residual ~`0.6 ns` inter-tree skew |
| 3. ICC2 CTS + Route (before hold fix) | `646` | `418` | `646` / `407` | Real propagated CTS skew (`-0.258 ns` hold) |
| 4. ICC2 CTS + PrimeTime `write_sdf` | `597` | `401` | — | Same underlying post-CTS hold violations |
| 5. ICC2 CTS + **475 `dlygate4sd3_1` Hold-Fix** | **`0`** | **`0`** | **`0` / `0`** | **100% PASS, Formality `7,071/0`** |

> **Honest physical boundary**: The test environment does not include a foundry `.tluplus` parasitic table, so ICC2 issues `TIM-102` and computes cell + propagated CTS delays with zero interconnect RC. This proves real-delay gate simulation and hold-fixing with physical CTS topology, but does **not** substitute for post-SPEF parasitic signoff.

---

## 5. SpyGlass Gate-Level Check (`checks/spyglass/`)

Running `checks/spyglass/run_sg_net.tcl` on `croc_chip_synthesized.vg` completed with `0` fatal/read errors and verified clock propagation across `clk_i`, `jtag_tck_i`, and `tck_p`. Deep data-crossing CDC rules (`Ac_unsync01/02`) require the optional Synopsys `cdc_adv_checker` license which was not present in the test environment; cross-domain isolation (`i_dmi_cdc`) was therefore verified via RTL inspection and DC cross-domain path auditing.
