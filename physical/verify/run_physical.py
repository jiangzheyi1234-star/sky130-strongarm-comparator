#!/usr/bin/env python3
"""Run Magic DRC/PEX, Netgen LVS and paired StrongARM transient simulations."""

from __future__ import annotations

import argparse
from dataclasses import asdict
import hashlib
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "py"))
from characterize import (BAD_LOG, COLUMNS, Case, Trace, deck, measure, read_trace,
                          simulate, waveform, write_json)


TOP = "strongarm"
PORTS = ("inp", "inn", "clk", "outp", "outn", "vdd", "vss")
WIN = 4.0
WTAIL = 4.5
WDELTA = 0.0


def file_digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def spice_statements(text: str):
    """Yield records with their continuation lines joined."""
    statement = ""
    for line in text.splitlines():
        value = line.strip()
        if not value or value.startswith("*"):
            continue
        if value.startswith("+"):
            statement += " " + value[1:].strip()
        else:
            if statement:
                yield statement
            statement = value
    if statement:
        yield statement


def schematic_lvs(source: Path, destination: Path) -> None:
    """Resolve the measured schematic instances into Netgen-readable dimensions."""
    entries = list(spice_statements(source.read_text(encoding="utf-8")))
    header = entries[0].split()
    if header[:2] != [".subckt", TOP] or tuple(header[2:9]) != PORTS or header[9] != "params:":
        raise ValueError("source subcircuit declaration differs from the characterization")
    params = {key: float(value) for key, value in (item.split("=", 1) for item in header[10:])}
    params.update(win=WIN, wtail=WTAIL, wdelta=WDELTA)
    params.update({"win+wdelta/2": WIN + WDELTA / 2, "win-wdelta/2": WIN - WDELTA / 2})
    circuit = ["* LVS reference derived from spice/strongarm.sp at measured dimensions",
               f".subckt {TOP} {' '.join(PORTS)}"]
    for entry in entries[1:-1]:
        if not entry.lower().startswith("x"):
            raise ValueError(f"unexpected device in the schematic: {entry}")
        circuit.append(re.sub(r"\{([^{}]+)\}", lambda match: f"{params[match[1]]:g}", entry))
    if len(circuit) != 13 or entries[-1].lower() not in (".ends", ".ends strongarm"):
        raise ValueError("source comparator must have 11 MOS instances")
    destination.write_text("\n".join([*circuit, f".ends {TOP}", ""]), encoding="ascii")


def ngspice_size(value: str) -> float:
    match = re.fullmatch(r"([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?)(meg|[tgkmunpf])?", value, re.I)
    if match is None:
        raise ValueError(f"unsupported extracted value {value}")
    multipliers = {None: 1, "t": 1e12, "g": 1e9, "meg": 1e6, "k": 1e3, "m": 1e-3, "u": 1e-6,
                   "n": 1e-9, "p": 1e-12, "f": 1e-15}
    return float(match[1]) * multipliers[match[2].lower() if match[2] is not None else None]


def extracted_inventory(path: Path, expected_rc: bool) -> dict:
    statements = list(spice_statements(path.read_text(encoding="ascii")))
    declarations = [row.lower().split() for row in statements if row.lower().startswith(".subckt ")]
    if declarations != [[".subckt", TOP, *PORTS]]:
        raise ValueError(f"unexpected extracted subcircuit or pin order: {declarations}")
    mosfet = [row.split() for row in statements if row.startswith(("x", "X"))]
    sizes = {}
    for instance in mosfet:
        if instance[5] not in {f"sky130_fd_pr__{name}_01v8" for name in ("nfet", "pfet")}:
            raise ValueError(f"unexpected model {instance[5]} in {path.name}")
        params = dict(arg.lower().split("=", 1) for arg in instance[6:] if "=" in arg)
        key = (instance[5], round(ngspice_size(params["w"]), 6), round(ngspice_size(params["l"]), 6))
        sizes[key] = sizes.get(key, 0) + 1
        if expected_rc and any(ngspice_size(params.get(key, "0")) <= 0 for key in ("ad", "as", "pd", "ps")):
            raise ValueError(f"missing device junction geometry for {instance[0]}")
    expected = {("sky130_fd_pr__nfet_01v8", WIN, 0.18): 2, ("sky130_fd_pr__nfet_01v8", WTAIL, 0.15): 1,
                ("sky130_fd_pr__nfet_01v8", 1.5, 0.15): 2, ("sky130_fd_pr__pfet_01v8", 1.8, 0.15): 2,
                ("sky130_fd_pr__pfet_01v8", 1.2, 0.15): 4}
    if sizes != expected:
        raise ValueError(f"unexpected model geometry in {path.name}: {sizes}")
    resistors = [ngspice_size(row.split()[3]) for row in statements if row.startswith(("r", "R"))]
    capacitors = [ngspice_size(row.split()[3]) for row in statements if row.startswith(("c", "C"))]
    if expected_rc and (not resistors or not capacitors):
        raise ValueError("netlist lacks explicit resistors or capacitors")
    if any(not math.isfinite(value) or value <= 0 for value in resistors) or any(
            not math.isfinite(value) or value < 0 for value in capacitors):
        raise ValueError("invalid parasitic value")
    active_capacitors = sum(value > 0 for value in capacitors)
    if expected_rc and not active_capacitors:
        raise ValueError("netlist contains only zero-valued capacitances")
    return {"devices": len(mosfet), "resistors": len(resistors), "capacitors": active_capacitors,
            "zero_capacitors": len(capacitors) - active_capacitors,
            "largest_resistor_ohm": max(resistors, default=None),
            "largest_capacitor_ff": max(capacitors) * 1e15 if capacitors else None}


