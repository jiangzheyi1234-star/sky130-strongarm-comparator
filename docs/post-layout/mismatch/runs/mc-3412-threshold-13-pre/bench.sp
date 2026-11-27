SKY130 StrongARM characterization mc-3412-threshold-13-pre
.option scale=1e-6 reltol=1e-5 abstol=1e-13 vntol=1e-8 seed=3412
.lib "../../../../.tools/sky130-comparator.lib.spice" tt_mm
.include "../../netlist/strongarm.sp"
.temp 27
VSUP vdd 0 1.8
VINP inp 0 0.950380859375
VINN inn 0 0.949619140625
VCLK clk 0 PULSE(0 1.8 5n 100p 100p 8n 20n)
Xcmp inp inn clk outp outn vdd 0 strongarm win=3.8 wtail=2.15 wdelta=0
CLOADP outp 0 20f
CLOADN outn 0 20f
.tran 20p 46n 0 20p
.control
set wr_singlescale
set wr_vecnames
set numdgt=15
run
wrdata trace.dat v(clk) v(outp) v(outn) v(xcmp.dinp) v(xcmp.dinn) i(vsup)
quit
.endc
.end
