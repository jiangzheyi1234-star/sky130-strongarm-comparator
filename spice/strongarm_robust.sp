* SKY130 1.8 V clocked differential StrongARM comparator, robust sizing for lower input mismatch.
* Numeric dimensions are in um. The simulation deck sets .option scale=1e-6.
* CLK low precharges DINP, DINN, OUTN and OUTP; CLK high evaluates.
* For INP > INN the DINP branch discharges first, pulling OUTN low.
* The opposite branch keeps OUTP high, so sign(OUTP-OUTN) is the decision.
* The outputs are dynamic, valid in the evaluate phase after regeneration.

.subckt strongarm inp inn clk outp outn vdd vss params: win=5.3 wdelta=0 lin=0.22
+ wtail=1.95 ltail=0.15 wnreg=1.1 lnreg=0.15 wpreg=0.42 lpreg=0.15
+ wreset=0.42 lreset=0.15

* Input pair. WDELTA is the total deliberately imposed width difference.
* The average width stays WIN; an equal pair uses WDELTA=0.
XINP dinp inp tail vss sky130_fd_pr__nfet_01v8 w={win+wdelta/2} l={lin}
XINN dinn inn tail vss sky130_fd_pr__nfet_01v8 w={win-wdelta/2} l={lin}
XTAIL tail clk vss vss sky130_fd_pr__nfet_01v8 w={wtail} l={ltail}

* Regeneration. Both NMOS and PMOS gates connect to the opposite output.
XNL outn outp dinp vss sky130_fd_pr__nfet_01v8 w={wnreg} l={lnreg}
XNR outp outn dinn vss sky130_fd_pr__nfet_01v8 w={wnreg} l={lnreg}
XPL outn outp vdd vdd sky130_fd_pr__pfet_01v8 w={wpreg} l={lpreg}
XPR outp outn vdd vdd sky130_fd_pr__pfet_01v8 w={wpreg} l={lpreg}

* Four symmetric PMOS precharge switches remove history from both node pairs.
XRIP dinp clk vdd vdd sky130_fd_pr__pfet_01v8 w={wreset} l={lreset}
XRIN dinn clk vdd vdd sky130_fd_pr__pfet_01v8 w={wreset} l={lreset}
XROP outp clk vdd vdd sky130_fd_pr__pfet_01v8 w={wreset} l={lreset}
XRON outn clk vdd vdd sky130_fd_pr__pfet_01v8 w={wreset} l={lreset}

.ends strongarm