def run_command(command: list[str], place: Path, log: str, *, env=None, timeout=120, input_text=None):
    result = subprocess.run(command, cwd=place, input=input_text, capture_output=True, check=False,
                            text=True, encoding="utf-8", errors="replace", env=env, timeout=timeout)
    transcript = result.stdout + result.stderr
    (place / log).write_text(transcript, encoding="utf-8", newline="\n")
    if result.returncode:
        raise ValueError(f"{command[0]} exited {result.returncode}. See {place / log}")
    return transcript


def netgen_pass(path: Path) -> bool:
    text = path.read_text(encoding="utf-8", errors="replace").lower()
    return ("circuits match uniquely" in text or "netlists match uniquely" in text) and not any(
        signal in text for signal in ("property errors were found", "do not match", "with port errors", "port mismatch"))


def seal_output(out: Path, result: dict, pdk: Path) -> None:
    """Record publishable, hash-checked evidence without absolute host paths."""
    for name in ("magic.log", "netgen.log", "pex.log", "drc.rpt", "lvs.rpt"):
        log = out / name
        text = log.read_text(encoding="utf-8")
        portable = text.replace(str(pdk), "<PDK_ROOT>/sky130A").replace(str(ROOT), "<WORKSPACE>")
        if portable != text:
            log.write_text(portable, encoding="utf-8", newline="\n")
    report = (out / "lvs.rpt").read_text(encoding="utf-8")
    totals = re.findall(r"Number of nets:\s*(\d+)\s*\|Number of nets:\s*(\d+)", report)
    if not totals or totals[-1][0] != totals[-1][1]:
        raise ValueError("cannot confirm the equal LVS net count")
    result["lvs"].update(nets=int(totals[-1][0]), pins=list(PORTS))
    result["pex"]["resistance_url"] = "strongarm.res.ext"
    write_json(out / "physical.json", result)
    files = [out / name for name in ("physical.json", "strongarm.mag", "strongarm.gds", "drc.rpt", "magic.log",
             "lvs.rpt", "netgen.log", "schematic.lvs.spice", "layout.lvs.spice", "pex.log", "strongarm.res.ext",
             "strongarm.pex.spice", "netlist/strongarm.sp")]
    files += [out / result["layout"][key] for key in ("svg_url", "generator_url") if key in result["layout"]]
    for pair in result["comparisons"]:
        for side in ("pre", "post"):
            files.extend(out / pair[side][key] for key in ("trace_url", "log_url", "deck_url"))
    (out / "SHA256SUMS").write_text("".join(f"{file_digest(path)}  {path.relative_to(out).as_posix()}\n"
                                          for path in sorted(files)), encoding="ascii", newline="\n")


def read_external_trace(path: Path) -> Trace:
    columns = [[] for _ in range(5)]
    with path.open(encoding="ascii") as f:
        names = tuple(f.readline().lower().split())
        if names != (*COLUMNS[:4], COLUMNS[-1]):
            raise ValueError(f"unexpected output-only waveform columns {names}")
        for line in f:
            row = [float(value) for value in line.split()]
            if len(row) != len(columns) or not all(math.isfinite(value) for value in row):
                raise ValueError("invalid post-layout trace sample")
            for samples, value in zip(columns, row):
                samples.append(value)
    time, clk, outp, outn, current = columns
    if len(time) < 100 or time[-1] < 45.9e-9 or any(b <= a for a, b in zip(time, time[1:])):
        raise ValueError("incomplete post-layout trace or nonmonotonic time")
    return Trace(time, clk, outp, outn, [], [], current)


