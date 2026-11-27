# Distributed R/C extraction requires Magic 8.3.597 or later.
proc extract_rc {} {
    locking disable
    crashbackups stop
    drc off
    load strongarm
    select top cell
    extract do capacitance
    extract do coupling
    extresist threshold 0
    extresist mindelay 0
    extresist minres 0
    extresist prune 0
    extresist simplify off
    extresist extout on
    extract do resistance
    extract all
    ext2spice lvs
    ext2spice subcircuit top on
    ext2spice cthresh 0
    ext2spice extresist on
    # Keep explicit diffusion area and perimeter parameters in the R/C netlist.
    ext2spice -o strongarm.pex.spice
}

if {[catch {extract_rc} error_text]} {
    puts stderr $error_text
    exit 1
}
quit -noprompt
