# Run using tclsh. Stub only the EDA queries and test STIL parsing independently.
source [file join [file dirname [info script]] occ_controls.tcl]
proc get_pins {quiet pin} {return $pin}
proc sizeof_collection {pin} {return $::matches}
proc set_case_analysis {value pin} {lappend ::seen [list $value $pin]}
if {$argc != 1 || [file exists [lindex $argv 0]]} {error "Supply a new scratch directory"}
set base [lindex $argv 0]
set dir [file join $base 5.generate_atpg_patterns patterns]
file mkdir $dir
foreach mode {stuck_shift slow shift fast} {
    set isfast [expr {$mode eq "shift" || $mode eq "fast"}]
    set kind [expr {$isfast ? "transition" : "stuck"}]
    set path [file join $dir croc_chip_${kind}.stil]
    set body {}
    foreach occ {clk_i clk2} {
        foreach {reg val} [list test_mode 1 inject_tck 0 fast_capture_mode $isfast] {
            append body "Ann {* + croc_chip_rtl2_tessent_occ_${occ}_inst.$reg = $val *}\n"
        }
    }
    foreach test {valid duplicate absent invert missing_pin multiple_pins} {
        set matches 1
        set text $body
        switch $test {
            duplicate {append text $body}
            absent {set text [string map {clk2 wrong} $body]}
            invert {set text [string map {{inject_tck = 0} {inject_tck = 1}} $body]}
            missing_pin {set matches 0}
            multiple_pins {set matches 2}
        }
        set fp [open $path w]
        puts $fp $text
        close $fp
        set seen {}
        set failed [catch {croc_occ_controls $base $mode} err]
        if {$test eq "valid"} {
            if {$failed || [llength $seen] != 6} {error "valid case failed: $err"}
        } elseif {!$failed || ![string match "CROC_CONSTRAINT_FAIL:*" $err]} {
            error "guard missed: $mode $test $err"
        }
        puts "PASS $mode $test"
    }
}
