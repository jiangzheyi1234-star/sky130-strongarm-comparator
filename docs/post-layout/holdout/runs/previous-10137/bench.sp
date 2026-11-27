SKY130 StrongARM characterization previous-10137-negative
.option scale=1e-6 reltol=1e-5 abstol=1e-13 vntol=1e-8 seed=10137
.lib "../../../../.tools/sky130-comparator.lib.spice" tt_mm
.include "../../netlist/previous/strongarm.aligned.pex.spice"
.temp 27
VSUP vdd 0 1.8
VINP inp 0 0.945
VINN inn 0 0.955
VCLK clk 0 PULSE(0 1.8 5n 100p 100p 8n 20n)
Xcmp inp inn clk outp outn vdd 0 strongarm
CLOADP outp 0 20f
CLOADN outn 0 20f
.tran 20p 46n 0 20p
.control
set wr_singlescale
set wr_vecnames
set numdgt=15
alter vinp DC=0.945
alter vinn DC=0.955
run
wrdata negative.dat v(clk) v(outp) v(outn) i(vsup)
destroy $curplot
alter vinp DC=0.955
alter vinn DC=0.945
run
wrdata positive.dat v(clk) v(outp) v(outn) i(vsup)
destroy $curplot
quit
.endc
.end
