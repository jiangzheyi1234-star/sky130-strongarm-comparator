#!/usr/bin/env python3
"""Replay TT seed 9129 and measure the regenerative supply branches."""

from __future__ import annotations

import argparse
from dataclasses import asdict
import json
from math import isclose
from pathlib import Path
import re
import subprocess

from energy_breakdown import phase_energy
from mismatch_campaign import align_extracted, find_ngspice, verify_archived_inputs
from run_physical import BAD_LOG, DESIGNS, file_digest, measure, read_external_trace, run_command, write_json
from characterize import Case, Trace, deck, energy


SENSED_ROLES = ("XPL", "XPR")
PORTS = ("v(clk)", "v(outp)", "v(outn)", "i(vsup)")
WIDTH_TRIALS = {"tail": {"XTAIL": 1.64}, "nmos": {"XNL": 1.04, "XNR": 1.04},
                "pmos": {"XPL": 0.44, "XPR": 0.44}}


def measured_netlist(source: Path, output: Path, *, widths: dict[str, float] | None = None,
                     sense: bool = False) -> dict[str, list[str]]:
    """Make a diagnostic copy, keeping the extracted resistors and capacitors."""
    probes = {}
    lines = []
    for line in source.read_text(encoding="ascii").splitlines():
        if not line.startswith("X"):
            lines.append(line)
            continue
        fields = line.split()
        role = fields[0]
        if widths and role in widths:
            fields = [f"w={widths[role]:g}" if field.startswith("w=") else field for field in fields]
        if sense and role in SENSED_ROLES:
            probes[role] = []
            for index in (1, 3, 4):
                node = fields[index]
                if not node.startswith("vdd."):
                    continue
                name = f"Vprobe{role.lower()}{index}"
                conductor = f"probe{role.lower()}{index}"
                lines.append(f"{name} {node} {conductor} 0")
                fields[index] = conductor
                probes[role].append(f"i(v.xcmp.{name.lower()})")
        lines.append(" ".join(fields))
    output.write_text("\n".join(lines) + "\n", encoding="ascii", newline="\n")
    return probes


def run_probe(place: Path, executable: Path, models: Path, circuit: Path, case: Case,
              probes: dict[str, list[str]]) -> dict:
    text = deck(case, models, circuit, place).split(".control")[0]
    text, count = re.subn(r"(Xcmp inp inn clk outp outn vdd 0 strongarm) win=[^\n]+", r"\1", text)
    if count != 1:
        raise ValueError("The diagnostic did not attach the extracted circuit")
    commands = [".control", "set wr_singlescale", "set wr_vecnames", "set numdgt=15",
                "run", f'wrdata trace.dat {" ".join(PORTS)}']
    if probes:
        commands.append('wrdata branches.dat ' + ' '.join(vector for pins in probes.values() for vector in pins))
    commands.extend(("quit", ".endc", ".end", ""))
    (place / "bench.sp").write_text(text + "\n".join(commands), encoding="ascii", newline="\n")
    run_command([str(executable), "-b", "-o", "simulation.log", "bench.sp"], place, "launcher.log")
    log = (place / "simulation.log").read_text(encoding="utf-8", errors="replace").lower()
    if any(message in log for message in BAD_LOG):
        raise ValueError(f"ngspice did not complete {case.run_id}")
    raw = place / "trace.dat"
    row = {**asdict(case), **measure(case, read_external_trace(raw))}
    phases = phase_energy(raw, row)
    integrals = {}
    if probes:
        with (place / "branches.dat").open(encoding="ascii") as stream:
            names = stream.readline().lower().split()
            values = dict(zip(names, zip(*(map(float, line.split()) for line in stream)), strict=True))
        start, stop = row["clock_cross_ns"] * 1e-9, phases["clock_fall_ns"] * 1e-9
        for role, pins in probes.items():
            current = [sum(pins_at_t) for pins_at_t in zip(*(values[pin] for pin in pins))]
            trace = Trace(values["time"], [], [], [], [], [], current)
            integrals[role] = {"evaluate_fj": -energy(trace, case.vdd_v, start, stop),
                               "two_to_four_ns_fj": -energy(trace, case.vdd_v, start + 2e-9, start + 4e-9)}
    return {"measurement": row, "phases": phases, "branch_supply_fj": integrals,
            "trace_url": f"{case.run_id}/trace.dat", "log_url": f"{case.run_id}/simulation.log"}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--physical", type=Path, required=True, help="sealed balanced physical archive")
    parser.add_argument("--models", type=Path, required=True)
    parser.add_argument("--ngspice", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    physical, output = args.physical.resolve(), args.out.resolve()
    executable = find_ngspice(args.ngspice)
    version = subprocess.run([str(executable), "--version"], capture_output=True, check=True, text=True).stdout
    verify_archived_inputs(physical)
    meta = json.loads((physical / "physical.json").read_bytes())
    if meta["layout"]["design"] != "balanced" or not re.search(r"\bngspice-47\b", version):
        parser.error("use the balanced archive and the original ngspice 47 mismatch engine")
    output.mkdir(parents=True)
    source = output / "balanced.aligned.sp"
    align_extracted(physical / "schematic.lvs.spice", physical / "strongarm.pex.spice", source)
    design = DESIGNS["balanced"]
    runs = {}
    trials = {"original-positive": (10, None, False), "original-negative": (-10, None, False),
              "branch-probes": (10, None, True),
              **{f"fixed-pex-{key}": (10, widths, False) for key, widths in WIDTH_TRIALS.items()}}
    for name, (dvin, widths, sense) in trials.items():
        place = output / name
        place.mkdir()
        circuit = place / "comparator.sp"
        probes = measured_netlist(source, circuit, widths=widths, sense=sense)
        case = Case(name, corner="tt_mm", dvin_mv=dvin, mismatch_seed=9129,
                    win_um=design.win_um, wtail_um=design.wtail_um)
        runs[name] = run_probe(place, executable, args.models.resolve(), circuit, case, probes)
    original = runs["original-positive"]["measurement"]
    instrumented = runs["branch-probes"]["measurement"]
    if (original["outcome"] != "ENERGY_FAIL" or instrumented["outcome"] != original["outcome"]
            or not isclose(original["energy_fj"], instrumented["energy_fj"], abs_tol=0.01)
            or not isclose(original["delay_ps"], instrumented["delay_ps"], abs_tol=0.02)):
        raise ValueError("The zero-volt probes did not reproduce the original positive-input measurement")
    write_json(output / "diagnosis.json", {"physical_sha256": file_digest(physical / "physical.json"),
                                          "aligned_pex_sha256": file_digest(source), "runs": runs})


if __name__ == "__main__":
    main()
