#!/usr/bin/env python3
"""Publish checked, matched post-layout PVT and mismatch measurements."""

from __future__ import annotations

import argparse
import gzip
import json
from math import isclose
from pathlib import Path
import shutil
from statistics import mean, stdev

from publish_evidence import ReportLinks, digest, source_item
from render_report import render


CONDITIONS = ("corner", "vdd_v", "temp_c", "dvin_mv", "vcm_v", "load_ff", "step_ps")
RUN_LINKS = ("deck_url", "log_url", "trace_url")
FAILURE_CODES = {"WRONG_DECISION", "UNRESOLVED", "RESET_FAIL", "DELAY_FAIL", "ENERGY_FAIL", "PASS"}


class Evidence:
    def __init__(self, source: Path, destination: Path) -> None:
        self.source = source.resolve()
        self.destination = destination
        self.inventory = {}
        for line in source_item(self.source, "SHA256SUMS").read_text(encoding="ascii").splitlines():
            checksum, name = line.split("  ", 1)
            if name in self.inventory:
                raise ValueError(f"Duplicate source evidence entry: {name}")
            self.inventory[name] = checksum
        self.copied: dict[str, str] = {}

    def checked(self, name: str) -> Path:
        file = source_item(self.source, name)
        if digest(file) != self.inventory.get(name):
            raise ValueError(f"Evidence differs from the sealed run: {name}")
        return file

    def json(self, name: str) -> dict:
        return json.loads(self.checked(name).read_bytes())

    def copy(self, name: str, *, compress: bool = False) -> str:
        if name not in self.copied:
            original = self.checked(name)
            path = original.relative_to(self.source).as_posix()
            target = self.destination / (f"{path}.gz" if compress else path)
            target.parent.mkdir(exist_ok=True, parents=True)
            if compress:
                with target.open("wb") as packed:
                    with gzip.GzipFile(filename="", mode="wb", fileobj=packed, mtime=0, compresslevel=6) as stream:
                        with original.open("rb") as raw:
                            shutil.copyfileobj(raw, stream)
            else:
                shutil.copyfile(original, target)
            self.copied[name] = target.relative_to(self.destination.parent).as_posix()
        return self.copied[name]

    def measurement(self, row: dict) -> dict:
        if row["outcome"] not in FAILURE_CODES:
            raise ValueError(f"Unknown outcome in {row['run_id']}")
        return {**row, **{key: self.copy(row[key], compress=key == "trace_url" and not row[key].endswith(".gz"))
                          for key in RUN_LINKS}}

    def copy_netlists(self) -> dict:
        return {name: self.copy(name) for name in self.inventory if name.startswith("netlist/")}

    def decision_trace(self, row: dict) -> list[list[float]]:
        trace = self.checked(row["trace_url"])
        opened = gzip.open if trace.suffix == ".gz" else open
        clock_ns = row["clock_cross_ns"]
        sign = 1 if row["dvin_mv"] > 0 else -1
        samples = []
        with opened(trace, "rt", encoding="ascii") as file:
            names = file.readline().lower().split()
            t, p, n = (names.index(name) for name in ("time", "v(outp)", "v(outn)"))
            for line in file:
                fields = line.split()
                if not fields:
                    continue
                time = float(fields[t]) * 1e9 - clock_ns
                if -0.20 <= time <= 7.85:
                    samples.append([round(time, 6), round(sign * (float(fields[p]) - float(fields[n])), 7)])
        if len(samples) < 2:
            raise ValueError(f"No decision trace for {row['run_id']}")
        return samples


def condition(row: dict) -> tuple:
    return tuple(row[key] for key in CONDITIONS)


def without_links(data: object) -> object:
    if isinstance(data, dict):
        return {key: without_links(value) for key, value in data.items() if not key.endswith("_url") and key != "url"}
    if isinstance(data, list):
        return [without_links(item) for item in data]
    return data


def function_pass(row: dict) -> bool:
    return row["reset_ok"] and row["rails_ok"]


