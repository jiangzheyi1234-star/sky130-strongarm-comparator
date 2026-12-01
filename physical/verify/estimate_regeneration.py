#!/usr/bin/env python3
"""Compare a frozen-state StrongARM regeneration estimate to archived transients."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import gzip
import math
from pathlib import Path
import shutil
import subprocess

from run_physical import DESIGNS, ROOT, file_digest, ngspice_size, read_external_trace, spice_statements
from characterize import Case, Trace, crossing, measure, read_trace, relative_to_run, simulate, value_at, write_json


PHYSICAL = ROOT / "docs/physical-evidence"
POST_LAYOUT = ROOT / "docs/post-layout"
LOAD_FF = 20.0
AC_HZ = 100e6
DIN_HIGH = 0.90
DIN_LOW = 0.75


@dataclass(frozen=True)
class Evidence:
    label: str
    corner: str
    vdd_v: float
    temp_c: int
    evidence_root: Path
    trace_url: str
    netlist: Path


EVIDENCE = (
    Evidence("tt-pre", "tt", 1.80, 27, PHYSICAL, "runs/tt-p-pre/trace.dat", PHYSICAL / "netlist/strongarm.sp"),
    Evidence("tt-post", "tt", 1.80, 27, PHYSICAL, "runs/tt-p-post/trace.dat", PHYSICAL / "strongarm.pex.spice"),
    Evidence("ss-pre", "ss", 1.62, 85, POST_LAYOUT, "pvt/runs/pvt-ss-2-p-pre/trace.dat.gz", PHYSICAL / "netlist/strongarm.sp"),
    Evidence("ss-post", "ss", 1.62, 85, POST_LAYOUT, "pvt/runs/pvt-ss-2-p-post/trace.dat.gz", PHYSICAL / "strongarm.pex.spice"),
    Evidence("ss-balanced", "ss", 1.62, 85, POST_LAYOUT, "previous/pvt/runs/pvt-ss-2-p-post/trace.dat.gz",
             PHYSICAL / "initial/strongarm.pex.spice"),
)


def verify_archive(path: Path, archive: Path) -> None:
    name = path.relative_to(archive).as_posix()
    checksums = [expected for line in (archive / "SHA256SUMS").read_text(encoding="ascii").splitlines()
                 for expected, reference in (line.split("  ", 1),) if reference == name]
    if len(checksums) != 1 or file_digest(path) != checksums[0]:
        raise ValueError(f"archived input checksum mismatch: {path}")


def explicit_load(netlist: Path) -> dict:
    same_family = {"outp": 0.0, "outn": 0.0}
    mutual = 0.0
    for statement in spice_statements(netlist.read_text(encoding="ascii")):
        if not statement.lower().startswith("c"):
            continue
        _, node_p, node_n, value = statement.split()
        nodes = {node.split(".", 1)[0].lower() for node in (node_p, node_n)}
        if len(nodes) != 2:
            continue
        cap_ff = ngspice_size(value) * 1e15
        if nodes == same_family.keys():
            mutual += cap_ff
        else:
            for output in nodes & same_family.keys():
                same_family[output] += cap_ff
    equivalent = LOAD_FF + sum(same_family.values()) / 2 + 2 * mutual
    return {"outp_other_ff": same_family["outp"], "outn_other_ff": same_family["outn"],
            "outp_outn_ff": mutual, "differential_explicit_ff": equivalent}


def run_ac(deck: str, name: str, headers: tuple[str, ...], simulator: Path, directory: Path) -> tuple[list[float], str]:
    source = directory / f"{name}.sp"
    source.write_text(deck, encoding="ascii", newline="\n")
    completed = subprocess.run([str(simulator), "-b", source.name], cwd=directory, capture_output=True, timeout=60)
    log = directory / f"{name}.log"
    log.write_bytes(completed.stdout + completed.stderr)
    result = directory / f"{name}.dat"
    if completed.returncode or not result.is_file():
        raise ValueError(f"admittance simulation failed; inspect {log}")
    names, payload = result.read_text(encoding="ascii").splitlines()
    frequency, *parameters = map(float, payload.split())
    if (tuple(names.split()) != ("frequency", *headers) or len(headers) != len(parameters)
            or frequency != AC_HZ or not all(math.isfinite(value) and value > 0 for value in parameters)):
        raise ValueError(f"invalid bias response: {result}")
    return parameters, log.read_text(encoding="ascii", errors="replace")


def simulate_bias(case: Evidence, model: Path, simulator: Path, directory: Path) -> tuple[float, float]:
    """Linearize at a fixed output common-mode while exciting a 1 V differential AC phasor."""
    deck = f"""StrongARM frozen output differential admittance
