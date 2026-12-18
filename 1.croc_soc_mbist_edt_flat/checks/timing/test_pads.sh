#!/usr/bin/env bash
# Positive and negative checks for the same observer used on the full netlist.
set -euo pipefail
src=$(cd -- "$(dirname -- "$0")" && pwd)
work=$(mktemp -d "$PWD/test_pads.XXXXXXXX")
cd "$work"
vlib work
sed -n '1i\`timescale 1ns/1ps
/^module gpio_watch;/,$p' "$src/monitor_occ.sv" | sed 's/croc_chip_croc_chip_`KIND`_v_ctl.croc_chip_inst.sri_ctrl_output_pad_disable/stim.kill_pad/g' > watch.sv
cat > gpio_pins.svh <<'EOF'
assign oe = stim.oe;
assign drv = stim.drv;
EOF
cat > stim.sv <<'EOF'
`timescale 1ns/1ps
module stim;
    logic kill_pad;
    logic [31:0] drv, oe;
    initial begin
        kill_pad=1; drv='0; oe='0; #2;
        if ($test$plusargs("conflict")) oe[31]=1;
        if ($test$plusargs("unknown")) oe[0]=1'bx;
        if ($test$plusargs("hi_z")) begin drv='z; oe='1; kill_pad=0; end
        if ($test$plusargs("disabled")) begin drv='z; oe[12]=1; end
        #2; $finish;
    end
endmodule
EOF
vlog -sv stim.sv watch.sv
for kind in clean hi_z conflict unknown disabled; do
    vsim -c stim gpio_watch "+$kind" -l "$kind.log" -do 'run -all'
    case $kind in
        clean|hi_z) expected='0 unknown=0 bad_disable=0' ;;
        conflict) expected='1 unknown=0 bad_disable=1' ;;
        unknown) expected='0 unknown=1 bad_disable=1' ;;
        disabled) expected='0 unknown=0 bad_disable=1' ;;
    esac
    grep -q "PAD_RESULT .*driven=ffffffff conflict=$expected" "$kind.log"
    echo "PASS $kind"
done
