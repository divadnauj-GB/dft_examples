# Croc Example 3 (`3.croc_soc-mbist-tk_lbist_hier`) — Hierarchical DFT Synthesis Fix & End-to-End Verification

This report documents the synthesis fix, `T3-1` DRC prevention, top-level synthesis workaround, and full Core + Top verification of `3.croc_soc-mbist-tk_lbist_hier` (hierarchical MBIST + Hybrid TK/LBIST + Graybox + Retargeting, IHP SG13G2).

---

## 1. Fixes Applied

1. **Core Synthesis (`croc_soc/3.synthesize_rtl/to_dc_synthesis.tcl`)**:
   - Fixed `jtag_tck_i` clock period (`10.0 ns -> 100.0 ns`) and declared asynchronous clock group between `clk_i` (`10.0 ns`) and `jtag_tck_i` (`100.0 ns`).
   - Switched to hierarchical `set_wire_load_mode enclosed` and 2-stage synthesis (Stage 1 standard `compile` on Tessent persistent blocks; Stage 2 `compile_ultra -no_autoungroup -no_boundary_optimization` on functional core).
   - Added `set_app_var compile_enable_constant_propagation_with_no_boundary_opt false` to prevent Design Compiler from constant-propagating `tielo` into `croc_soc_rtl2_tessent_occ_1/tessent_persistent_cell_scan_in_buf.A`, which otherwise triggers a `T3-1` DRC failure during Step 4 scan insertion.
   - Moved `report_qor`, `report_area`, and `report_timing` before `remove_design RM_IHPSG13_1P_256x64_c2_bm_bist`.
   - **Result**: All 10 timing path groups achieved **`TNS = 0.00 ns`** (`clk_i` 100 MHz `Slack = 0.00 ns`, `0` violating paths).
2. **Top-Level Instrument Synthesis Workaround (`top/2.insert_edt_occ/run_synthesis_direct.sh` & `run_top02_verify.do`)**:
   - On systems where Tessent's background synthesis manager hangs waiting on `dc_shell`, running `run_synthesis_direct.sh` exports `PDK_ROOT_SYN`, runs `synthesis_outdir/synthesis.script` and `file_copy.script` directly in the foreground, and assembles `croc_chip_top.vg` (`0` unmapped cells).

---

## 2. Full Hierarchical Flow Verification Results

### 2.1 Core (`croc_soc/`, Steps 01–08)
| Step | Result |
|---|---|
| `1.insert_mbist` | `3/3` sims PASS |
| `2.insert_htklb_occ` | `3/3` sims PASS |
| `3.synthesize_rtl` | **`TNS = 0.00 ns` across all 10 groups (`clk_i` 100 MHz MET)**, `0` unmapped |
| `4.insert_testpoint_xbound_scan` | `500` TPIs + X-bounding + scan (`int_mode` `10` chains, `ext_mode` `2` chains), `0` DRC errors |
| `5.lbist_fault_simulation` | `1,024` LBIST patterns fault-simulated cleanly |
| `6.lbist_patterns_generation` | `4/4` LBIST/MBIST sims PASS |
| `7.generate_atpg_patterns` | Graybox generated; Ext/Int Stuck & Transition ATPG + all `6.run_sims` PASS (`0 errors`) |
| `8.generate_ccm_patterns` | `183` chain-check/CCM patterns (`TC 95.63%`), sim PASS |

### 2.2 Top (`top/`, Steps 01–05)
| Step | Result |
|---|---|
| `1.insert_bscan` | `2/2` BSCAN/IJTAG sims PASS |
| `2.insert_edt_occ` | Synthesized (`0` unmapped), IJTAG verification PASS |
| `3.insert_scan` | `20` top-level scan chains inserted cleanly |
| `4.generate_atpg_patterns` | Top Stuck / CCM / Transition ATPG + `4/4` Questa sims PASS (`0 errors`) |
| `5.retarget_atpg_patterns` | Core Stuck & Transition patterns retargeted to top pins (`4/4` par/ser Questa sims `0 errors`) + `run_dft_instr_signoff` **`pass 6 fail 0`** |
