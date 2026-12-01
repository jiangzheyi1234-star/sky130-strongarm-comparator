#!/usr/bin/env python3
"""Publish the frozen PEX rehearsal data and its zero-differential witness."""

from __future__ import annotations

import argparse
from math import isclose
from pathlib import Path
import re
import shutil

from characterize import write_csv, write_json
from publish_characterization import Evidence
from publish_evidence import digest, source_item


PRIVATE_PATH = re.compile(rb"[A-Za-z]:[\\/]|/(?:home|Users|mnt|workspace|tmp)/|file://", re.IGNORECASE)


def public_wave(trace: Path, row: dict) -> dict:
    origin = row["clock_cross_ns"]
    with trace.open(encoding="ascii") as stream:
        expected = ["time", "v(clk)", "v(outp)", "v(outn)", "i(vsup)"]
        if stream.readline().split() != expected:
            raise ValueError("Unexpected PEX waveform columns")
        samples = []
        for line in stream:
            seconds, clk, outp, outn, _ = map(float, line.split())
            time = seconds * 1e9 - origin
            if -0.25 <= time <= 9.5:
                samples.append((round(time, 6), round(clk, 7), round(outp, 7), round(outn, 7)))
    if len(samples) < 2:
        raise ValueError("Missing diagnostic waveform samples")
    time, clk, outp, outn = map(list, zip(*samples))
    return {"id": row["run_id"], "title": "TT · 0 mV", "vdd_v": row["vdd_v"], "time_ns": time,
            "clock_cross_ns": 0, "decision_cross_ns": row["decision_cross_ns"] - origin,
            "signals": {"clk": clk, "outp": outp, "outn": outn}}


def publish(source: Path, docs: Path) -> None:
    docs = docs.resolve()
    destination = docs / "engineering/bench"
    archive = Evidence(source, destination)
    data = archive.json("bench.json")
    provenance = data["provenance"]
    pex_name = "physical-evidence/strongarm.pex.spice"
    original_pex = archive.checked(provenance["pex_url"])
    if (provenance["pex_sha256"] != digest(original_pex)
            or provenance["pex_sha256"] != digest(source_item(docs, pex_name))
            or provenance["physical_report_sha256"] != digest(source_item(docs, "physical-evidence/physical.json"))):
        raise ValueError("Rehearsal is not bound to the published physical release")

    rows = data["runs"]
    ids = {row["run_id"] for row in rows}
    if len(ids) != len(rows) or any(not re.fullmatch(r"[a-z0-9-]+", name) for name in ids):
        raise ValueError("Invalid or duplicate rehearsal run ID")
    qualification = [row for row in rows if row["purpose"] == "qualification"]
    if data["qualification"] != {"passed": sum(row["outcome"] == "PASS" for row in qualification),
                                  "total": len(qualification)}:
        raise ValueError("Rehearsal qualification summary differs from measured runs")
    witnesses = [row for row in rows if row["corner"] == "tt" and row["dvin_mv"] == 0
                 and row["purpose"] == "offset"]
    if len(witnesses) != 1 or witnesses[0]["outcome"] != "ENERGY_FAIL":
        raise ValueError("Missing the TT zero-differential energy witness")
    witness = witnesses[0]
    if any(not isclose(row["evaluation_energy_fj"] + row["reset_energy_fj"], row["energy_fj"], abs_tol=1e-6)
           for row in rows):
        raise ValueError("Clock-phase energy differs from the cycle energy")

    waveform_file = archive.checked(witness["trace_url"])
    waveform = public_wave(waveform_file, witness)
    logs = []
    for row in rows:
        log = archive.checked(row["log_url"])
        if PRIVATE_PATH.search(log.read_bytes()):
            raise ValueError(f"Unexpected path in simulation log: {row['run_id']}")
        relative = f"runs/{row['run_id']}/simulation.txt"
        logs.append((log, relative))
        row["log_url"] = relative
        del row["deck_url"], row["launcher_url"]
        if row is not witness:
            del row["trace_url"]

    provenance["pex_url"] = f"../../{pex_name}"
    provenance["source_result_sha256"] = archive.inventory["bench.json"]
    data["diagnostic_run_id"] = witness["run_id"]
    data["diagnostic_waveform"] = waveform
    destination.mkdir(exist_ok=False, parents=True)
    for log, relative in logs:
        target = destination / relative
        target.parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(log, target)
    shutil.copyfile(waveform_file, destination / witness["trace_url"])
    write_csv(destination / "bench.csv", rows)
    write_json(destination / "bench.json", data)
    inventory = sorted(file for file in destination.rglob("*") if file.is_file())
    (destination / "SHA256SUMS").write_text(
        "".join(f"{digest(file)}  {file.relative_to(destination).as_posix()}\n" for file in inventory),
        encoding="ascii", newline="\n")
    print(f"Published {len(inventory)} checked rehearsal files to {destination}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="sealed output directory of rehearse_bench.py")
    parser.add_argument("--docs", type=Path, default=Path(__file__).resolve().parents[1] / "docs")
    args = parser.parse_args()
    publish(args.source, args.docs)


if __name__ == "__main__":
    main()
