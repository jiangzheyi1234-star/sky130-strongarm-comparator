#!/usr/bin/env python3
"""Rehearse first-silicon decision measurements on the frozen StrongARM PEX core."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

from run_physical import DESIGNS, ROOT, file_digest, simulate_pex
from characterize import Case, MAX_DELAY_PS, MAX_ENERGY_FJ, PERIOD_NS, crossing, energy, value_at, write_csv, write_json
from pvt_campaign import physical_inputs
from verify_results import artifact, check, file_hash


GATE_CONDITIONS = (("tt", 1.80, 27), ("ss", 1.62, 85), ("ff", 1.89, 85))
OFFSET_MV = (-10, -5, -2, -1, -0.5, -0.25, 0, 0.25, 0.5, 1, 2, 5, 10)


def fixture_cases(design) -> list[tuple[str, Case]]:
    dimensions = {"win_um": design.win_um, "wtail_um": design.wtail_um}
    cases = [("qualification", Case(f"{corner}-{tag}", corner=corner, vdd_v=vdd, temp_c=temp,
                                    dvin_mv=dvin, **dimensions))
             for corner, vdd, temp in GATE_CONDITIONS for tag, dvin in (("neg10", -10), ("pos10", 10))]
    cases.extend(("offset", Case(f"offset-{index:02d}", dvin_mv=dvin, **dimensions))
                 for index, dvin in enumerate(OFFSET_MV[1:-1], start=1))
    return cases


def decision(row: dict) -> str:
    high, low = 0.9 * row["vdd_v"], 0.1 * row["vdd_v"]
    if row["outp_v"] >= high and row["outn_v"] <= low:
        return "OUTP_HIGH"
    if row["outn_v"] >= high and row["outp_v"] <= low:
        return "OUTN_HIGH"
    return "UNRESOLVED"


def offset_report(rows: list[dict]) -> dict:
    sweep = sorted((row for row in rows if row["corner"] == "tt"), key=lambda row: row["dvin_mv"])
    negative = [row["dvin_mv"] for row in sweep if row["decision"] == "OUTN_HIGH" and row["reset_ok"]]
    positive = [row["dvin_mv"] for row in sweep if row["decision"] == "OUTP_HIGH" and row["reset_ok"]]
    bounds = [max(negative), min(positive)] if negative and positive else []
    bracket = bounds if bounds and bounds[0] < bounds[1] and all(row["reset_ok"] for row in sweep) else None
    return {"method": "Deterministic TT sweep using full rail decisions at CLK50 + 7.8 ns.",
            "run_ids": [row["run_id"] for row in sweep], "bracket_mv": bracket,
            "width_mv": bracket[1] - bracket[0] if bracket else None,
            "midpoint_mv": sum(bracket) / 2 if bracket else None,
            "unresolved_run_ids": [row["run_id"] for row in sweep if row["decision"] == "UNRESOLVED"]}


def audit(output: Path) -> int:
    verified = set()
    for line in (output / "SHA256SUMS").read_text(encoding="ascii").splitlines():
        digest, name = line.split("  ", 1)
        check(name not in verified and file_hash(artifact(output, name)) == digest, f"Invalid evidence hash: {name}")
        verified.add(name)
    data = json.loads((output / "bench.json").read_bytes())
    expected = {"bench.csv", "bench.json", data["provenance"]["pex_url"]}
    for row in data["runs"]:
        expected.update(row[key] for key in ("log_url", "trace_url", "deck_url", "launcher_url"))
    check(expected == verified, "Incomplete or unexpected rehearsal evidence")
    check(file_hash(artifact(output, data["provenance"]["pex_url"])) == data["provenance"]["pex_sha256"],
          "PEX snapshot differs from the reported input")
    return len(verified)


def run(args: argparse.Namespace) -> dict:
    source, _, pex = physical_inputs(args.physical.resolve())
    design = DESIGNS[source["layout"]["design"]]
    model = args.models.resolve()
    lock = json.loads((ROOT / "toolchain.lock.json").read_bytes())
    model_hash = file_hash(model)
    check(model_hash == lock["sky130"]["comparator_selector_sha256"], "The model selector differs from toolchain.lock.json")
    command = shutil.which(args.ngspice)
    check(command is not None, "ngspice not found; pass the simulator path with --ngspice")
    executable = Path(command).resolve()
    banner = subprocess.run([str(executable), "--version"], capture_output=True, text=True, check=True).stdout
    version = re.search(r"ngspice-\d+(?:\.\d+)?", banner)
    check(version is not None, "ngspice did not report a version")
    out = args.out.resolve()
    snapshot = out / "netlist/strongarm.pex.spice"
    out.mkdir(parents=True, exist_ok=False)
    snapshot.parent.mkdir()
    shutil.copyfile(pex, snapshot)

    def point(specification):
        purpose, case = specification
        row, trace = simulate_pex(case, executable, model, out, snapshot, internal=False)
        start = row["clock_cross_ns"] * 1e-9
        before = start - 0.25e-9
        stop = start + PERIOD_NS * 1e-9
        fall = crossing(trace.time_s, trace.clk, case.vdd_v / 2, start, stop, rising=False)
        check(fall is not None, f"Missing CLK falling crossing: {case.run_id}")
        peak = max(-value for time, value in zip(trace.time_s, trace.supply_a) if start <= time <= stop)
        return {"purpose": purpose, **row, "decision": decision(row), "core_peak_source_ua": peak * 1e6,
                "evaluation_energy_fj": energy(trace, case.vdd_v, start, fall),
                "reset_energy_fj": energy(trace, case.vdd_v, fall, stop),
                "pre_outp_v": value_at(trace.time_s, trace.outp, before),
                "pre_outn_v": value_at(trace.time_s, trace.outn, before),
                "launcher_url": f"runs/{case.run_id}/launcher.log"}

    cases = fixture_cases(design)
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        rows = list(pool.map(point, cases))
    qualification = [row for row in rows if row["purpose"] == "qualification"]
    result = {"schema_version": 1, "scope": "frozen PEX core rehearsal; ideal stimulus and loads; no silicon measurements",
              "provenance": {"design": source["layout"]["design"], "pex_url": snapshot.relative_to(out).as_posix(),
                             "pex_sha256": file_digest(pex), "physical_report_sha256": file_digest(args.physical / "physical.json"),
                             "gds_sha256": source["layout"]["gds_sha256"], "model_selector_sha256": model_hash,
                             "ngspice_version": version[0], "ngspice_sha256": file_hash(executable)},
              "fixture": {"vcm_v": cases[0][1].vcm_v, "load_ff_each": cases[0][1].load_ff, "clock_period_ns": PERIOD_NS,
                          "clock_high_ns": 8, "clock_edge_ps": 100, "max_step_ps": cases[0][1].step_ps,
                          "precharge_check_ns": -0.25, "decision_sample_ns": 7.8},
              "limits": {"delay_ps": MAX_DELAY_PS, "energy_fj": MAX_ENERGY_FJ, "high_ratio": 0.9, "low_ratio": 0.1},
              "qualification": {"passed": sum(row["outcome"] == "PASS" for row in qualification),
                                "total": len(qualification)},
              "offset_sweep": offset_report(rows), "runs": rows}
    write_json(out / "bench.json", result)
    write_csv(out / "bench.csv", rows)
    files = sorted(path for path in out.rglob("*") if path.is_file())
    (out / "SHA256SUMS").write_text("".join(f"{file_hash(path)}  {path.relative_to(out).as_posix()}\n" for path in files),
                                   encoding="ascii", newline="\n")
    print(f"{out / 'bench.json'}: {audit(out)} files hash-verified")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--out", type=Path, help="fresh output directory")
    mode.add_argument("--check", type=Path, help="verify a generated evidence bundle")
    parser.add_argument("--physical", type=Path, default=ROOT / "docs/physical-evidence")
    parser.add_argument("--models", type=Path, default=ROOT / ".tools/sky130-comparator.lib.spice")
    parser.add_argument("--ngspice", default="ngspice", help="path to the ngspice executable")
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    try:
        if args.check is not None:
            print(f"Rehearsal evidence verified: {audit(args.check.resolve())} files")
            return 0
        result = run(args)
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        print(f"Bench rehearsal failed: {error}", file=sys.stderr)
        return 2
    grade = result["qualification"]
    bracket = result["offset_sweep"]["bracket_mv"]
    print(f"Qualification {grade['passed']}/{grade['total']} PASS; deterministic TT threshold bracket {bracket} mV")
    return 0 if grade["passed"] == grade["total"] and bracket is not None else 3


if __name__ == "__main__":
    raise SystemExit(main())