def run_summary(rows: list[dict], max_delay: float, max_energy: float) -> dict:
    timed = [row for row in rows if function_pass(row) and row["delay_ps"] is not None]
    slowest = max(timed, key=lambda row: row["delay_ps"], default=None)
    highest = max(rows, key=lambda row: row["energy_fj"])
    return {"total": len(rows), "correct": sum(function_pass(row) for row in rows),
            "wrong": sum(row["outcome"] == "WRONG_DECISION" for row in rows),
            "unresolved": sum(row["outcome"] == "UNRESOLVED" for row in rows),
            "reset_fail": sum(row["outcome"] == "RESET_FAIL" for row in rows),
            "pass": sum(row["outcome"] == "PASS" for row in rows),
            "delay_over": sum(row["delay_ps"] > max_delay for row in timed),
            "energy_over": sum(row["energy_fj"] > max_energy for row in rows),
            "max_delay_ps": slowest["delay_ps"] if slowest else None,
            "max_delay_run": slowest["run_id"] if slowest else None,
            "max_energy_fj": highest["energy_fj"], "max_energy_run": highest["run_id"]}


def validated_pvt(evidence: Evidence, data: dict, historical: dict, delay_limit: float, energy_limit: float) -> dict:
    original = {condition(row): row for row in historical["pvt"]}
    pairs = data["comparisons"]
    received = [condition(row["post"]) for row in pairs]
    if len(original) != 54 or len(received) != 54 or set(received) != original.keys():
        raise ValueError("PVT matrix does not match the 54 historical conditions")
    rows = []
    for pair in pairs:
        old = original[condition(pair["post"])]
        if condition(pair["pre"]) != condition(pair["post"]):
            raise ValueError(f"The paired PVT settings differ at {pair['id']}")
        rows.append({"id": pair["id"], **{key: old[key] for key in CONDITIONS},
                     "historical": {key: value for key, value in old.items() if key not in RUN_LINKS},
                     "pre": evidence.measurement(pair["pre"]), "post": evidence.measurement(pair["post"])})
    return {"comparisons": rows, "summary": {
        stage: run_summary([row[stage] for row in rows], delay_limit, energy_limit)
        for stage in ("historical", "pre", "post")}, "netlists": evidence.copy_netlists(),
        "provenance": without_links(data["provenance"]), "representative_replay": data["representative_replay"]}


def offset_stats(offsets: list[float]) -> dict:
    return {"count": len(offsets), "mean_mv": mean(offsets) if offsets else None,
            "stdev_mv": stdev(offsets) if len(offsets) > 1 else None,
            "min_mv": min(offsets, default=None), "max_mv": max(offsets, default=None)}


def mismatch_example(samples: list[dict], evidence: Evidence) -> dict | None:
    cases = [(row, key) for row in samples for key in ("negative", "positive")
             if row["post"][key]["outcome"] == "WRONG_DECISION"]
    if not cases:
        return None
    selected, key = next(((row, key) for row, key in cases if function_pass(row["pre"][key])), cases[0])
    return {"seed": selected["seed"], "dvin_mv": selected["post"][key]["dvin_mv"],
            **{stage: {"outcome": selected[stage][key]["outcome"], "samples": evidence.decision_trace(selected[stage][key])}
               for stage in ("pre", "post")}}


