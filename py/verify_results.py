#!/usr/bin/env python3
"""Check the archived StrongARM sweep against its raw transient traces."""

from __future__ import annotations

import argparse
from dataclasses import fields
import hashlib
from itertools import product
import json
from math import isclose
from pathlib import Path
from statistics import mean, stdev
import sys

from characterize import Case, PVT_SUPPLIES, measure, read_trace


def check(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def artifact(root: Path, name: str) -> Path:
    file = (root / name).resolve()
    check(file.is_relative_to(root) and file.is_file(), f"Missing evidence: {name}")
    return file


def file_hash(file: Path) -> str:
    sha = hashlib.sha256()
    with file.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            sha.update(chunk)
    return sha.hexdigest()


def audit(root: Path) -> dict:
    root = root.resolve()
    inventory = {}
    for line in (root / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
        digest, name = line.split("  ", 1)
        check(name not in inventory, f"Duplicate evidence: {name}")
        check(file_hash(artifact(root, name)) == digest, f"Hash differs: {name}")
        inventory[name] = digest
    data = json.loads((root / "results.json").read_bytes())
    summary = data["summary"]
    pvt = data["pvt"]
    expected_grid = set(product(("tt", "ss", "ff"), PVT_SUPPLIES, (-40, 27, 85), (10, -10)))
    points = {(row["corner"], row["vdd_v"], row["temp_c"], row["dvin_mv"]) for row in pvt}
    check(len(pvt) == len(expected_grid) == summary["pvt_total"] and points == expected_grid, "Incomplete PVT matrix")
    check(sum(row["outcome"] == "PASS" for row in pvt) == summary["pvt_passed"], "Incorrect PVT total")
    selected = [row for row in data["sizing"] if row["selected"]]
    candidates = [row for row in data["sizing"] if row["passes"]]
    check(len(data["sizing"]) == 12 and selected == [min(candidates, key=lambda row: (row["edp_fj_ps"], row["worst_delay_ps"]))],
          "Selected dimensions differ from screened nominal EDP optimum")
    for key in ("win_um", "wtail_um"):
        check(all(row[key] == selected[0][key] for row in pvt), "PVT uses different sizing")

    mismatch = data["monte_carlo"]
    mc = mismatch["samples"]
    seeds = {row["seed"] for row in mc}
    check(len(mc) == mismatch["count"] == 32 and seeds == set(range(3401, 3433)), "Invalid mismatch seed inventory")
    values = [row["offset_mv"] for row in mc]
    check(isclose(mean(values), mismatch["mean_mv"]) and isclose(stdev(values), mismatch["stdev_mv"]),
          "Mismatch estimates differ from measured brackets")
    first_mc = mc[0]["runs"][0]
    check(mismatch["replay_matches"] and inventory[first_mc["trace_url"]] == inventory[mismatch["replay"]["trace_url"]],
          "Same mismatch seed replay trace differs")
    for sample in [*data["offset"], *mc]:
        trials = sample["runs"]
        check(all(trial["mismatch_seed"] == sample["seed"] for trial in trials), "Seed changed inside a bracket search")
        for lo_or_hi, sign in (("lower", -1), ("upper", 1)):
            decision = next((row["signed_output_v"] for row in trials if row["dvin_mv"] == sample[f"{lo_or_hi}_mv"]), None)
            check(decision is not None and sign * decision > 0, "Weak or missing offset bracket endpoint")
        lower, upper = sample["lower_mv"], sample["upper_mv"]
        check(isclose(sample["offset_mv"], (lower + upper) / 2) and 0 < upper - lower <= (0.02 if sample["seed"] else 0.005),
              "Invalid offset midpoint or bracket width")

    runs = [*pvt, *data["sensitivity"], *data["convergence"], mismatch["replay"]]
    runs += [row for group in [*data["sizing"], *data["offset"], *mc] for row in group["runs"]]
    exploratory, rated = data["headroom"]
    check(not exploratory["within_model_limit"] and rated["within_model_limit"], "Missing supply-boundary outcome")
    for row in [exploratory, rated]:
        trace = read_trace(artifact(root, row["trace_url"]))
        vdd = row["vdd_v"]
        gates = (trace.clk, trace.outp, trace.outn)
        drains = (trace.outp, trace.outn, trace.dinp, trace.dinn)
        check(isclose(max(abs(value - vdd) for signal in gates for value in signal), row["pmos_vgs_peak_v"]) and
              isclose(max(abs(value - vdd) for signal in drains for value in signal), row["pmos_vds_peak_v"]),
              "PMOS voltage audit disagrees with raw waveform")
    runs.append(exploratory)
    check(len(runs) == len({row["run_id"] for row in runs}), "Duplicate run ID")
    for row in runs:
        for key in ("log_url", "trace_url", "deck_url"):
            check(row[key] in inventory, f"Missing inventory entry for {row['run_id']}: {key}")
        case = Case(**{field.name: row[field.name] for field in fields(Case)})
        actual = measure(case, read_trace(artifact(root, row["trace_url"])))
        check(row["outcome"] == actual["outcome"], f"Outcome differs in {row['run_id']}")
        for key in ("energy_fj", "delay_ps", "outp_v", "outn_v", "clock_cross_ns"):
            a, b = actual[key], row[key]
            check(a is b or (a is not None and b is not None and isclose(a, b, rel_tol=1e-10, abs_tol=1e-12)),
                  f"{key} differs in {row['run_id']}")
    return {"spice_runs": len(runs), "pvt_passed": summary["pvt_passed"], "pvt_total": len(pvt),
            "mismatch_samples": len(mc), "verified_files": len(inventory)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path)
    try:
        print(json.dumps(audit(parser.parse_args().results), indent=2))
    except (OSError, ValueError, KeyError) as error:
        print(f"VERIFY_ERROR: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
