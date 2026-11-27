SKY130 StrongARM characterization binding-3432-pre--10
.option scale=1e-6 reltol=1e-5 abstol=1e-13 vntol=1e-8 seed=3432
.lib "../../../../.tools/sky130-comparator.lib.spice" tt_mm
.include "../../netlist/strongarm.sp"
.temp 27
VSUP vdd 0 1.8
VINP inp 0 0.945
VINN inn 0 0.955
VCLK clk 0 PULSE(0 1.8 5n 100p 100p 8n 20n)
Xcmp inp inn clk outp outn vdd 0 strongarm win=6.4 wtail=1.72 wdelta=0
CLOADP outp 0 20f
CLOADN outn 0 20f
.tran 20p 46n 0 20p
.control
op
echo PROBE_xinp
showmod m.xcmp.xinp.msky130_fd_pr__nfet_01v8 : vth0 toxe voff u0
echo PROBE_xinn
showmod m.xcmp.xinn.msky130_fd_pr__nfet_01v8 : vth0 toxe voff u0
echo PROBE_xtail
showmod m.xcmp.xtail.msky130_fd_pr__nfet_01v8 : vth0 toxe voff u0
echo PROBE_xnl
showmod m.xcmp.xnl.msky130_fd_pr__nfet_01v8 : vth0 toxe voff u0
echo PROBE_xnr
showmod m.xcmp.xnr.msky130_fd_pr__nfet_01v8 : vth0 toxe voff u0
echo PROBE_xpl
showmod m.xcmp.xpl.msky130_fd_pr__pfet_01v8 : vth0 toxe voff u0
echo PROBE_xpr
showmod m.xcmp.xpr.msky130_fd_pr__pfet_01v8 : vth0 toxe voff u0
echo PROBE_xrip
showmod m.xcmp.xrip.msky130_fd_pr__pfet_01v8 : vth0 toxe voff u0
echo PROBE_xrin
showmod m.xcmp.xrin.msky130_fd_pr__pfet_01v8 : vth0 toxe voff u0
echo PROBE_xrop
showmod m.xcmp.xrop.msky130_fd_pr__pfet_01v8 : vth0 toxe voff u0
echo PROBE_xron
showmod m.xcmp.xron.msky130_fd_pr__pfet_01v8 : vth0 toxe voff u0
quit
.endc
.end
