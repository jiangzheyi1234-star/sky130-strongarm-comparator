#!/usr/bin/env python3
"""Replay the original 54 PVT conditions on matched final schematic and PEX models."""

from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

from run_physical import ROOT, DESIGNS, file_digest, simulate_pex
from characterize import (MAX_DELAY_PS, MAX_ENERGY_FJ, NOMINAL_MV, PERIOD_NS, PVT_SUPPLIES,
                          Case, simulate, write_csv, write_json)


CORNERS = ("tt", "ss", "ff")
TEMPERATURES_C = (-40, 27, 85)
CONDITIONS = ("corner", "vdd_v", "temp_c", "dvin_mv", "vcm_v", "load_ff", "step_ps")
EVIDENCE_FILES = ("log_url", "trace_url", "deck_url")


def physical_inputs(root: Path) -> tuple[dict, Path, Path]:
    report_path = root / "physical.json"
    data = json.loads(report_path.read_text(encoding="utf-8"))
    if (data["layout"]["design"] not in DESIGNS or data["layout"]["gds_drc_violations"] != 0
            or any(data[key]["status"] != "PASS" for key in ("drc", "lvs", "pex"))):
        raise ValueError("use a registered layout with completed DRC, LVS and PEX")
    schematic = Path(data["layout"]["schematic_url"])
    extracted = Path(data["pex"]["netlist_url"])
    required = {"physical.json", schematic.as_posix(), extracted.as_posix()}
    digests = {}
    for line in (root / "SHA256SUMS").read_text(encoding="ascii").splitlines():
        checksum, name = line.split("  ", 1)
        if name in required:
            if name in digests or Path(name).is_absolute() or ".." in Path(name).parts:
                raise ValueError(f"unsafe or repeated physical evidence path: {name}")
            digests[name] = checksum
    if digests.keys() != required or any(file_digest(root / name) != digest for name, digest in digests.items()):
        raise ValueError("physical evidence hash mismatch")
    if digests[schematic.as_posix()] != data["layout"]["schematic_sha256"]:
        raise ValueError("schematic source differs from the layout's reported schematic")
    return data, root / schematic, root / extracted


def run_pair(case: Case, executable: Path, model: Path, out: Path, extracted: Path) -> dict:
    condition = {key: getattr(case, key) for key in CONDITIONS}
    before = simulate(replace(case, run_id=f"{case.run_id}-pre"), executable, model, out)
    after, _ = simulate_pex(replace(case, run_id=f"{case.run_id}-post"), executable, model, out, extracted, internal=False)
    return {"id": case.run_id, **condition, "pre": before, "post": after}


def summary(rows: list[dict]) -> dict:
    reasons = Counter(row["outcome"] for row in rows)
    timed = [row for row in rows if row["delay_ps"] is not None]
    worst_delay = max(timed, key=lambda row: row["delay_ps"]) if timed else None
    worst_energy = max(rows, key=lambda row: row["energy_fj"])
    return {"total": len(rows), "pass": reasons["PASS"],
            "correct_decisions": sum(row["rails_ok"] for row in rows),
            "outcomes": dict(sorted(reasons.items())),
            "reset_ok": sum(row["reset_ok"] for row in rows),
            "delay_over_limit": sum(row["delay_ps"] is not None and row["delay_ps"] > MAX_DELAY_PS for row in rows),
            "energy_over_limit": sum(row["energy_fj"] > MAX_ENERGY_FJ for row in rows),
            "worst_delay": worst_delay, "worst_energy": worst_energy}


def check_representative(physical: dict, comparisons: list[dict]) -> list[dict]:
    by_conditions = {tuple(row[key] for key in CONDITIONS): row for row in comparisons}
    concordance = []
    for source in physical["comparisons"]:
        match = by_conditions[tuple(source["post"][key] for key in CONDITIONS)]
        for side in ("pre", "post"):
            keys = ("delay_ps", "energy_fj", "outcome", "reset_ok", "rails_ok")
            if any(source[side][key] != match[side][key] for key in keys):
                raise ValueError(f"the locked six-point batch differs at {source['id']} {side}")
        concordance.append({"physical_id": source["id"], "matrix_id": match["id"], "exact": True})
    if len({row["matrix_id"] for row in concordance}) != 6:
        raise ValueError("the physical source is missing the six qualified corner/polarity points")
    return concordance


