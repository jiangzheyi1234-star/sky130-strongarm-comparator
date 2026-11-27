#!/usr/bin/env python3
"""Replay both ±10 mV inputs on the archived schematic mismatch seeds."""

from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import re
import shutil
from statistics import mean, stdev
import subprocess

from run_physical import ROOT, Case, file_digest, simulate, write_json


POLARITIES = {"n": -10.0, "p": 10.0}
RECIPE_FIELDS = ("corner", "vdd_v", "temp_c", "vcm_v", "load_ff", "win_um", "wtail_um",
                 "mismatch_pct", "step_ps", "mismatch_seed")


def archived_case(reference: dict, run_id: str, dvin_mv: float) -> Case:
    return Case(run_id, dvin_mv=dvin_mv, **{key: reference[key] for key in RECIPE_FIELDS})


def replay_trace_matches(original: Path, output: Path, reference: dict, row: dict) -> bool | None:
    original_trace = (original / reference["trace_url"]).resolve()
    if not original_trace.is_relative_to(original):
        raise ValueError(f"archive trace path is outside the original directory: {reference['trace_url']}")
    if not original_trace.is_file():
        return None
    return file_digest(original_trace) == file_digest(output / row["trace_url"])


def run_campaign(original: Path, model: Path, executable: Path, output: Path, jobs: int) -> dict:
    archive = json.loads((original / "results.json").read_text(encoding="utf-8"))
    historical = archive["monte_carlo"]
    samples = historical["samples"]
    offsets = [sample["offset_mv"] for sample in samples]
    if len({sample["seed"] for sample in samples}) != len(samples) or len(offsets) < 2:
        raise ValueError("the original archive must contain at least two distinct mismatch seeds")

    model_sha256 = file_digest(model)
    if model_sha256 != archive["project"]["model_sha256"]:
        raise ValueError("the model selector does not match the archived mismatch experiment")
    version = subprocess.run([str(executable), "--version"], capture_output=True, text=True, check=True, timeout=30)
    simulator = re.search(r"\bngspice-\d+", version.stdout + version.stderr, re.IGNORECASE)
    if simulator is None:
        raise ValueError("could not identify the ngspice version")
    simulator_binary = executable
    pinned_wrapper = ROOT / ".tools/physical/bin/ngspice"
    pinned_binary = ROOT / ".tools/physical/deb-root/usr/bin/ngspice"
    if executable == pinned_wrapper and pinned_binary.is_file():
        simulator_binary = pinned_binary

    source = original / "netlist/strongarm.sp"
    netlist_sha256 = file_digest(source)
    output.mkdir(parents=True)
    (output / "netlist").mkdir()
    shutil.copyfile(source, output / "netlist/strongarm.sp")

    replay = historical["replay"]
    sentinel = simulate(archived_case(replay, f"old-mc-{replay['mismatch_seed']}-ref", replay["dvin_mv"]),
                        executable, model, output)
    sentinel["archived_trace_sha256_match"] = replay_trace_matches(original, output, replay, sentinel)

    archived_points = {(sample["seed"], row["dvin_mv"]): row for sample in samples for row in sample["runs"]
                       if row["dvin_mv"] in POLARITIES.values()}
    by_seed = {sample["seed"]: {"seed": sample["seed"], "archived_offset_mv": sample["offset_mv"],
                               "archived_bracket_uv": sample["bracket_uv"], "sides": {}} for sample in samples}
    tasks = [(sample, sign, dvin_mv) for sample in samples for sign, dvin_mv in POLARITIES.items()]

    def run_side(task: tuple[dict, str, float]) -> tuple[int, str, dict]:
        sample, sign, dvin_mv = task
        seed = sample["seed"]
        case = archived_case(sample["runs"][0], f"old-mc-{seed}-{sign}", dvin_mv)
        if case.mismatch_seed != seed:
            raise ValueError(f"archived case seed does not match sample {seed}")
        row = simulate(case, executable, model, output)
        reference = archived_points.get((seed, dvin_mv))
        if reference is not None:
            row["archived_overlap_run"] = reference["run_id"]
            row["archived_trace_sha256_match"] = replay_trace_matches(original, output, reference, row)
        return seed, sign, row

    with ThreadPoolExecutor(max_workers=jobs) as pool:
        for seed, sign, row in pool.map(run_side, tasks):
            by_seed[seed]["sides"][sign] = row
    seeds = list(by_seed.values())
    return {
        "simulator": simulator[0], "archived_simulator": archive["project"]["simulator"],
        "ngspice_sha256": file_digest(executable), "simulator_binary_sha256": file_digest(simulator_binary),
        "netlist_sha256": netlist_sha256, "models_sha256": model_sha256, "archived_replay_sentinel": sentinel,
        "scope": "historical schematic, TT local mismatch, both signs per seed", "seed_count": len(seeds),
        "archive_overlap_replays_bit_exact": sum(row.get("archived_trace_sha256_match") is True
                                                  for item in seeds for row in item["sides"].values()),
        "archive_overlap_count": len(archived_points),
        "both_decisions": sum(all(row["rails_ok"] for row in item["sides"].values()) for item in seeds),
        "both_pass": sum(all(row["outcome"] == "PASS" for row in item["sides"].values()) for item in seeds),
        "historical_abs_offset_lt_10mv": sum(abs(offset) < 10 for offset in offsets),
        "historical_mean_mv": mean(offsets), "historical_stdev_mv": stdev(offsets),
        "outcomes": {sign: dict(Counter(item["sides"][sign]["outcome"] for item in seeds)) for sign in POLARITIES},
        "seeds": seeds,
    }


def main() -> int:
    local_archive = ROOT / "results/verified"
    default_archive = local_archive if (local_archive / "results.json").is_file() else ROOT / "docs/evidence"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--original", type=Path, default=default_archive,
                        help="historical archive directory with results.json and the schematic snapshot")
    parser.add_argument("--models", type=Path, default=ROOT / ".tools/sky130-comparator.lib.spice",
                        help="model selector used by the archived schematic experiment")
    parser.add_argument("--ngspice", default="ngspice", help="ngspice command or executable path")
    parser.add_argument("--out", type=Path, required=True, help="fresh output directory")
    parser.add_argument("--jobs", type=int, default=4, help="maximum number of parallel simulations")
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    executable = shutil.which(args.ngspice)
    if executable is None:
        parser.error("ngspice was not found; specify --ngspice")
    output = args.out.resolve()
    try:
        report = run_campaign(args.original.resolve(), args.models.resolve(), Path(executable).resolve(),
                              output, args.jobs)
        report_path = output / "historical_direct.json"
        write_json(report_path, report)
        proof = [report_path, output / "netlist/strongarm.sp"]
        evidence = [report["archived_replay_sentinel"],
                    *(row for item in report["seeds"] for row in item["sides"].values())]
        proof += [output / row[key] for row in evidence for key in ("deck_url", "log_url", "trace_url")]
        manifest = "".join(f"{file_digest(path)}  {path.relative_to(output).as_posix()}\n" for path in sorted(proof))
        (output / "SHA256SUMS").write_text(manifest, encoding="ascii", newline="\n")
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        parser.exit(2, f"Historical mismatch replay failed: {error}\n")
    print(f"{report['both_pass']}/{report['seed_count']} seeds passed both input polarities")
    print(report_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
