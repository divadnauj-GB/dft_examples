# Croc Example 1 fail-closed board/tester I/O budget constraint template (DFT-007).
# NOT sourced by default flows. Do NOT fill placeholder zeros without real PCB/loadboard specs.
# Source ONLY after tessent_create_functional_clocks + croc_test_clocks.tcl and after
# defining all required CROC_BOARD_* Tcl variables from measured/approved hardware budgets.

proc croc_require_board_var {varname} {
    if {![uplevel 1 [list info exists $varname]]} {
        error "CROC_BOARD_BUDGET_MISSING: required board timing variable '$varname' is not set (refusing to assume 0 ns)"
    }
    set val [uplevel 1 [list set $varname]]
    if {![string is double -strict $val]} {
        error "CROC_BOARD_BUDGET_INVALID: '$varname' must be numeric (ns), got '$val'"
    }
    return $val
}

# Required variables (all in ns, scaled by $time_unit_multiplier):
#   CROC_BOARD_GPIO_IN_MAX,  CROC_BOARD_GPIO_IN_MIN
#   CROC_BOARD_GPIO_OUT_MAX, CROC_BOARD_GPIO_OUT_MIN
#   CROC_BOARD_OUT8_MAX,     CROC_BOARD_OUT8_MIN      (jtag_tdo_o, status_o, uart_tx_o, unused0..3_o, unused7_o)
#   CROC_BOARD_FUNC_IN_MAX,  CROC_BOARD_FUNC_IN_MIN   (ref_clk_i, uart_rx_i, fetch_en_i)
#   CROC_BOARD_JTAG_IN_MAX,  CROC_BOARD_JTAG_IN_MIN   (jtag_tms_i, jtag_tdi_i)
#   CROC_BOARD_JTAG_OUT_MAX, CROC_BOARD_JTAG_OUT_MIN  (jtag_tdo_o)

set _gpio_in_max  [expr {[croc_require_board_var CROC_BOARD_GPIO_IN_MAX]  * $time_unit_multiplier}]
set _gpio_in_min  [expr {[croc_require_board_var CROC_BOARD_GPIO_IN_MIN]  * $time_unit_multiplier}]
set _gpio_out_max [expr {[croc_require_board_var CROC_BOARD_GPIO_OUT_MAX] * $time_unit_multiplier}]
set _gpio_out_min [expr {[croc_require_board_var CROC_BOARD_GPIO_OUT_MIN] * $time_unit_multiplier}]
set _out8_max     [expr {[croc_require_board_var CROC_BOARD_OUT8_MAX]     * $time_unit_multiplier}]
set _out8_min     [expr {[croc_require_board_var CROC_BOARD_OUT8_MIN]     * $time_unit_multiplier}]
set _fin_max      [expr {[croc_require_board_var CROC_BOARD_FUNC_IN_MAX]  * $time_unit_multiplier}]
set _fin_min      [expr {[croc_require_board_var CROC_BOARD_FUNC_IN_MIN]  * $time_unit_multiplier}]
set _jin_max      [expr {[croc_require_board_var CROC_BOARD_JTAG_IN_MAX]  * $time_unit_multiplier}]
set _jin_min      [expr {[croc_require_board_var CROC_BOARD_JTAG_IN_MIN]  * $time_unit_multiplier}]
set _jout_max     [expr {[croc_require_board_var CROC_BOARD_JTAG_OUT_MAX] * $time_unit_multiplier}]
set _jout_min     [expr {[croc_require_board_var CROC_BOARD_JTAG_OUT_MIN] * $time_unit_multiplier}]

set _gpio_ports [get_ports gpio*_io]
if {[sizeof_collection $_gpio_ports] != 32} {
    error "CROC_BOARD_BUDGET_FAIL: expected 32 gpio*_io ports"
}
set _out7_clk_i [get_ports {status_o uart_tx_o unused0_o unused1_o unused2_o unused3_o unused7_o}]
set _in_clk_i   [get_ports {ref_clk_i uart_rx_i fetch_en_i}]
set _in_jtag    [get_ports {jtag_tms_i jtag_tdi_i}]
set _out_jtag   [get_ports {jtag_tdo_o}]

set_input_delay  -clock clk_i      -max $_gpio_in_max  $_gpio_ports
set_input_delay  -clock clk_i      -min $_gpio_in_min  $_gpio_ports
set_output_delay -clock clk_i      -max $_gpio_out_max $_gpio_ports
set_output_delay -clock clk_i      -min $_gpio_out_min $_gpio_ports

set_input_delay  -clock clk_i      -max $_fin_max      $_in_clk_i
set_input_delay  -clock clk_i      -min $_fin_min      $_in_clk_i
set_output_delay -clock clk_i      -max $_out8_max     $_out7_clk_i
set_output_delay -clock clk_i      -min $_out8_min     $_out7_clk_i

set_input_delay  -clock jtag_tck_i -max $_jin_max      $_in_jtag
set_input_delay  -clock jtag_tck_i -min $_jin_min      $_in_jtag
set_output_delay -clock jtag_tck_i -max $_jout_max     $_out_jtag
set_output_delay -clock jtag_tck_i -min $_jout_min     $_out_jtag

puts "CROC_BOARD_IO_BUDGET_APPLIED (32 GPIO + 8 outputs + 5 non-GPIO inputs)"
