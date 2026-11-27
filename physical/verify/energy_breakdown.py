#!/usr/bin/env python3
"""Measure clock-phase energy and output crossings from the archived waveforms."""

from __future__ import annotations

import argparse
from hashlib import sha256
import json
from math import isclose
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "py"))
from characterize import PERIOD_NS, Trace, crossing, energy, write_json


CONDITIONS = ("corner", "vdd_v", "temp_c", "dvin_mv", "vcm_v", "load_ff")


def verified_input(root: Path, name: str, manifest: dict[str, str]) -> Path:
    path = (root / name).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError(f"Invalid archived input: {name}")
    if sha256(path.read_bytes()).hexdigest() != manifest.get(name):
        raise ValueError(f"Archived input changed: {name}")
    return path


def phase_energy(path: Path, row: dict) -> dict:
    times, clock, supply_current, falling_output = [], [], [], []
    output_name = "v(outn)" if row["dvin_mv"] > 0 else "v(outp)"
    with path.open(encoding="ascii") as stream:
        names = stream.readline().lower().split()
        columns = [names.index(name) for name in ("time", "v(clk)", "i(vsup)", output_name)]
        for line in stream:
            fields = line.split()
            if not fields:
                continue
            for values, index in zip((times, clock, supply_current, falling_output), columns, strict=True):
                values.append(float(fields[index]))
    if len(times) < 2 or any(b <= a for a, b in zip(times, times[1:])):
        raise ValueError(f"Incomplete or nonmonotonic trace: {row['run_id']}")
    trace = Trace(times, clock, [], [], [], [], supply_current)
    vdd = row["vdd_v"]
    start = row["clock_cross_ns"] * 1e-9
    stop = crossing(times, clock, vdd / 2, start + (PERIOD_NS - 1) * 1e-9,
                    start + (PERIOD_NS + 1) * 1e-9, rising=True)
    split = crossing(times, clock, vdd / 2, start, start + (PERIOD_NS - 1) * 1e-9, rising=False)
    if split is None or stop is None or not start < split < stop:
        raise ValueError(f"Clock period or falling edge is missing: {row['run_id']}")
    evaluate = energy(trace, vdd, start, split)
    recharge = energy(trace, vdd, split, stop)
    if not isclose(evaluate + recharge, row["energy_fj"], rel_tol=1e-7, abs_tol=1e-5):
        raise ValueError(f"Phase integrals differ from the archived period energy: {row['run_id']}")
    phases = {"evaluate_fj": evaluate, "recharge_fj": recharge,
              "total_fj": row["energy_fj"], "clock_fall_ns": split * 1e9}
    if row["delay_ps"] is not None:
        rail_80 = crossing(times, falling_output, 0.8 * vdd, start, split, rising=False)
        rail_50 = crossing(times, falling_output, 0.5 * vdd, start, split, rising=False)
        if rail_80 is not None and rail_50 is not None and start <= rail_80 <= rail_50:
            total = (rail_50 - start) * 1e12
            if isclose(total, row["delay_ps"], rel_tol=1e-7, abs_tol=1e-5):
                phases["clock_to_80_ps"] = (rail_80 - start) * 1e12
                phases["output_80_to_50_ps"] = (rail_50 - rail_80) * 1e12
    return phases


def compare_archives(before: Path, after: Path) -> dict:
    records = []
    for root in (before.resolve(), after.resolve()):
        manifest = dict((name, digest) for digest, name in
                        (line.split("  ", 1) for line in (root / "SHA256SUMS").read_text(encoding="ascii").splitlines()))
        evidence = verified_input(root, "physical.json", manifest)
        data = json.loads(evidence.read_bytes())
        runs = {}
        for row in data["comparisons"]:
            run = row["post"]
            trace = verified_input(root, run["trace_url"], manifest)
            if row["id"] in runs:
                raise ValueError(f"Duplicate condition ID: {row['id']}")
            runs[row["id"]] = {**{key: row[key] for key in CONDITIONS}, **phase_energy(trace, run)}
        records.append(runs)
    old, new = records
    if old.keys() != new.keys():
        raise ValueError("The before and after archives cover different conditions")
    rows = []
    for case_id, prior in old.items():
        current = new[case_id]
        if any(prior[key] != current[key] for key in CONDITIONS):
            raise ValueError(f"The archived conditions do not match: {case_id}")
        rows.append({"id": case_id, **{key: prior[key] for key in CONDITIONS},
                     "before": prior, "after": current})
    return {"rows": rows, "method": "Integrate signed core supply power between consecutive rising CLK 50% crossings. Split the period at the intervening falling CLK 50% crossing."}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path, help="original physical verification archive")
    parser.add_argument("after", type=Path, help="optimized physical verification archive")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        write_json(args.out, compare_archives(args.before, args.after))
    except (OSError, ValueError, KeyError, IndexError) as error:
        print(f"ENERGY_BREAKDOWN_ERROR: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