def simulate_pex(case: Case, executable: Path, model: Path, output: Path, netlist: Path, internal: bool):
    place = output / "runs" / case.run_id
    place.mkdir(parents=True)
    text = deck(case, model, netlist, place)
    text, count = re.subn(r"(Xcmp inp inn clk outp outn vdd 0 strongarm) win=[^\n]+", r"\1", text)
    if count != 1:
        raise ValueError("failed to connect extracted subcircuit to the common bench")
    if not internal:
        text = text.replace(" v(xcmp.dinp) v(xcmp.dinn)", "")
    (place / "bench.sp").write_text(text, encoding="ascii", newline="\n")
    stderr = run_command([str(executable), "-b", "-o", "simulation.log", "bench.sp"], place, "launcher.log", timeout=90)
    log = place / "simulation.log"
    full_log = (log.read_text(encoding="utf-8", errors="replace") + stderr).lower()
    trace_path = place / "trace.dat"
    if any(message in full_log for message in BAD_LOG) or not trace_path.is_file():
        raise ValueError(f"ngspice could not simulate the PEX bench: {log}")
    trace = (read_trace if internal else read_external_trace)(trace_path)
    evidence = f"runs/{case.run_id}"
    return {**asdict(case), **measure(case, trace), "log_url": f"{evidence}/simulation.log",
            "trace_url": f"{evidence}/trace.dat", "deck_url": f"{evidence}/bench.sp"}, trace


def external_waveform(row: dict, trace: Trace, title: str) -> dict:
    start, stop = row["clock_cross_ns"] - 1.5, row["clock_cross_ns"] + 10
    indices = [index for index, time in enumerate(trace.time_s) if start <= time * 1e9 <= stop]
    return {"id": row["run_id"], "title": title,
            "time_ns": [round(trace.time_s[index] * 1e9, 6) for index in indices],
            "signals": {key: [round(getattr(trace, key)[index], 7) for index in indices]
                        for key in ("clk", "outp", "outn")},
            **{key: row[key] for key in ("vdd_v", "clock_cross_ns", "decision_cross_ns", "log_url", "trace_url", "deck_url")}}


def run_case_pairs(args, output: Path, post_layout: Path, executable: Path):
    netlist_text = post_layout.read_text(encoding="ascii").lower()
    internal = all(re.search(rf"\s{node}(?=\s|$)", netlist_text) for node in ("dinp", "dinn"))
    conditions = [("tt", 1.8, 27)]
    if args.extended:
        conditions += [("ss", 1.62, -40), ("ff", 1.89, 85)]
    pairs = []
    waves = []
    for corner, supply, temp in conditions:
        for sign, dvin in (("p", 10.0), ("n", -10.0)):
            point = f"{corner}-{sign}"
            common = {"corner": corner, "vdd_v": supply, "temp_c": temp, "dvin_mv": dvin,
                      "win_um": WIN, "wtail_um": WTAIL}
            before = simulate(Case(f"{point}-pre", **common), executable, args.models, output)
            after, trace = simulate_pex(Case(f"{point}-post", **common), executable, args.models, output,
                                        post_layout, internal)
            pairs.append({"id": point, **{key: before[key] for key in (
                "corner", "vdd_v", "temp_c", "dvin_mv", "vcm_v", "load_ff")}, "pre": before, "post": after})
            waves.append(waveform(before, output, f"{corner.upper()} {dvin:+g} mV / schematic"))
            title = f"{corner.upper()} {dvin:+g} mV / extracted RC"
            waves.append(waveform(after, output, title) if internal else external_waveform(after, trace, title))
    return pairs, waves