def validated_mismatch(evidence: Evidence, data: dict, historical: dict, delay_limit: float, energy_limit: float,
                       historical_replay: Evidence | None = None, historical_netlist_sha: str | None = None) -> dict:
    original = {row["seed"]: row["offset_mv"] for row in historical["monte_carlo"]["samples"]}
    samples = data["samples"]
    if len(samples) != 32 or {row["seed"] for row in samples} != set(range(3401, 3433)) or original.keys() != set(range(3401, 3433)):
        raise ValueError("Mismatch campaign did not reproduce the historical seed roster")
    output = []
    for sample in samples:
        seed = sample["seed"]
        sample_out = {"seed": seed, "historical_offset_mv": original[seed]}
        for stage in ("pre", "post"):
            group = sample[stage]
            points = {key: group[key] for key in ("negative", "positive")}
            for key, dvin in (("negative", -10), ("positive", 10)):
                row = points[key]
                expected = ("tt_mm", 1.8, 27, dvin, 0.95, 20, 20)
                if (condition(row), row["mismatch_seed"]) != (expected, seed):
                    raise ValueError(f"Mismatched direct test condition for seed {seed} {stage} {key}")
            public = {key: value for key, value in group.items() if key not in ("trials", "lower_witness", "upper_witness", *points)}
            public.update({key: evidence.measurement(row) for key, row in points.items()})
            for key in ("lower_witness", "upper_witness"):
                if group.get(key):
                    public[key] = evidence.measurement(group[key])
            sample_out[stage] = public
        output.append(sample_out)
    summary = {"historical": offset_stats(list(original.values()))}
    stages = ["pre", "post"]
    historical_check = None
    if historical_replay:
        replay = historical_replay.json("historical_direct.json")
        if ("ngspice-47" not in replay["simulator"] or len(replay["seeds"]) != 32
                or replay["archived_replay_sentinel"]["archived_trace_sha256_match"] is not True
                or replay["archive_overlap_replays_bit_exact"] != replay["archive_overlap_count"]
                or replay["models_sha256"] != data["provenance"]["model_selector_sha256"]
                or replay["netlist_sha256"] != historical_netlist_sha
                or digest(historical_replay.checked("netlist/strongarm.sp")) != historical_netlist_sha
                or {row["seed"] for row in replay["seeds"]} != original.keys()):
            raise ValueError("Historical direct replay does not match the original Monte Carlo campaign")
        by_seed = {row["seed"]: row for row in replay["seeds"]}
        for row in output:
            original_row = by_seed[row["seed"]]
            if original_row["archived_offset_mv"] != row["historical_offset_mv"]:
                raise ValueError(f'Archived offset differs at seed {row["seed"]}')
            points = {}
            for key, sign, dvin in (("negative", "n", -10), ("positive", "p", 10)):
                test = original_row["sides"][sign]
                if condition(test) != ("tt_mm", 1.8, 27, dvin, 0.95, 20, 20) or test["mismatch_seed"] != row["seed"]:
                    raise ValueError(f'Incorrect historical ±10 mV replay at seed {row["seed"]}')
                points[key] = historical_replay.measurement(test)
            row["historical_direct"] = {**points, "offset_mv": row["historical_offset_mv"]}
        stages.insert(0, "historical_direct")
        historical_check = {key: replay[key] for key in ("simulator", "archive_overlap_count", "archive_overlap_replays_bit_exact")}
        historical_check["sentinel"] = historical_replay.measurement(replay["archived_replay_sentinel"])
    for stage in stages:
        groups = [sample[stage] for sample in output]
        runs = [group[polarity] for group in groups for polarity in ("negative", "positive")]
        values = [row["offset_mv"] for row in groups if row["offset_mv"] is not None]
        summary[stage] = {**run_summary(runs, delay_limit, energy_limit), "offset": offset_stats(values),
                          "both_correct": sum(all(function_pass(row[key]) for key in ("negative", "positive")) for row in groups),
                          "negative_correct": sum(function_pass(row["negative"]) for row in groups),
                          "positive_correct": sum(function_pass(row["positive"]) for row in groups),
                          "below_negative": sum(value < -10 for value in values), "above_positive": sum(value > 10 for value in values)}
    binding_name = "mismatch-binding.json"
    binding = evidence.json(binding_name)
    if binding.get("match") is not True or {row["seed"] for row in binding["cases"]} != {3401, 3432}:
        raise ValueError("Mismatch model binding was not reproduced at both end seeds")
    for row in binding["cases"]:
        for key in ("log_url", "deck_url"):
            evidence.copy(row[key])
    nominal = {stage: {key: group[key] for key in ("offset_mv", "bracket_uv", "threshold_valid")}
               for stage, group in data["nominal"].items()}
    if any(not data["replay"][stage]["matches"] for stage in ("pre", "post")):
        raise ValueError("Mismatch waveform repeatability check failed")
    return {"config": data["config"], "samples": output, "summary": summary,
            "historical_netlists": historical_replay.copy_netlists() if historical_replay else {}, "netlists": evidence.copy_netlists(),
            "provenance": without_links(data["provenance"]), "binding_url": evidence.copy(binding_name),
            "device_map": data["device_map"], "nominal": nominal, "replay": without_links(data["replay"]),
            "example": mismatch_example(samples, evidence), "historical_check": historical_check}


