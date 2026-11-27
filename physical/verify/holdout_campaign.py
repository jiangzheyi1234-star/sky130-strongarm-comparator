#!/usr/bin/env python3
"""Compare two frozen extracted layouts on a separate ±10 mV seed cohort."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import shutil
import subprocess

from energy_breakdown import phase_energy
from mismatch_campaign import align_extracted, find_ngspice, tag_measurement, verify_archived_inputs
from run_physical import (BAD_LOG, Case, deck, file_digest, measure, read_external_trace, run_command,
                          simulate_pex, write_json)


COHORT_SIZE = 64
REPLAY_SEEDS = (3401, 3432)


def circuit_snapshot(source: Path, destination: Path) -> tuple[Path, dict]:
    verify_archived_inputs(source)
    physical_path = source / "physical.json"
    physical = json.loads(physical_path.read_bytes())
    if (physical["layout"].get("gds_drc_violations") != 0
            or any(physical[k]["status"] != "PASS" for k in ("drc", "lvs", "pex"))):
        raise ValueError("The cohort requires physically verified layout archives")
    destination.mkdir(parents=True)
    source_pex = source / "strongarm.pex.spice"
    lvs = source / "schematic.lvs.spice"
    original = destination / "strongarm.pex.spice"
    reference = destination / "schematic.lvs.spice"
    shutil.copyfile(source_pex, original)
    shutil.copyfile(lvs, reference)
    aligned = destination / "strongarm.aligned.pex.spice"
    devices = align_extracted(reference, original, aligned)
    nominal = physical["comparisons"][0]["pre"]
    identity = {"physical_sha256": file_digest(physical_path), "pex_sha256": file_digest(source_pex),
                "aligned_sha256": file_digest(aligned), "roles": [item["schematic_instance"] for item in devices],
                "dimensions": {key: nominal[key] for key in ("win_um", "wtail_um")},
                "aligned_url": f"netlist/{aligned.parent.name}/{aligned.name}"}
    return aligned, identity


def fixed_pair(output: Path, models: Path, executable: Path, side: str, circuit: Path,
               dimensions: dict, seed: int) -> dict:
    tag = f"{side}-{seed}"
    place = output / "runs" / tag
    place.mkdir(parents=True)
    cases = {label: Case(f"{tag}-{label}", corner="tt_mm", dvin_mv=dvin, mismatch_seed=seed, **dimensions)
             for label, dvin in (("negative", -10), ("positive", 10))}
    drive = deck(cases["negative"], models, circuit, place).split(".control")[0]
    instance = "Xcmp inp inn clk outp outn vdd 0 strongarm"
    drive, count = re.subn(rf"({instance}) win=[^\n]+", r"\1", drive)
    if count != 1:
        raise ValueError("Could not attach the extracted layout to the common bench")
    commands = [".control", "set wr_singlescale", "set wr_vecnames", "set numdgt=15"]
    for name, case in cases.items():
        half = case.dvin_mv / 2000
        commands.extend((f"alter vinp DC={case.vcm_v + half:.14g}", f"alter vinn DC={case.vcm_v - half:.14g}",
                         "run", f"wrdata {name}.dat v(clk) v(outp) v(outn) i(vsup)", "destroy $curplot"))
    commands.extend(("quit", ".endc", ".end", ""))
    bench = place / "bench.sp"
    bench.write_text(drive + "\n".join(commands), encoding="ascii", newline="\n")
    run_command([str(executable), "-b", "-o", "simulation.log", bench.name], place, "launcher.log", timeout=300)
    log = place / "simulation.log"
    if any(token in log.read_text(encoding="utf-8", errors="replace").lower() for token in BAD_LOG):
        raise ValueError(f"Invalid ngspice output at {tag}")
    result = {}
    for name, case in cases.items():
        samples = place / f"{name}.dat"
        row = measure(case, read_external_trace(samples))
        result[name] = tag_measurement({**asdict(case), **row,
                                        "deck_url": bench.relative_to(output).as_posix(),
                                        "log_url": log.relative_to(output).as_posix(),
                                        "trace_url": samples.relative_to(output).as_posix()})
    return result


def check_batch(output: Path, models: Path, executable: Path, side: str, circuit: Path,
                dimensions: dict, seed: int) -> dict:
    pair = fixed_pair(output, models, executable, side, circuit, dimensions, seed)
    checks = {}
    for label, dvin in (("negative", -10), ("positive", 10)):
        case = Case(f"control-{side}-{seed}-{label}", corner="tt_mm", dvin_mv=dvin, mismatch_seed=seed, **dimensions)
        reference, _ = simulate_pex(case, executable, models, output, circuit, internal=False)
        batched = output / pair[label]["trace_url"]
        standalone = output / reference["trace_url"]
        if file_digest(batched) != file_digest(standalone):
            raise ValueError(f"The batched waveform differs at {side}, seed {seed}, {label}")
        checks[label] = {"batched": pair[label], "standalone": reference, "trace_sha256": file_digest(batched)}
    return {"seed": seed, "stage": side, "checks": checks}


def run_campaign(args: argparse.Namespace) -> dict:
    executable = find_ngspice(args.ngspice)
    version = subprocess.run([str(executable), "--version"], capture_output=True, check=True, text=True).stdout
    if not re.search(r"\bngspice-47\b", version):
        raise ValueError("Use the original ngspice 47 mismatch engine")
    output = args.out.resolve()
    output.mkdir(parents=True)
    (output / "runs").mkdir()
    models = args.models.resolve()
    seeds = tuple(range(args.first_seed, args.first_seed + COHORT_SIZE))
    circuits = {}
    freeze = {"frozen_utc": datetime.now(timezone.utc).isoformat(), "seeds": seeds,
              "models_sha256": file_digest(models), "ngspice_sha256": file_digest(executable),
              "ngspice_version": "ngspice-47", "designs": {}}
    for side, source in (("previous", args.previous), ("current", args.current)):
        circuits[side], freeze["designs"][side] = circuit_snapshot(source.resolve(), output / "netlist" / side)
    if freeze["designs"]["previous"]["roles"] != freeze["designs"]["current"]["roles"]:
        raise ValueError("The two layouts need the same LVS role order for a matched-cohort comparison")
    write_json(output / "freeze.json", freeze)

    def control(job):
        side, seed = job
        return check_batch(output, models, executable, side, circuits[side], freeze["designs"][side]["dimensions"], seed)

    def compare(seed):
        return {"seed": seed, **{side: fixed_pair(output, models, executable, side, circuit,
                                                 freeze["designs"][side]["dimensions"], seed)
                                 for side, circuit in circuits.items()}}

    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        controls = list(pool.map(control, ((side, seed) for side in circuits for seed in REPLAY_SEEDS)))
        print(f"Matched {len(controls) * 2} batched and independent waveforms on the original cohort.", flush=True)
        samples = []
        for sample in pool.map(compare, seeds):
            samples.append(sample)
            if len(samples) % 16 == 0:
                print(f"Paired seeds measured in both layouts: {len(samples)}/{len(seeds)}", flush=True)
    report = {"schema_version": 1, "freeze": freeze, "controls": controls, "samples": samples}
    if args.diagnostic_seed is not None:
        sample = samples[seeds.index(args.diagnostic_seed)]
        witness = {"seed": sample["seed"], "dvin_mv": 10}
        for side in circuits:
            run = sample[side]["positive"]
            trace = output / run["trace_url"]
            witness[side] = {**phase_energy(trace, run), "trace_sha256": file_digest(trace)}
        report["energy_witness"] = witness
    write_json(output / "holdout.json", report)
    (output / "SHA256SUMS").write_text("".join(
        f"{file_digest(path)}  {path.relative_to(output).as_posix()}\n"
        for path in sorted(output.rglob("*")) if path.is_file() and path.name != "SHA256SUMS"), encoding="ascii", newline="\n")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--previous", type=Path, required=True, help="sealed baseline DRC/LVS/PEX output")
    parser.add_argument("--current", type=Path, required=True, help="sealed selected DRC/LVS/PEX output")
    parser.add_argument("--models", type=Path, required=True)
    parser.add_argument("--ngspice", default="ngspice")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--jobs", type=int, default=6)
    parser.add_argument("--first-seed", type=int, default=9101, help="start of the fixed 64-seed roster")
    parser.add_argument("--diagnostic-seed", type=int, help="split the selected seed's +10 mV energy by clock phase")
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    if args.first_seed <= REPLAY_SEEDS[-1]:
        parser.error("the cohort must follow the original 32 seeds")
    if args.diagnostic_seed is not None and not args.first_seed <= args.diagnostic_seed < args.first_seed + COHORT_SIZE:
        parser.error("the diagnostic seed must belong to the cohort")
    run_campaign(args)
    print(args.out / "holdout.json")


if __name__ == "__main__":
    main()