.option scale=1e-6 reltol=1e-5 abstol=1e-13 vntol=1e-8
.lib "{relative_to_run(model, directory)}" {case.corner}
.include "{relative_to_run(case.netlist, directory)}"
.temp {case.temp_c}
VSUP vdd 0 {case.vdd_v:g}
VINP inp 0 0.95
VINN inn 0 0.95
VCLK clk 0 {case.vdd_v:g}
VCP outp 0 DC {case.vdd_v / 2:g} AC 0.5 0
VCN outn 0 DC {case.vdd_v / 2:g} AC 0.5 180
CLOADP outp 0 {LOAD_FF:g}f
CLOADN outn 0 {LOAD_FF:g}f
Xcmp inp inn clk outp outn vdd 0 strongarm
.control
set wr_singlescale
set wr_vecnames
set numdgt=15
ac lin 1 {AC_HZ:g} {AC_HZ:g}
let yd = i(vcp) - i(vcn)
let gd = real(yd)
let cd = real(-imag(yd)/(2*PI*frequency))
wrdata admittance.dat gd cd
quit
.endc
.end
"""
    (conductance_s, capacitance_f), _ = run_ac(deck, "admittance", ("gd", "cd"), simulator, directory)
    return conductance_s, capacitance_f


def read_archived_trace(case: Evidence, directory: Path) -> tuple[Trace, str]:
    source = case.evidence_root / case.trace_url
    verify_archive(source, case.evidence_root)
    path = source
    if path.suffix == ".gz":
        path = directory / "archived-transient.dat"
        path.write_bytes(gzip.decompress(source.read_bytes()))
    with path.open(encoding="ascii") as stream:
        header = stream.readline().split()
    trace = read_external_trace(path) if len(header) == 5 else read_trace(path)
    return trace, file_digest(source)


def measure_growth(case: Evidence, trace: Trace) -> dict:
    full = measure(Case(case.label, corner=case.corner, vdd_v=case.vdd_v, temp_c=case.temp_c, dvin_mv=10), trace)
    if full["outcome"] != "PASS":
        raise ValueError(f"archived transient did not pass at {case.label}")
    clk = full["clock_cross_ns"] * 1e-9
    limit = full["sample_ns"] * 1e-9
    difference = [outp - outn for outp, outn in zip(trace.outp, trace.outn)]
    low = crossing(trace.time_s, difference, 0.1 * case.vdd_v, clk, limit, rising=True)
    high = crossing(trace.time_s, difference, 0.3 * case.vdd_v, low if low is not None else clk, limit, rising=True)
    if low is None or high is None or high <= low:
        raise ValueError(f"missing differential rise window: {case.label}")
    common = [(outp + outn) / 2 for outp, outn in zip(trace.outp, trace.outn)]
    return {"measured_interval_ps": (high - low) * 1e12, "full_delay_ps": full["delay_ps"],
            "energy_fj": full["energy_fj"], "start_common_mode_v": value_at(trace.time_s, common, low),
            "stop_common_mode_v": value_at(trace.time_s, common, high)}


def simulate_din_bias(case: Evidence, model: Path, simulator: Path, directory: Path, *, common: bool) -> tuple[float, float, float]:
    """Expose the internal DIN ports in a scratch copy of the intact schematic."""
    schematic = case.netlist.read_text(encoding="ascii")
    if schematic.count("vdd vss params:") != 1:
        raise ValueError(f"cannot expose DIN ports in {case.netlist}")
    schematic = schematic.replace("vdd vss params:", "vdd vss dinp dinn params:")
    amplitude, phase = (1, 0) if common else (0.5, 180)
    probe_name = "din-common" if common else "din-differential"
    probe_current = "(i(vdp)+i(vdn))/2" if common else "i(vdp)-i(vdn)"
    midpoint = (DIN_HIGH + DIN_LOW) / 2 * case.vdd_v
    deck = f"""StrongARM frozen DIN charge and current