def attach_previous(publication: dict, baseline: Evidence, physical_baseline: Path,
                    next_mismatch: dict, next_evidence: Evidence) -> None:
    prior = baseline.json("comparison.json")
    pvt, mc = publication["pvt"], publication["mismatch"]
    if (prior["source_sha256"]["physical"] != digest(physical_baseline)
            or prior["limits"] != publication["limits"] or prior["mismatch"]["config"] != mc["config"]
            or prior["mismatch"]["provenance"]["ngspice_sha256"] != mc["provenance"]["ngspice_sha256"]
            or prior["pvt"]["provenance"]["ngspice_version"] != pvt["provenance"]["ngspice_version"]
            or prior["pvt"]["provenance"]["model_selector_sha256"] != pvt["provenance"]["model_selector_sha256"]):
        raise ValueError("Previous characterization does not use the matched layout, simulator or test conditions")

    previous_pvt = {row["id"]: row["post"] for row in prior["pvt"]["comparisons"]}
    if len(previous_pvt) != 54:
        raise ValueError("Previous characterization is missing the full PVT matrix")
    for row in pvt["comparisons"]:
        reference = previous_pvt[row["id"]]
        if condition(reference) != condition(row["post"]):
            raise ValueError(f'Mismatched previous PVT stimulus at {row["id"]}')
        row["previous"] = baseline.measurement(reference)
    pvt["summary"]["previous"] = prior["pvt"]["summary"]["post"]

    prior_samples = {row["seed"]: row["post"] for row in prior["mismatch"]["samples"]}
    current_samples = {row["seed"]: row["post"] for row in next_mismatch["samples"]}
    recovered, regressed = [], []
    for sample in mc["samples"]:
        seed = sample["seed"]
        before = prior_samples[seed]
        sample["previous"] = {"offset_mv": before["offset_mv"]}
        for key in ("negative", "positive"):
            old_run, new_run = before[key], sample["post"][key]
            if (condition(old_run), old_run["mismatch_seed"]) != (condition(new_run), seed):
                raise ValueError(f'Mismatched previous local-mismatch stimulus at seed {seed}')
            sample["previous"][key] = baseline.measurement(old_run)
            event = {"seed": seed, "dvin_mv": new_run["dvin_mv"], "side": key,
                     "previous_outcome": old_run["outcome"], "current_outcome": new_run["outcome"]}
            if not function_pass(old_run) and function_pass(new_run):
                recovered.append(event)
            elif function_pass(old_run) and not function_pass(new_run):
                regressed.append(event)
    mc["summary"]["previous"] = prior["mismatch"]["summary"]["post"]
    mc["revision"] = {"recovered": recovered, "regressed": regressed,
                      "previous_nominal_mv": prior["mismatch"]["nominal"]["post"]["offset_mv"],
                      "previous_aligned_sha256": prior["mismatch"]["provenance"]["netlists"]["post_aligned"]["sha256"]}
    if recovered:
        former_example = prior["mismatch"].get("example") or {}
        event = next((row for row in recovered if (row["seed"], row["dvin_mv"]) ==
                      (former_example.get("seed"), former_example.get("dvin_mv"))), recovered[0])
        seed, key = event["seed"], event["side"]
        old_run, new_run = prior_samples[seed][key], current_samples[seed][key]
        mc["example"] = {"seed": seed, "dvin_mv": event["dvin_mv"], "kind": "recovered",
                         "pre": {"outcome": old_run["outcome"], "samples": baseline.decision_trace(old_run)},
                         "post": {"outcome": new_run["outcome"], "samples": next_evidence.decision_trace(new_run)}}
    publication["source_sha256"]["previous"] = baseline.inventory["comparison.json"]


