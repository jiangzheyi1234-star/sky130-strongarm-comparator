StrongARM nominal +/-10 mV independent ngspice measurements
.option scale=1e-6 reltol=1e-5 abstol=1e-13 vntol=1e-8
.lib "../../.tools/sky130-comparator.lib.spice" tt
.include "../../spice/strongarm.sp"
.temp 27
VSUP vdd 0 1.8
VINP inp 0 0.955
VINN inn 0 0.945
VCLK clk 0 PULSE(0 1.8 5n 100p 100p 8n 20n)
Xcmp inp inn clk outp outn vdd 0 strongarm win=4 wtail=4.5 wdelta=0
CLOADP outp 0 20f
CLOADN outn 0 20f
.tran 20p 46n 0 20p
.control
set numdgt=15
run
meas tran native_delay TRIG v(clk) VAL=0.9 TD=25n RISE=1 TARG v(outn) VAL=0.9 TD=25n FALL=1
let pwr = -v(vdd)*i(vsup)
meas tran native_energy INTEG pwr FROM=25.05n TO=45.05n
let pwr_cumulative = integ(pwr)
meas tran trap_begin FIND pwr_cumulative AT=25.05n
meas tran trap_end FIND pwr_cumulative AT=45.05n
let trap_energy = trap_end - trap_begin
print native_delay native_energy trap_energy
quit
.endc
.end