.option scale=1e-6 reltol=1e-5 abstol=1e-13 vntol=1e-8
.lib "{relative_to_run(model, directory)}" {case.corner}
.temp {case.temp_c}
VSUP vdd 0 {case.vdd_v:g}
VINP inp 0 0.955
VINN inn 0 0.945
VCLK clk 0 {case.vdd_v:g}
VOP outp 0 {case.vdd_v:g}
VON outn 0 {case.vdd_v:g}
VDP dinp 0 DC {midpoint:g} AC {amplitude} 0
VDN dinn 0 DC {midpoint:g} AC {amplitude} {phase}
Xcmp inp inn clk outp outn vdd 0 dinp dinn strongarm
{schematic}
.control
set wr_singlescale
set wr_vecnames
set numdgt=15
op
let iavg = -(i(vdp)+i(vdn))/2
let idelta = i(vdn)-i(vdp)
print iavg idelta
ac lin 1 {AC_HZ:g} {AC_HZ:g}
let yd = {probe_current}
let cd = real(-imag(yd)/(2*PI*frequency))
wrdata {probe_name}.dat cd
quit
.endc
.end
"""
    (capacitance_f,), log = run_ac(deck, probe_name, ("cd",), simulator, directory)
    currents = {key.strip(): float(value) for line in log.splitlines() for key, _, value in (line.partition("="),)
                if key.strip() in {"iavg", "idelta"}}
    current_cm, current_diff = (currents.get(key, math.nan) for key in ("iavg", "idelta"))
    if not all(math.isfinite(value) and value > 0 for value in (current_cm, current_diff)):
        raise ValueError(f"bad DIN discharge currents in {directory / (probe_name + '.log')}")
    return current_cm, current_diff, capacitance_f


def measure_discharge(vdd_v: float, trace: Trace) -> dict:
    clock = crossing(trace.time_s, trace.clk, 0.9 * vdd_v, 24e-9, 26e-9, rising=True)
    if clock is None:
        raise ValueError("missing clock trigger for early discharge")
    common = [(inp + inn) / 2 for inp, inn in zip(trace.dinp, trace.dinn)]
    start = crossing(trace.time_s, common, DIN_HIGH * vdd_v, clock, clock + 1e-9, rising=False)
    stop = crossing(trace.time_s, common, DIN_LOW * vdd_v, start if start is not None else clock, clock + 1e-9, rising=False)
    if start is None or stop is None or stop <= start:
        raise ValueError("missing early DIN common-mode window")
    difference = [inn - inp for inp, inn in zip(trace.dinp, trace.dinn)]
    diff_increase = value_at(trace.time_s, difference, stop) - value_at(trace.time_s, difference, start)
    output_diff = value_at(trace.time_s, trace.outp, stop) - value_at(trace.time_s, trace.outn, stop)
    return {"interval_ps": (stop - start) * 1e12, "din_differential_increase_mv": diff_increase * 1e3,
            "output_difference_at_stop_mv": output_diff * 1e3}


def early_discharge(case: Evidence, trace: Trace, model: Path, simulator: Path, directory: Path) -> dict:
    icm, idiff, ccm = simulate_din_bias(case, model, simulator, directory, common=True)
    icm_other, idiff_other, cdiff = simulate_din_bias(case, model, simulator, directory, common=False)
    if not (math.isclose(icm, icm_other, rel_tol=1e-10) and math.isclose(idiff, idiff_other, rel_tol=1e-10)):
        raise ValueError(f"inconsistent DC bias between two DIN probes: {case.label}")
    duration = ccm * (DIN_HIGH - DIN_LOW) * case.vdd_v / icm
    expected_diff = idiff * duration / cdiff

    fine = directory / "fine-transient"
    snapshot = fine / "netlist/strongarm.sp"
    snapshot.parent.mkdir(parents=True)
    shutil.copyfile(case.netlist, snapshot)
    design = DESIGNS["refined"]
    fine_case = Case("din-discharge", corner=case.corner, vdd_v=case.vdd_v, temp_c=case.temp_c, dvin_mv=10,
                     step_ps=1, win_um=design.win_um, wtail_um=design.wtail_um)
    rerun = simulate(fine_case, simulator, model, fine)
    rerun_trace = fine / rerun["trace_url"]
    measured = measure_discharge(case.vdd_v, read_trace(rerun_trace))
    return {"case": case.label, "icm_ua": icm * 1e6, "idiff_ua": idiff * 1e6, "ccm_ff": ccm * 1e15,
            "cdiff_ff": cdiff * 1e15, "estimated_interval_ps": duration * 1e12,
            "estimated_din_growth_mv": expected_diff * 1e3, "archived_transient": measure_discharge(case.vdd_v, trace),
            "fine_transient": measured, "fine_trace_sha256": file_digest(rerun_trace),
            "interval_residual_ps": duration * 1e12 - measured["interval_ps"],
            "din_residual_mv": expected_diff * 1e3 - measured["din_differential_increase_mv"]}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ngspice", type=Path, required=True)
    parser.add_argument("--models", type=Path, default=ROOT / ".tools/sky130-comparator.lib.spice")
    parser.add_argument("--out", type=Path, required=True, help="new directory for decks and results")
    args = parser.parse_args()
    simulator, model, output = (path.resolve() for path in (args.ngspice, args.models, args.out))
    if not simulator.is_file() or not model.is_file():
        parser.error("ngspice executable and model library must exist")
    output.mkdir(parents=True, exist_ok=False)
    rows = []
    early = []
    for case in EVIDENCE:
        netlist_archive = PHYSICAL / "initial" if case.label == "ss-balanced" else PHYSICAL
        verify_archive(case.netlist, netlist_archive)
        directory = output / case.label
        directory.mkdir()
        gdelta, cdelta = simulate_bias(case, model, simulator, directory)
        trace, trace_hash = read_archived_trace(case, directory)
        measurement = measure_growth(case, trace)
        if case.label.endswith("-pre"):
            if not trace.dinp or not trace.dinn:
                raise ValueError(f"archived front simulation is missing DIN probes: {case.label}")
            early.append(early_discharge(case, trace, model, simulator, directory))
        estimate = math.log(3.0) * cdelta / gdelta * 1e12
        rows.append({"case": case.label, "corner": case.corner, "vdd_v": case.vdd_v, "temp_c": case.temp_c,
                     "load": explicit_load(case.netlist), "gdelta_us": gdelta * 1e6, "cdelta_ff": cdelta * 1e15,
                     "tau_ps": cdelta / gdelta * 1e12, "interval_estimate_ps": estimate, **measurement,
                     "residual_ps": estimate - measurement["measured_interval_ps"],
                     "residual_pct": (estimate / measurement["measured_interval_ps"] - 1) * 100,
                     "netlist": case.netlist.relative_to(ROOT).as_posix(), "netlist_sha256": file_digest(case.netlist),
                     "trace": (case.evidence_root / case.trace_url).relative_to(ROOT).as_posix(), "trace_sha256": trace_hash})
    write_json(output / "regeneration.json", {"model_sha256": file_digest(model), "ac_hz": AC_HZ,
                                               "cases": rows, "early_discharge": early})
    print(f"Verified {len(rows)} regeneration and {len(early)} early discharge comparisons: {output / 'regeneration.json'}")


if __name__ == "__main__":
    main()
