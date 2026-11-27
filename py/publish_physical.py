#!/usr/bin/env python3
"""Add a checked physical verification bundle to the offline workbench."""

from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import shutil
import sys

from publish_evidence import ReportLinks, source_item
from render_report import render


CONDITIONS = ("corner", "vdd_v", "temp_c", "dvin_mv", "vcm_v", "load_ff")


def evidence_urls(data: object) -> set[str]:
    if isinstance(data, dict):
        return {path for key, value in data.items() for path in
                ({value} if key.endswith("_url") and isinstance(value, str) else evidence_urls(value))}
    if isinstance(data, list):
        return set().union(*(evidence_urls(item) for item in data))
    return set()


def validate(data: dict) -> None:
    if data["drc"]["status"] != "PASS" or data["drc"]["violations"] != 0:
        raise ValueError("Published layout requires a completed zero-violation DRC check")
    if data["lvs"]["status"] != "PASS":
        raise ValueError("Published layout requires a matching LVS report")
    if min(data["pex"]["resistors"], data["pex"]["capacitors"]) <= 0:
        raise ValueError("Published RC extraction requires measured resistors and capacitors")
    comparisons = data["comparisons"]
    if not comparisons:
        raise ValueError("No recorded pre/post comparison")
    for row in comparisons:
        for field in CONDITIONS:
            if not row["pre"][field] == row["post"][field] == row[field]:
                raise ValueError(f"Mismatched test condition {field} in {row['id']}")
    if {row["dvin_mv"] > 0 for row in comparisons} != {False, True}:
        raise ValueError("Both differential input polarities are required")


def archive(source: Path, destination: Path) -> tuple[dict, Path, int]:
    source = source.resolve()
    original = source_item(source, "physical.json")
    data = json.loads(original.read_bytes())
    validate(data)
    inventory = {}
    for line in source_item(source, "SHA256SUMS").read_text(encoding="ascii").splitlines():
        checksum, name = line.split("  ", 1)
        path = source_item(source, name)
        if name in inventory or sha256(path.read_bytes()).hexdigest() != checksum:
            raise ValueError(f"Physical evidence differs from the extraction batch: {name}")
        inventory[name] = path
    missing = (evidence_urls(data) | {"physical.json"}) - inventory.keys()
    if missing:
        raise ValueError(f"Physical archive omits linked evidence: {sorted(missing)}")
    destination.mkdir(exist_ok=False)
    for file in inventory.values():
        target = destination / file.relative_to(source)
        target.parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(file, target)
    manifest = "".join(f"{sha256(path.read_bytes()).hexdigest()}  {path.relative_to(destination).as_posix()}\n"
                       for path in sorted(destination.rglob("*")) if path.is_file())
    (destination / "SHA256SUMS").write_text(manifest, encoding="utf-8", newline="\n")
    return data, destination / original.name, len(inventory)


def publish(source: Path, docs: Path, initial: Path | None = None) -> None:
    docs = docs.resolve()
    front = source_item(docs, "evidence/results.json")
    destination = docs / "physical-evidence"
    data, physical_json, count = archive(source, destination)
    baseline = None
    if initial is not None:
        old_data, old_json, initial_count = archive(initial, destination / "initial")
        old_cases = {row["id"]: row for row in old_data["comparisons"]}
        for row in data["comparisons"]:
            if any(row[field] != old_cases[row["id"]][field] for field in CONDITIONS):
                raise ValueError(f"Layout revisions do not use matched conditions in {row['id']}")
        baseline = old_data, old_json
        count += initial_count
    index = docs / "index.html"
    preview = docs / "index.physical-check.html"
    render(json.loads(front.read_bytes()), front, preview, physical=(data, physical_json), baseline=baseline)
    links = ReportLinks()
    links.feed(preview.read_text(encoding="utf-8"))
    for path in links.local_files:
        source_item(docs, path)
    preview.replace(index)
    print(f"Published {count} physical evidence files, verified {len(links.local_files)} report links.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="verified physical result directory")
    parser.add_argument("--docs", required=True, type=Path, help="existing front-end workbench docs directory")
    parser.add_argument("--baseline", type=Path, help="optional initial layout result directory")
    args = parser.parse_args()
    try:
        publish(args.source, args.docs, args.baseline)
    except (OSError, TypeError, ValueError, KeyError) as error:
        print(f"PHYSICAL_PUBLICATION_ERROR: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