def attach_cohort(publication: dict, evidence: Evidence, physical_paths: dict[str, Path],
                  name: str, seeds: range, baseline: Evidence | None = None) -> None:
    data = evidence.json("holdout.json")
    freeze = evidence.json("freeze.json")
    provenance = publication["mismatch"]["provenance"]
    seeds = list(seeds)
    if (data.get("schema_version") != 1 or data["freeze"] != freeze or freeze["seeds"] != seeds
            or set(seeds) & {row["seed"] for row in publication["mismatch"]["samples"]}
            or freeze["models_sha256"] != provenance["model_selector_sha256"]
            or freeze["ngspice_sha256"] != provenance["ngspice_sha256"]):
        raise ValueError("The independent cohort, model or simulator does not match the release")
    aligned_hashes = {"previous": publication["mismatch"]["revision"]["previous_aligned_sha256"],
                      "current": provenance["netlists"]["post_aligned"]["sha256"]}
    for side, path in physical_paths.items():
        design = freeze["designs"][side]
        physical = json.loads(path.read_bytes())
        extracted = source_item(path.parent, physical["pex"]["netlist_url"])
        nominal = physical["comparisons"][0]["pre"]
        if (design["physical_sha256"] != digest(path) or design["pex_sha256"] != digest(extracted)
                or design["pex_sha256"] != digest(evidence.checked(f"netlist/{side}/strongarm.pex.spice"))
                or design["dimensions"] != {key: nominal[key] for key in ("win_um", "wtail_um")}
                or design["aligned_sha256"] != aligned_hashes[side]
                or design["aligned_sha256"] != digest(evidence.checked(design["aligned_url"]))):
            raise ValueError(f"The frozen layout differs from the published {side} design")

    polarities = {"negative": -10, "positive": 10}

    def checked_measurement(row: dict, side: str, seed: int, key: str) -> dict:
        expected = ("tt_mm", 1.8, 27, polarities[key], 0.95, 20, 20)
        dimensions = freeze["designs"][side]["dimensions"]
        if ((condition(row), row["mismatch_seed"]) != (expected, seed)
                or any(row[key] != value for key, value in dimensions.items())):
            raise ValueError(f"Incorrect independent run settings at {side}, seed {seed}, {key}")
        return evidence.measurement(row)

    controls = data["controls"]
    if len(controls) != 4 or {(row["stage"], row["seed"]) for row in controls} != {
            (side, seed) for side in physical_paths for seed in (3401, 3432)}:
        raise ValueError("Missing independent-transient controls for the batched tests")
    original_samples = {row["seed"]: row for row in publication["mismatch"]["samples"]}
    public_controls = []
    for row in controls:
        checks = {}
        original_stage = "previous" if row["stage"] == "previous" else "post"
        for key in polarities:
            check = row["checks"][key]
            checks[key] = {"trace_sha256": check["trace_sha256"]}
            for mode in ("batched", "standalone"):
                trace = evidence.checked(check[mode]["trace_url"])
                if digest(trace) != check["trace_sha256"]:
                    raise ValueError("The control waveforms are not byte identical")
                checks[key][mode] = checked_measurement(check[mode], row["stage"], row["seed"], key)
            archived = original_samples[row["seed"]][original_stage][key]
            archived_trace = source_item(evidence.destination.parent, archived["trace_url"])
            if gzip.decompress(archived_trace.read_bytes()) != trace.read_bytes():
                raise ValueError("The independent control does not reproduce the published fixed-seed waveform")
        public_controls.append({"seed": row["seed"], "stage": row["stage"], "checks": checks})

    if [row["seed"] for row in data["samples"]] != seeds:
        raise ValueError("Missing or reordered independent seeds")
    if baseline:
        archived_samples = baseline.json("comparison.json")["holdout"]["samples"]
        if [row["seed"] for row in archived_samples] != seeds:
            raise ValueError("The regression cohort differs from the previous independent release")
        for archived, repeated in zip(archived_samples, data["samples"], strict=True):
            for key in polarities:
                old = baseline.checked(archived["current"][key]["trace_url"])
                replay = evidence.checked(repeated["previous"][key]["trace_url"])
                if gzip.decompress(old.read_bytes()) != replay.read_bytes():
                    raise ValueError(f'The previous layout waveform differs at seed {archived["seed"]}, {key}')
    samples = []
    changes = {"recovered": [], "regressed": []}
    for row in data["samples"]:
        seed = row["seed"]
        measured = {side: {key: checked_measurement(row[side][key], side, seed, key) for key in polarities}
                    for side in physical_paths}
        for key, dvin in polarities.items():
            old, new = measured["previous"][key], measured["current"][key]
            if function_pass(old) != function_pass(new):
                changes["recovered" if function_pass(new) else "regressed"].append({
                    "seed": seed, "dvin_mv": dvin, "side": key,
                    "previous_outcome": old["outcome"], "current_outcome": new["outcome"]})
        samples.append({"seed": seed, **measured})

    summary = {}
    for side in physical_paths:
        pairs = [row[side] for row in samples]
        summary[side] = run_summary([pair[key] for pair in pairs for key in polarities],
                                    publication["limits"]["max_delay_ps"], publication["limits"]["max_energy_fj"])
        summary[side].update({f"{key}_correct": sum(function_pass(pair[key]) for pair in pairs) for key in polarities})
        summary[side]["both_correct"] = sum(all(function_pass(pair[key]) for key in polarities) for pair in pairs)
    example = None
    if changes["recovered"]:
        event = changes["recovered"][0]
        sample = next(row for row in data["samples"] if row["seed"] == event["seed"])
        example = {"seed": event["seed"], "dvin_mv": event["dvin_mv"], "kind": "recovered"}
        for side, stage in (("previous", "pre"), ("current", "post")):
            run = sample[side][event["side"]]
            example[stage] = {"outcome": run["outcome"], "samples": evidence.decision_trace(run)}
    cohort = {"summary": summary, "samples": samples, "revision": changes,
              "freeze_url": evidence.copy("freeze.json"), "netlists": evidence.copy_netlists(),
              "controls": public_controls, "example": example}
    if baseline:
        witness = data["energy_witness"]
        if (witness["seed"], witness["dvin_mv"]) != (9129, 10):
            raise ValueError("Missing the original +10 mV energy diagnostic")
        original = next(row for row in data["samples"] if row["seed"] == witness["seed"])
        for side in physical_paths:
            run = original[side]["positive"]
            phases = witness[side]
            if (digest(evidence.checked(run["trace_url"])) != phases["trace_sha256"]
                    or phases["total_fj"] != run["energy_fj"]
                    or not isclose(phases["evaluate_fj"] + phases["recharge_fj"], run["energy_fj"], abs_tol=1e-5)):
                raise ValueError(f"The energy breakdown differs from its waveform for the {side} layout")
        cohort["energy_witness"] = witness
    publication[name] = cohort
    publication["source_sha256"][name] = evidence.inventory["holdout.json"]


