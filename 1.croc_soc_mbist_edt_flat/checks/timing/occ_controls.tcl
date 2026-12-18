# Only apply to a specific ATPG view. Check all STIL annotations first.
proc croc_occ_controls {ex mode} {
    switch $mode {
        shift - fast {set kind transition; set fast 1}
        stuck_shift - slow {set kind stuck; set fast 0}
        default {error "CROC_CONSTRAINT_FAIL: no OCC recipe for $mode"}
    }
    set fp [open $ex/5.generate_atpg_patterns/patterns/croc_chip_${kind}.stil r]
    set data [read $fp]
    close $fp
    foreach occ {clk_i clk2} {
        set inst croc_chip_rtl2_tessent_occ_${occ}_inst
        foreach {reg val} [list test_mode 1 inject_tck 0 fast_capture_mode $fast] {
            set pat [format {\m%s\.%s\s*=\s*([^\s*]+)} $inst $reg]
            set hits [regexp -all -inline $pat $data]
            if {[llength $hits] != 2 || [lindex $hits 1] ne $val} {
                error "CROC_CONSTRAINT_FAIL: expected one $kind STIL assignment $inst.$reg=$val, got $hits"
            }
            set pin [get_pins -quiet $inst/ijtag_control/${reg}_reg/Q]
            if {[sizeof_collection $pin] != 1} {error "CROC_CONSTRAINT_FAIL: missing $inst.$reg"}
            set_case_analysis $val $pin
            puts "CROC_OCC $kind $inst.$reg=$val"
        }
    }
}
