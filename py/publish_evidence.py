#!/usr/bin/env python3
"""Publish verified measurements and a compact set of original SPICE artifacts."""

from __future__ import annotations

import argparse
import csv
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import shutil
import sys
from urllib.parse import unquote, urlsplit

from render_report import render


RECORD_SECTIONS = ("pvt", "headroom", "sensitivity", "convergence", "waveforms")
RUN_LINKS = ("trace_url", "log_url", "deck_url")


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_item(root: Path, name: str) -> Path:
    path = (root / name).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError(f"Invalid evidence path: {name}")
    return path


def raw_cases(data: dict) -> list[dict]:
    """Keep nominal/slow waveforms, voltage bounds, convergence, and bracket witnesses."""
    chosen = [*data["waveforms"], *data["headroom"], *data["convergence"]]
    baseline = next(row for row in data["sizing"] if row["baseline"])
    chosen.extend(run for run in baseline["runs"] if run["corner"] == "tt")
    worst_edges = sorted(data["monte_carlo"]["samples"], key=lambda row: row["offset_mv"])
    brackets = [*data["offset"], worst_edges[0], worst_edges[-1]]
    for bracket in brackets:
        for key in ("lower_mv", "upper_mv"):
            chosen.append(next(run for run in bracket["runs"] if run["dvin_mv"] == bracket[key]))
    chosen.append(data["monte_carlo"]["samples"][0]["runs"][0])
    chosen.append(data["monte_carlo"]["replay"])
    chosen.extend(next(row for row in data["sensitivity"] if row["axis"] == axis and predicate(row))
                  for axis, predicate in (("common_mode", lambda row: row["vcm_v"] == 0.7),
                                          ("input_delta", lambda row: abs(row["dvin_mv"]) == 0.05),
                                          ("load", lambda row: row["load_ff"] == 80)))
    return chosen


def retain_links(value: object, files: set[str]) -> None:
    if isinstance(value, dict):
        for key in RUN_LINKS:
            if key in value and value[key] not in files:
                del value[key]
        for child in value.values():
            retain_links(child, files)
    elif isinstance(value, list):
        for child in value:
            retain_links(child, files)


def copy_csv(source: Path, target: Path, files: set[str]) -> None:
    """Keep every measured value while blanking links outside the public archive."""
    with source.open(encoding="utf-8-sig", newline="") as in_file, target.open("w", encoding="utf-8-sig", newline="") as out_file:
        reader = csv.DictReader(in_file)
        writer = csv.DictWriter(out_file, fieldnames=reader.fieldnames)
        writer.writeheader()
        for row in reader:
            for key in RUN_LINKS:
                if row.get(key) not in files and key in row:
                    row[key] = ""
            writer.writerow(row)


class ReportLinks(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.local_files: set[str] = set()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        for name, value in attrs:
            if name in {"href", "src"} and value and not value.startswith("#"):
                url = urlsplit(value)
                if not url.scheme and not url.netloc:
                    self.local_files.add(unquote(url.path))


def publish(source: Path, docs: Path, crosscheck: Path | None) -> None:
    source, docs = source.resolve(), docs.resolve()
    original_sums = dict((name, checksum) for checksum, name in
                         (line.split("  ", 1) for line in (source / "SHA256SUMS").read_text(encoding="utf-8").splitlines()))
    measured_json = source_item(source, "results.json")
    measured_digest = digest(measured_json)
    if original_sums.get("results.json") != measured_digest:
        raise ValueError("Measured results.json does not match its original SHA-256")
    data = json.loads(measured_json.read_bytes())
    traced = raw_cases(data)
    shown = [row for section in RECORD_SECTIONS for row in data[section]]
    files = {row[key] for row in shown for key in ("log_url", "deck_url")}
    files.update(row[key] for row in traced for key in RUN_LINKS)
    files.update(entry["url"] for entry in data["artifacts"] if entry["url"] not in {"results.json", "SHA256SUMS"})
    verified = []
    for name in sorted(files):
        path = source_item(source, name)
        if original_sums.get(name) != digest(path):
            raise ValueError(f"Measured evidence hash mismatch: {name}")
        verified.append((name, path))

    output = docs / "evidence"
    docs.mkdir(parents=True, exist_ok=True)
    output.mkdir(exist_ok=False)
    for name, path in verified:
        target = output / name
        target.parent.mkdir(parents=True, exist_ok=True)
        if path.suffix == ".csv":
            copy_csv(path, target, files)
        else:
            shutil.copyfile(path, target)

    retain_links(data, files)
    trace_count = len({row["trace_url"] for row in traced})
    data["publication"] = {"source_results_sha256": measured_digest, "published_waveforms": trace_count}
    data["definitions"].append(f"公开证据包保留全部数值表和 {trace_count} 份原始波形。表内的原始采样链接仅对应已归档波形，其他波形可按 README 的命令重新生成。")
    if crosscheck is not None:
        destination = output / "measure-crosscheck"
        destination.mkdir()
        for name in ("compare.json", "tt-p-native.sp", "tt-n-native.sp", "tt-p-native.log", "tt-n-native.log"):
            path = source_item(crosscheck.resolve(), name)
            shutil.copyfile(path, destination / name)
        data["artifacts"].append({"label": "独立 ngspice 测量", "url": "measure-crosscheck/compare.json"})
    summary_path = output / "results.json"
    summary_path.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    manifest = "".join(f"{digest(path)}  {path.relative_to(output).as_posix()}\n"
                       for path in sorted(output.rglob("*")) if path.is_file())
    (output / "SHA256SUMS").write_text(manifest, encoding="utf-8", newline="\n")

    report = docs / "index.html"
    render(data, summary_path, report)
    links = ReportLinks()
    links.feed(report.read_text(encoding="utf-8"))
    for name in links.local_files:
        source_item(docs, name)
    (docs / ".nojekyll").touch()
    print(f"Published {trace_count} unchanged waveforms and verified {len(links.local_files)} HTML file links.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="complete characterized results directory")
    parser.add_argument("--docs", type=Path, required=True, help="destination with a fresh evidence directory")
    parser.add_argument("--crosscheck", type=Path, help="optional native ngspice measurement archive")
    args = parser.parse_args()
    try:
        publish(args.source, args.docs, args.crosscheck)
    except (OSError, ValueError, KeyError, StopIteration) as error:
        print(f"PUBLISH_ERROR: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