def run_campaign(args: argparse.Namespace) -> dict:
    physical, used_schematic, used_pex = physical_inputs(args.physical)
    previous = json.loads(args.original.read_text(encoding="utf-8"))
    model_sha256 = file_digest(args.models)
    if model_sha256 != previous["project"]["model_sha256"]:
        raise ValueError("the model selector differs from the original PVT campaign")
    executable = shutil.which(args.ngspice)
    if executable is None:
        raise ValueError("ngspice executable was not found")
    executable = Path(executable).resolve()
    version = subprocess.run([str(executable), "--version"], capture_output=True, text=True, check=True).stdout
    match = re.search(r"\bngspice-(\d+)(?:\.\d+)?\b", version)
    if match is None or match[1] != "42":
        raise ValueError("the qualified extracted waveform batch uses ngspice 42")

    args.out.mkdir(parents=True, exist_ok=False)
    snapshot = args.out / "netlist"
    snapshot.mkdir()
    schematic = snapshot / "strongarm.sp"
    extracted = snapshot / "strongarm.pex.spice"
    shutil.copyfile(used_schematic, schematic)
    shutil.copyfile(used_pex, extracted)
    design_name = physical["layout"]["design"]
    design = DESIGNS[design_name]
    if any((point[phase]["win_um"], point[phase]["wtail_um"]) != (design.win_um, design.wtail_um)
           for point in physical["comparisons"] for phase in ("pre", "post")):
        raise ValueError("registered dimensions differ from the verified layout conditions")
    cases = [Case(f"pvt-{corner}-{index}-{sign}", corner=corner, vdd_v=vdd, temp_c=temp, dvin_mv=dvin,
                  win_um=design.win_um, wtail_um=design.wtail_um)
             for corner in CORNERS
             for index, (vdd, temp) in enumerate((vdd, temp) for vdd in PVT_SUPPLIES for temp in TEMPERATURES_C)
             for sign, dvin in (("p", NOMINAL_MV), ("n", -NOMINAL_MV))]
    for case, original in zip(cases, previous["pvt"], strict=True):
        if case.run_id != original["run_id"] or any(getattr(case, key) != original[key] for key in CONDITIONS):
            raise ValueError(f"PVT condition differs from the historical matrix at {case.run_id}")

    print(f"Running {len(cases)} matched schematic/PEX conditions with {args.jobs} workers", flush=True)
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        rows = list(pool.map(lambda case: run_pair(case, executable, args.models, args.out, extracted), cases))
    concordance = check_representative(physical, rows)
    first_deck = (args.out / rows[0]["post"]["deck_url"]).read_text(encoding="ascii").splitlines()
    result = {"schema_version": 1, "comparison": f"{design_name}_schematic_vs_distributed_rc_pex",
              "provenance": {"physical_report_sha256": file_digest(args.physical / "physical.json"),
                             "historical_report_sha256": file_digest(args.original),
                             "schematic_sha256": file_digest(schematic), "pex_sha256": file_digest(extracted),
                             "model_selector_sha256": model_sha256, "ngspice_version": match[0],
                             "schematic_url": schematic.relative_to(args.out).as_posix(),
                             "netlist_url": extracted.relative_to(args.out).as_posix(),
                             "mag_sha256": physical["layout"]["mag_sha256"],
                             "gds_sha256": physical["layout"]["gds_sha256"]},
              "conditions": {"corners": CORNERS, "supplies_v": PVT_SUPPLIES, "temps_c": TEMPERATURES_C,
                             "dvin_mv": [NOMINAL_MV, -NOMINAL_MV], "vcm_v": cases[0].vcm_v,
                             "load_ff_each": cases[0].load_ff, "clock_period_ns": PERIOD_NS,
                             "spice_options": next(line for line in first_deck if line.startswith(".option ")),
                             "spice_clock": next(line for line in first_deck if line.startswith("VCLK ")),
                             "spice_transient": next(line for line in first_deck if line.startswith(".tran "))},
              "limits": {"delay_ps": MAX_DELAY_PS, "energy_fj": MAX_ENERGY_FJ},
              "summary": {side: summary([row[side] for row in rows]) for side in ("pre", "post")},
              "representative_replay": concordance, "comparisons": rows, "csv_url": "pvt.csv"}
    write_json(args.out / "pvt.json", result)
    write_csv(args.out / "pvt.csv", [{"condition_id": row["id"], "stage": side, **row[side]}
                                    for row in rows for side in ("pre", "post")])
    names = ["pvt.json", "pvt.csv", "netlist/strongarm.sp", "netlist/strongarm.pex.spice"]
    names.extend(row[side][key] for row in rows for side in ("pre", "post") for key in EVIDENCE_FILES)
    (args.out / "SHA256SUMS").write_text("".join(f"{file_digest(args.out / name)}  {name}\n" for name in sorted(names)),
                                        encoding="ascii", newline="\n")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--physical", type=Path, default=ROOT / "docs/physical-evidence")
    parser.add_argument("--original", type=Path, default=ROOT / "docs/evidence/results.json")
    parser.add_argument("--models", type=Path, default=ROOT / ".tools/sky130-comparator.lib.spice")
    parser.add_argument("--ngspice", default="ngspice")
    parser.add_argument("--out", type=Path, required=True, help="fresh campaign output directory")
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    for key in ("physical", "original", "models", "out"):
        setattr(args, key, getattr(args, key).resolve())
    try:
        result = run_campaign(args)
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        print(f"PVT campaign failed: {error}", file=sys.stderr)
        return 2
    for side, counts in result["summary"].items():
        print(f"{side}: {counts['pass']}/{counts['total']} meet budgets; "
              f"{counts['correct_decisions']}/{counts['total']} correct rail decisions; {counts['outcomes']}")
    print(args.out / "pvt.json")
    return 0 if all(item["pass"] == item["total"] for item in result["summary"].values()) else 3


if __name__ == "__main__":
    raise SystemExit(main())
