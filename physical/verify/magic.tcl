# Run from an artifact directory containing the flat strongarm.mag cell.
proc run_physical {} {
    locking disable
    crashbackups stop
    load strongarm
    select top cell

    drc on
    drc style drc(full)
    drc check
    drc catchup
    set count [drc list count total]
    if {![string is integer -strict $count]} {
        error "Cannot read Magic DRC count: $count"
    }
    set fp [open drc.rpt w]
    puts $fp "Tool: Magic DRC"
    puts $fp "Top: strongarm"
    puts $fp "Style: [drc list style]"
    puts $fp "Violations: $count"
    if {$count > 0} {
        # Inspect the entire selected cell, including its boundary.
        box size 10000um 10000um
        puts $fp [drc listall why]
    }
    close $fp

    if {$count == 0} {
        gds labels on
        gds write strongarm.gds
    }
    extract all
    ext2spice lvs
    ext2spice subcircuit top on
    ext2spice -o layout.lvs.spice
}

if {[catch {run_physical} error_text]} {
    puts stderr $error_text
    exit 1
}
quit -noprompt
