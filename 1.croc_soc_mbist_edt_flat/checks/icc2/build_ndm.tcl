# Synopsys Library Manager (lm_shell) script to build IHP SG13G2 NDM reference libraries.
# Inputs (env, optional):
#   PDK_ROOT - path to repository tech/ directory (default: ../../../tech)
#   TF_FILE  - path to sg13g2.tf (default: ./sg13g2.tf)
#   OUT_NDM  - output NDM directory (default: ./ndm)

set PDK     [expr {[info exists ::env(PDK_ROOT)] ? $::env(PDK_ROOT) : "../../../tech"}]
set TF      [expr {[info exists ::env(TF_FILE)]  ? $::env(TF_FILE)  : "./sg13g2.tf"}]
set OUT_NDM [expr {[info exists ::env(OUT_NDM)]  ? $::env(OUT_NDM)  : "./ndm"}]
file mkdir $OUT_NDM

set STD_LEF  "$PDK/ihp-sg13g2/libs.ref/sg13g2_stdcell/lef/sg13g2_stdcell.lef"
set IO_LEF   "$PDK/ihp-sg13g2/libs.ref/sg13g2_io/lef/sg13g2_io.lef"
set SRAM_LEF "$PDK/ihp-sg13g2/libs.ref/sg13g2_sram/lef/RM_IHPSG13_1P_256x64_c2_bm_bist.lef"

set STD_DB   "$PDK/synopsys/ihp-sg13g2_stdcell.db"
set IO_DB    "$PDK/synopsys/ihp-sg13g2_io.db"
set SRAM_DB  "$PDK/synopsys/RM_IHPSG13_1P_256x64_c2_bm_bist.db"

puts "=== 1. Building sg13g2_stdcell.ndm ==="
create_workspace -flow normal -technology $TF sg13g2_stdcell
read_db  $STD_DB
read_lef $STD_LEF
check_workspace -allow_missing
commit_workspace -force -output "$OUT_NDM/sg13g2_stdcell.ndm"
remove_workspace

puts "=== 2. Building sg13g2_io.ndm ==="
create_workspace -flow normal -technology $TF sg13g2_io
read_db  $IO_DB
read_lef $IO_LEF
check_workspace -allow_missing
commit_workspace -force -output "$OUT_NDM/sg13g2_io.ndm"
remove_workspace

puts "=== 3. Building sg13g2_sram.ndm ==="
create_workspace -flow normal -technology $TF sg13g2_sram
read_db  $SRAM_DB
read_lef $SRAM_LEF
check_workspace -allow_missing
commit_workspace -force -output "$OUT_NDM/sg13g2_sram.ndm"
remove_workspace

puts "ALL_NDMS_BUILT_OK"
exit
