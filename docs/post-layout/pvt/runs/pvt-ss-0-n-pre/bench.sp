SKY130 StrongARM characterization pvt-ss-0-n-pre
.option scale=1e-6 reltol=1e-5 abstol=1e-13 vntol=1e-8
.lib "../../../../.tools/sky130-comparator.lib.spice" ss
.include "../../netlist/strongarm.sp"
.temp -40
VSUP vdd 0 1.62
VINP inp 0 0.945
VINN inn 0 0.955
VCLK clk 0 PULSE(0 1.62 5n 100p 100p 8n 20n)
Xcmp inp inn clk outp outn vdd 0 strongarm win=6.4 wtail=1.72 wdelta=0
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
