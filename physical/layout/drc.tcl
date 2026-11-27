# Run in Magic with its SKY130A startup file loaded.
# Supply a MAG input, or a GDS input for independent stream read-back.

if {[info exists ::env(STRONGARM_GDS_IN)] && [file isfile $::env(STRONGARM_GDS_IN)]} {
    gds read $::env(STRONGARM_GDS_IN)
    load strongarm
} elseif {[info exists ::env(STRONGARM_MAG)] && [file isfile $::env(STRONGARM_MAG)]} {
    load [file rootname $::env(STRONGARM_MAG)]
} else {
    puts stderr {Specify STRONGARM_MAG or STRONGARM_GDS_IN}
    exit 2
}

select top cell
drc style drc(full)
box values -10000 -10000 10000 10000
drc check
drc catchup
set violations [drc listall why]
set total [drc list count total]
puts "DRC_LAYOUT [cellname list self]"
puts "DRC_STYLE drc(full)"
puts "DRC_VIOLATIONS $total"
foreach {rule rectangles} $violations {
    puts "DRC_RULE $rule"
    puts "DRC_RECTS $rectangles"
}
if {$total == 0 && [info exists ::env(STRONGARM_GDS)]} {
    gds write $::env(STRONGARM_GDS)
}
if {$total != 0} {
    exit 1
}
quit -noprompt
