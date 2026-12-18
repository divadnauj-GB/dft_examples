# Croc example 1 only. Source after tessent_create_functional_clocks and
# before tessent_constrain_croc_chip_non_modal. Do not modify generated SDC.
# The SoC debug clock is separate from the boundary-scan TAP tck_p.
# Its period and EDT wiring come from Step 2, not board delay estimates.
set tessent_edt_channel_in_ports_list  {unused3_i unused4_i unused5_i}
set tessent_edt_channel_out_ports_list {unused4_o unused5_o unused6_o}
foreach p [concat {jtag_tck_i} $tessent_edt_channel_in_ports_list $tessent_edt_channel_out_ports_list] {
    if {[sizeof_collection [get_ports -quiet $p]] != 1} {
        error "CROC_CONSTRAINT_FAIL: expected one top-level port named $p"
    }
}
if {[sizeof_collection [get_clocks -quiet jtag_tck_i]] == 0} {
    create_clock -name jtag_tck_i -period [expr {100.0 * $time_unit_multiplier}] [get_ports jtag_tck_i]
}
if {abs([get_attribute [get_clocks jtag_tck_i] period] - 100.0 * $time_unit_multiplier) > 0.0001} {
    error "CROC_CONSTRAINT_FAIL: unexpected period for jtag_tck_i"
}

# Verified in RTL (dmi_cdc.sv) and DC (0 non-CDC paths across 375 crossings):
# clk_i (10 ns) and jtag_tck_i (100 ns) are asynchronous domains bridged by 2-phase/4-phase CDCs.
if {[sizeof_collection [get_clocks -quiet clk_i]] > 0 && [sizeof_collection [get_clocks -quiet jtag_tck_i]] > 0} {
    set_clock_groups -asynchronous -name croc_func_jtag_async \
        -group [get_clocks clk_i] \
        -group [get_clocks jtag_tck_i]
}