def run_pipeline(args) -> dict:
    pdk = args.pdk.resolve()
    magicrc = pdk / "libs.tech/magic/sky130A.magicrc"
    netgen_setup = pdk / "libs.tech/netgen/sky130A_setup.tcl"
    args.models = args.models.resolve()
    out = args.out.resolve()
    layout = args.layout.resolve()
    for name in (magicrc, netgen_setup, args.models, layout):
        if not name.is_file():
            raise ValueError(f"missing physical prerequisite: {name}")
    commands = {name: shutil.which(getattr(args, name)) for name in ("magic", "netgen", "ngspice")}
    if not all(commands.values()):
        raise ValueError(f"missing executable (specify explicit command paths): {commands}")
    commands = {name: str(Path(path).resolve()) for name, path in commands.items()}
    out.mkdir(parents=True, exist_ok=False)
    shutil.copyfile(layout, out / "strongarm.mag")
    (out / "netlist").mkdir()
    shutil.copyfile(ROOT / "spice/strongarm.sp", out / "netlist/strongarm.sp")
    schematic_lvs(out / "netlist/strongarm.sp", out / "schematic.lvs.spice")
    env = {**os.environ, "PDK": "sky130A", "PDK_ROOT": str(pdk.parent), "MAGTYPE": "mag", "LC_ALL": "C.UTF-8"}
    magic = [commands["magic"], "-dnull", "-noconsole", "-rcfile", str(magicrc)]
    run_command(magic, out, "magic.log", env=env, input_text=(HERE / "magic.tcl").read_text())
    drc = (out / "drc.rpt").read_text()
    style = re.search(r"^Style: (.+)$", drc, re.M)
    match = re.search(r"^Violations: (\d+)$", drc, re.M)
    if match is None or style is None or "full" not in style[1]:
        raise ValueError("could not confirm the full SKY130 DRC count")
    violations = int(match[1])
    result = {"layout": {"top": TOP, "mag_url": "strongarm.mag", "mag_sha256": file_digest(out / "strongarm.mag")},
              "drc": {"status": "PASS" if not violations else "FAIL", "violations": violations, "style": style[1],
                      "log_url": "magic.log", "report_url": "drc.rpt"},
              "lvs": {"status": "NOT_RUN"}, "pex": {"status": "NOT_RUN"},
              "comparisons": [], "waveforms": []}
    write_json(out / "physical.json", result)
    for name, field in (("strongarm-layout.svg", "svg_url"), ("generate_layout.py", "generator_url")):
        source = layout.with_name(name)
        if source.is_file():
            shutil.copyfile(source, out / name)
            result["layout"][field] = name
    if violations and not args.keep_going:
        return result
    if (out / "strongarm.gds").is_file():
        result["layout"].update(gds_url="strongarm.gds", gds_sha256=file_digest(out / "strongarm.gds"))
    inventory = extracted_inventory(out / "layout.lvs.spice", expected_rc=False)

    # Quote the pair inside one argv entry per design, as required by Netgen's Tcl wrapper.
    run_command([commands["netgen"], "-batch", "lvs", "schematic.lvs.spice strongarm", "layout.lvs.spice strongarm",
                 str(netgen_setup), "lvs.rpt"], out, "netgen.log", env=env)
    matched = netgen_pass(out / "lvs.rpt")
    result["lvs"] = {"status": "PASS" if matched else "FAIL", "devices": inventory["devices"],
                     "log_url": "netgen.log", "report_url": "lvs.rpt", "reference_url": "schematic.lvs.spice",
                     "extracted_url": "layout.lvs.spice"}
    write_json(out / "physical.json", result)
    if not matched or violations:
        return result

    run_command(magic, out, "pex.log", env=env, input_text=(HERE / "pex.tcl").read_text())
    parasitics = out / "strongarm.pex.spice"
    inventory = extracted_inventory(parasitics, expected_rc=True)
    if not (out / "strongarm.res.ext").is_file():
        raise ValueError("Magic did not produce the detailed resistance extraction intermediate")
    result["pex"] = {"status": "PASS", "method": "Magic ext2spice and extresist distributed RC",
                     **inventory, "log_url": "pex.log", "netlist_url": parasitics.name}
    write_json(out / "physical.json", result)
    result["comparisons"], result["waveforms"] = run_case_pairs(args, out, parasitics, Path(commands["ngspice"]))
    seal_output(out, result, pdk)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--layout", type=Path, default=ROOT / "physical/layout/strongarm.mag")
    parser.add_argument("--pdk", type=Path, required=True, help="installed SKY130A PDK root")
    parser.add_argument("--models", type=Path, default=ROOT / ".tools/sky130-comparator.lib.spice")
    parser.add_argument("--magic", default="magic")
    parser.add_argument("--netgen", default="netgen-lvs")
    parser.add_argument("--ngspice", default="ngspice")
    parser.add_argument("--out", type=Path, default=ROOT / "results/physical", help="fresh artifact directory")
    parser.add_argument("--extended", action="store_true", help="add matched SS and FF transient pairs")
    parser.add_argument("--keep-going", action="store_true", help="extract connectivity for debugging after failed DRC")
    args = parser.parse_args()
    try:
        result = run_pipeline(args)
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired) as error:
        print(f"Physical verification failed: {error}", file=sys.stderr)
        return 2
    for key in ("drc", "lvs", "pex"):
        print(f"{key.upper()}: {result[key]['status']}")
    for pair in result["comparisons"]:
        if any(pair[side]["delay_ps"] is None for side in ("pre", "post")):
            print(f"{pair['id']}: {pair['post']['outcome']}")
            continue
        print(f"{pair['id']}: {pair['pre']['delay_ps']:.3f} -> {pair['post']['delay_ps']:.3f} ps, "
              f"{pair['pre']['energy_fj']:.3f} -> {pair['post']['energy_fj']:.3f} fJ, {pair['post']['outcome']}")
    print(args.out.resolve() / "physical.json")
    if any(result[side]["status"] != "PASS" for side in ("drc", "lvs", "pex")):
        return 1
    return 0 if all(pair[side]["outcome"] == "PASS" for pair in result["comparisons"] for side in ("pre", "post")) else 3


if __name__ == "__main__":
    raise SystemExit(main())