def publish(pvt: Path, mismatch: Path, docs: Path, historical_mismatch: Path | None = None,
            previous: Path | None = None, holdout: Path | None = None, retest: Path | None = None) -> None:
    docs = docs.resolve()
    destination = docs / "post-layout"
    front = source_item(docs, "evidence/results.json")
    original = json.loads(front.read_bytes())
    data = docs / "physical-evidence"
    physical_path = source_item(data, "physical.json")
    physical = json.loads(physical_path.read_bytes())
    pvt_archive = Evidence(pvt, destination / "pvt")
    mc_archive = Evidence(mismatch, destination / "mismatch")
    historic_archive = Evidence(historical_mismatch, destination / "historical-mismatch") if historical_mismatch else None
    limits = {key: original["config"][key] for key in ("max_delay_ps", "max_energy_fj")}
    args = (original, *limits.values())
    pvt_data = pvt_archive.json("pvt.json")
    mismatch_data = mc_archive.json("mismatch.json")
    pvt_proof, mc_proof = pvt_data["provenance"], mismatch_data["provenance"]
    extracted_sha = digest(source_item(data, physical["pex"]["netlist_url"]))
    if (pvt_proof["physical_report_sha256"] != mc_proof["physical_json_sha256"]
            or pvt_proof["physical_report_sha256"] != digest(physical_path)
            or pvt_proof["pex_sha256"] != mc_proof["netlists"]["post_original"]["sha256"]
            or pvt_proof["pex_sha256"] != extracted_sha
            or pvt_proof["schematic_sha256"] != mc_proof["netlists"]["pre"]["sha256"]
            or pvt_proof["schematic_sha256"] != physical["layout"]["schematic_sha256"]
            or pvt_proof["model_selector_sha256"] != mc_proof["model_selector_sha256"]
            or pvt_proof["model_selector_sha256"] != original["project"]["model_sha256"]):
        raise ValueError("Characterization differs from the released layout, schematic, or model")
    destination.mkdir(exist_ok=False)
    matrix = validated_pvt(pvt_archive, pvt_data, *args)
    historic_digest = digest(source_item(front.parent, "netlist/strongarm.sp")) if historic_archive else None
    mc = validated_mismatch(mc_archive, mismatch_data, *args, historical_replay=historic_archive,
                            historical_netlist_sha=historic_digest)
    publication = {"source_sha256": {"pvt": pvt_archive.inventory["pvt.json"], "mismatch": mc_archive.inventory["mismatch.json"],
                                      "physical": digest(physical_path), "historical": digest(front)},
                   "limits": limits, "pvt": matrix, "mismatch": mc}
    if historic_archive:
        publication["source_sha256"]["historical_direct"] = historic_archive.inventory["historical_direct.json"]
    old = source_item(data, "initial/physical.json")
    baseline = Evidence(previous, destination / "previous") if previous else None
    if baseline:
        attach_previous(publication, baseline, old, mismatch_data, mc_archive)
    layouts = {"previous": old, "current": physical_path}
    if retest:
        attach_cohort(publication, Evidence(retest, destination / "retest"), layouts, "retest", range(9101, 9165), baseline)
    if holdout:
        first = 10101 if retest else 9101
        attach_cohort(publication, Evidence(holdout, destination / "holdout"), layouts, "holdout", range(first, first + 64))
    comparison = destination / "comparison.json"
    comparison.write_text(json.dumps(publication, ensure_ascii=False, allow_nan=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    inventory = [file for file in sorted(destination.rglob("*")) if file.is_file()]
    (destination / "SHA256SUMS").write_text("".join(f"{digest(file)}  {file.relative_to(destination).as_posix()}\n" for file in inventory),
                                            encoding="ascii", newline="\n")
    phase = source_item(data, "energy-breakdown.json")
    preview = docs / "index.characterization-check.html"
    render(original, front, preview, physical=(physical, physical_path), baseline=(json.loads(old.read_bytes()), old),
           analysis=(json.loads(phase.read_bytes()), phase), focus="ss-n", validation=(publication, comparison))
    links = ReportLinks()
    links.feed(preview.read_text(encoding="utf-8"))
    for link in links.local_files:
        source_item(docs, link)
    preview.replace(docs / "index.html")
    print(f"Published {len(inventory)} characterization files and verified {len(links.local_files)} report links.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pvt", type=Path, required=True)
    parser.add_argument("--mismatch", type=Path, required=True)
    parser.add_argument("--docs", type=Path, required=True)
    parser.add_argument("--historical-mismatch", type=Path, help="optional direct ±10 mV replay of the historical ngspice 47 campaign")
    parser.add_argument("--previous", type=Path, help="sealed previous release characterization directory")
    parser.add_argument("--holdout", type=Path, help="sealed independent Monte Carlo cohort")
    parser.add_argument("--retest", type=Path, help="sealed replay of the previous independent cohort with the seed 9129 diagnostic")
    args = parser.parse_args()
    if args.holdout and not args.previous:
        parser.error("--holdout requires --previous")
    if args.retest and not (args.previous and args.holdout):
        parser.error("--retest requires --previous and a new --holdout cohort")
    publish(args.pvt, args.mismatch, args.docs, args.historical_mismatch, args.previous, args.holdout, args.retest)


if __name__ == "__main__":
    main()
