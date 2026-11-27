#!/usr/bin/env python3
"""Run and measure a SKY130 StrongARM comparator with ngspice."""

from __future__ import annotations

import argparse
from bisect import bisect_right
from concurrent.futures import ThreadPoolExecutor
import csv
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
from statistics import mean, stdev
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
PERIOD_NS = 20
MAX_DELAY_PS = 1200
MAX_ENERGY_FJ = 250
NOMINAL_MV = 10
PVT_SUPPLIES = (1.62, 1.8, 1.89)
COLUMNS = ("time", "v(clk)", "v(outp)", "v(outn)", "v(xcmp.dinp)", "v(xcmp.dinn)", "i(vsup)")
BAD_LOG = ("error:", "fatal error", "simulation interrupted", "timestep too small", "no such vector")


@dataclass(frozen=True)
class Case:
    run_id: str
    corner: str = "tt"
    vdd_v: float = 1.8
    temp_c: int = 27
    dvin_mv: float = NOMINAL_MV
    vcm_v: float = 0.95
    load_ff: float = 20
    win_um: float = 2
    wtail_um: float = 3
    mismatch_pct: float = 0
    step_ps: int = 20
    mismatch_seed: int | None = None


@dataclass
class Trace:
    time_s: list[float]
    clk: list[float]
    outp: list[float]
    outn: list[float]
    dinp: list[float]
    dinn: list[float]
    supply_a: list[float]


def relative_to_run(path: Path, place: Path) -> str:
    try:
        return Path(os.path.relpath(path, place)).as_posix()
    except ValueError:  # On Windows a caller may supply a model on a different drive.
        return path.as_posix()


def deck(case: Case, model: Path, core: Path, place: Path) -> str:
    vinp = case.vcm_v + case.dvin_mv / 2000
    vinn = case.vcm_v - case.dvin_mv / 2000
    wdelta = case.win_um * case.mismatch_pct / 100
    seed = f" seed={case.mismatch_seed}" if case.mismatch_seed is not None else ""
    return f"""SKY130 StrongARM characterization {case.run_id}
.option scale=1e-6 reltol=1e-5 abstol=1e-13 vntol=1e-8{seed}
.lib "{relative_to_run(model, place)}" {case.corner}
.include "{relative_to_run(core, place)}"
.temp {case.temp_c}
VSUP vdd 0 {case.vdd_v:.10g}
VINP inp 0 {vinp:.14g}
VINN inn 0 {vinn:.14g}
VCLK clk 0 PULSE(0 {case.vdd_v:.10g} 5n 100p 100p 8n 20n)
Xcmp inp inn clk outp outn vdd 0 strongarm win={case.win_um:.10g} wtail={case.wtail_um:.10g} wdelta={wdelta:.14g}
CLOADP outp 0 {case.load_ff:.10g}f
CLOADN outn 0 {case.load_ff:.10g}f
.tran {case.step_ps}p 46n 0 {case.step_ps}p
.control
set wr_singlescale
set wr_vecnames
set numdgt=15
run
wrdata trace.dat {' '.join(COLUMNS[1:])}
quit
.endc
.end
"""


def read_trace(path: Path) -> Trace:
    columns = [[] for _ in COLUMNS]
    with path.open(encoding="ascii") as stream:
        names = tuple(stream.readline().lower().split())
        if names != COLUMNS:
            raise ValueError(f"unexpected trace columns {names}")
        for line in stream:
            values = [float(word) for word in line.split()]
            if len(values) != len(COLUMNS) or not all(math.isfinite(value) for value in values):
                raise ValueError("invalid trace row")
            for column, value in zip(columns, values):
                column.append(value)
    times = columns[0]
    if len(times) < 100 or times[-1] < 45.9e-9 or any(b <= a for a, b in zip(times, times[1:])):
        raise ValueError("incomplete trace or nonmonotonic time")
    return Trace(*columns)


def value_at(times: list[float], values: list[float], time: float) -> float:
    index = bisect_right(times, time) - 1
    if index < 0 or time > times[-1]:
        raise ValueError("sample time outside trace")
    if times[index] == time:
        return values[index]
    fraction = (time - times[index]) / (times[index + 1] - times[index])
    return values[index] + fraction * (values[index + 1] - values[index])


def crossing(times: list[float], values: list[float], level: float, start: float, stop: float,
             *, rising: bool) -> float | None:
    first = max(0, bisect_right(times, start) - 1)
    last = min(len(times) - 1, bisect_right(times, stop))
    for index in range(first, last):
        a, b = values[index], values[index + 1]
        crosses_level = a < level <= b if rising else a > level >= b
        if crosses_level:
            time = times[index] + (times[index + 1] - times[index]) * (level - a) / (b - a)
            if start <= time <= stop:
                return time
    return None


def energy(trace: Trace, vdd: float, start: float, stop: float) -> float:
    left = bisect_right(trace.time_s, start)
    right = bisect_right(trace.time_s, stop)
    times = [start, *trace.time_s[left:right], stop]
    currents = [value_at(trace.time_s, trace.supply_a, start), *trace.supply_a[left:right],
                value_at(trace.time_s, trace.supply_a, stop)]
    integral = sum((b - a) * (i + j) / 2 for a, b, i, j in zip(times, times[1:], currents, currents[1:]))
    return -vdd * integral * 1e15


def measure(case: Case, trace: Trace) -> dict:
    times = trace.time_s
    half = case.vdd_v / 2
    clock = crossing(times, trace.clk, half, 24e-9, 26e-9, rising=True)
    next_clock = crossing(times, trace.clk, half, 44e-9, 46e-9, rising=True)
    if clock is None or next_clock is None:
        raise ValueError("missing clock trigger in full trace")
    sample = clock + 7.8e-9
    pre = clock - 0.25e-9
    outp = value_at(times, trace.outp, sample)
    outn = value_at(times, trace.outn, sample)
    pos, neg = (outp, outn) if case.dvin_mv >= 0 else (outn, outp)
    low_trace = trace.outn if case.dvin_mv >= 0 else trace.outp
    fall = crossing(times, low_trace, half, clock, sample, rising=False)
    reset_ok = min(value_at(times, node, pre) for node in (trace.outp, trace.outn)) >= 0.9 * case.vdd_v
    rails_ok = pos >= 0.9 * case.vdd_v and neg <= 0.1 * case.vdd_v
    delay = (fall - clock) * 1e12 if fall is not None and rails_ok else None
    consumed = energy(trace, case.vdd_v, clock, next_clock)
    if not reset_ok:
        outcome = "RESET_FAIL"
    elif not rails_ok:
        outcome = "WRONG_DECISION" if neg >= 0.9 * case.vdd_v and pos <= 0.1 * case.vdd_v else "UNRESOLVED"
    elif delay is None or delay > MAX_DELAY_PS:
        outcome = "DELAY_FAIL"
    elif not 0 < consumed <= MAX_ENERGY_FJ:
        outcome = "ENERGY_FAIL"
    else:
        outcome = "PASS"
    return {"outcome": outcome, "delay_ps": delay, "energy_fj": consumed,
            "avg_power_uw": consumed / ((next_clock - clock) * 1e9), "clock_cross_ns": clock * 1e9,
            "decision_cross_ns": fall * 1e9 if delay is not None else None,
            "sample_ns": sample * 1e9, "outp_v": outp, "outn_v": outn,
            "signed_output_v": outp - outn, "reset_ok": reset_ok, "rails_ok": rails_ok}


def simulate(case: Case, executable: Path, model: Path, output: Path) -> dict:
    place = output / "runs" / case.run_id
    place.mkdir(parents=True)
    (place / "bench.sp").write_text(deck(case, model, output / "netlist/strongarm.sp", place),
                                   encoding="ascii", newline="\n")
    command = [str(executable), "-b", "-o", "simulation.log", "bench.sp"]
    result = subprocess.run(command, cwd=place, capture_output=True, text=True, encoding="utf-8",
                            errors="replace", timeout=90, check=False)
    log = place / "simulation.log"
    transcript = log.read_text(encoding="utf-8", errors="replace") if log.is_file() else ""
    if result.returncode or any(message in transcript.lower() for message in BAD_LOG) or not (place / "trace.dat").is_file():
        if not transcript:
            log.write_text(result.stdout + result.stderr, encoding="utf-8")
        excerpts = [line.strip() for line in transcript.splitlines() if any(word in line.lower() for word in BAD_LOG)]
        raise ValueError(f"{case.run_id} ngspice exited {result.returncode}. {excerpts[:2]} See {log}")
    measurements = measure(case, read_trace(place / "trace.dat"))
    url = f"runs/{case.run_id}"
    return {**asdict(case), **measurements, "log_url": f"{url}/simulation.log",
            "trace_url": f"{url}/trace.dat", "deck_url": f"{url}/bench.sp"}


def run_cases(cases: list[Case], executable: Path, model: Path, output: Path, jobs: int) -> list[dict]:
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        return list(pool.map(lambda case: simulate(case, executable, model, output), cases))


def sizing_sweep(executable: Path, model: Path, output: Path, jobs: int) -> tuple[list[dict], dict]:
    variants = [(win, tail) for win in (1, 2, 3, 4) for tail in (1.5, 3, 4.5)]
    cases = [Case(f"size-{index:02d}-{corner}-{sign}", corner=corner, vdd_v=vdd, temp_c=temp,
                  dvin_mv=dvin, win_um=win, wtail_um=tail)
             for index, (win, tail) in enumerate(variants)
             for corner, vdd, temp in (("tt", 1.8, 27), ("ss", 1.62, 85))
             for sign, dvin in (("p", NOMINAL_MV), ("n", -NOMINAL_MV))]
    raw = run_cases(cases, executable, model, output, jobs)
    rows = []
    for index, (win, tail) in enumerate(variants):
        group = raw[index * 4:index * 4 + 4]
        delays = [row["delay_ps"] for row in group]
        nominal_delay = max(delays[:2]) if all(delay is not None for delay in delays[:2]) else None
        nominal_energy = sum(row["energy_fj"] for row in group[:2]) / 2
        rows.append({"id": f"size-{index:02d}", "win_um": win, "wtail_um": tail,
                     "nominal_delay_ps": nominal_delay, "nominal_energy_fj": nominal_energy,
                     "worst_delay_ps": max(delays) if all(delay is not None for delay in delays) else None,
                     "passes": all(row["outcome"] == "PASS" for row in group), "baseline": index == 0,
                     "edp_fj_ps": nominal_delay * nominal_energy if nominal_delay is not None else None,
                     "runs": group})
    qualified = [row for row in rows if row["passes"]]
    if not qualified:
        raise ValueError("no sizing candidate met the TT and low-supply SS screening constraints")
    best = min(qualified, key=lambda row: (row["edp_fj_ps"], row["worst_delay_ps"]))
    for row in rows:
        row["selected"] = row is best
    return rows, best


def threshold(mismatch: float, dimensions: dict, executable: Path, model: Path, output: Path,
              *, seed: int | None = None) -> dict:
    key = f"mc-{seed}" if seed is not None else f"offset-{mismatch:+g}"
    tolerance_mv = 0.02 if seed is not None else 0.005
    corner = "tt_mm" if seed is not None else "tt"
    measurements = []

    def run(dvin: float) -> dict:
        case = Case(f"{key}-{len(measurements):02d}", corner=corner, dvin_mv=dvin,
                    mismatch_pct=mismatch, mismatch_seed=seed, **dimensions)
        row = simulate(case, executable, model, output)
        measurements.append(row)
        return row

    lower, upper = run(-40), run(40)
    if lower["signed_output_v"] >= 0 or upper["signed_output_v"] <= 0:
        lower, upper = run(-120), run(120)
    if lower["signed_output_v"] >= 0 or upper["signed_output_v"] <= 0:
        raise ValueError(f"{key} did not bracket both output polarities between ±120 mV")
    while upper["dvin_mv"] - lower["dvin_mv"] > tolerance_mv:
        midpoint = run((lower["dvin_mv"] + upper["dvin_mv"]) / 2)
        if midpoint["signed_output_v"] < 0:
            lower = midpoint
        elif midpoint["signed_output_v"] > 0:
            upper = midpoint
        else:
            # Measure both sides of an exact tie, retaining true measured brackets.
            delta = min(0.002, (upper["dvin_mv"] - lower["dvin_mv"]) / 4)
            before, after = run(midpoint["dvin_mv"] - delta), run(midpoint["dvin_mv"] + delta)
            if not before["signed_output_v"] < 0 < after["signed_output_v"]:
                break
            lower, upper = before, after
    low, high = lower["dvin_mv"], upper["dvin_mv"]
    return {"mismatch_pct": mismatch, "seed": seed, "lower_mv": low, "upper_mv": high, "offset_mv": (low + high) / 2,
            "bracket_uv": (high - low) * 1000, "lower_decision_v": lower["signed_output_v"],
            "upper_decision_v": upper["signed_output_v"], "runs": measurements}


def waveform(row: dict, output: Path, title: str) -> dict:
    trace = read_trace(output / row["trace_url"])
    start = bisect_right(trace.time_s, (row["clock_cross_ns"] - 1.5) * 1e-9) - 1
    stop = bisect_right(trace.time_s, (row["clock_cross_ns"] + 10) * 1e-9)
    points = slice(start, stop)
    return {"id": row["run_id"], "title": title, "time_ns": [round(value * 1e9, 6) for value in trace.time_s[points]],
            "signals": {key: [round(value, 7) for value in getattr(trace, key)[points]]
                        for key in ("clk", "outp", "outn", "dinp", "dinn")},
            **{key: row[key] for key in ("vdd_v", "clock_cross_ns", "decision_cross_ns", "log_url", "trace_url", "deck_url")}}


def write_json(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n", encoding="utf-8")


def write_csv(path: Path, rows: list[dict]) -> None:
    columns = list(dict.fromkeys(key for row in rows for key, value in row.items() if not isinstance(value, (list, dict))))
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def supply_headroom(pvt: list[dict], dimensions: dict, executable: Path, model: Path, output: Path) -> list[dict]:
    """Check the two PMOS terminal differentials governing the chosen supply guard band."""
    rated = next(row for row in pvt if (row["corner"], row["vdd_v"], row["temp_c"], row["dvin_mv"])
                 == ("ss", max(PVT_SUPPLIES), -40, NOMINAL_MV))
    exploratory = simulate(Case("headroom-ss-1v95", corner="ss", vdd_v=1.95, temp_c=-40, **dimensions),
                           executable, model, output)
    rows = []
    for row in (exploratory, rated):
        trace = read_trace(output / row["trace_url"])
        vdd = row["vdd_v"]
        vgs = max(abs(voltage - vdd) for signal in (trace.clk, trace.outp, trace.outn) for voltage in signal)
        vds = max(abs(voltage - vdd) for signal in (trace.outp, trace.outn, trace.dinp, trace.dinn) for voltage in signal)
        rows.append({**row, "pmos_vgs_peak_v": vgs, "pmos_vds_peak_v": vds, "model_limit_v": 1.95,
                     "within_model_limit": max(vgs, vds) <= 1.95})
    return rows


def persist_report(output: Path, report: dict) -> None:
    write_json(output / "results.json", report)
    for name in ("pvt", "sizing", "offset", "sensitivity", "convergence", "headroom"):
        write_csv(output / f"{name}.csv", report[name])
    write_csv(output / "monte_carlo.csv", report["monte_carlo"]["samples"])
    files = sorted(output.rglob("*"))
    (output / "SHA256SUMS").write_text("".join(
        f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.relative_to(output).as_posix()}\n"
        for path in files if path.is_file() and path.name not in {"SHA256SUMS", "report.html"}), encoding="utf-8", newline="\n")


def characterize(executable: Path, model: Path, output: Path, jobs: int, metadata: dict) -> dict:
    sizing, best = sizing_sweep(executable, model, output, jobs)
    dimensions = {key: best[key] for key in ("win_um", "wtail_um")}
    print(f"Sizing completed: WIN={dimensions['win_um']} µm, WTAIL={dimensions['wtail_um']} µm", flush=True)
    pvt_cases = [Case(f"pvt-{corner}-{index}-{sign}", corner=corner, vdd_v=vdd, temp_c=temp, dvin_mv=dvin, **dimensions)
                 for corner in ("tt", "ss", "ff")
                 for index, (vdd, temp) in enumerate((vdd, temp) for vdd in PVT_SUPPLIES for temp in (-40, 27, 85))
                 for sign, dvin in (("p", NOMINAL_MV), ("n", -NOMINAL_MV))]
    pvt = run_cases(pvt_cases, executable, model, output, jobs)
    nominal = [row for row in pvt if (row["corner"], row["vdd_v"], row["temp_c"]) == ("tt", 1.8, 27)]
    worst = max((row for row in pvt if row["delay_ps"] is not None), key=lambda row: row["delay_ps"])
    headroom = supply_headroom(pvt, dimensions, executable, model, output)
    print(f"PVT completed: {sum(row['outcome'] == 'PASS' for row in pvt)}/{len(pvt)}", flush=True)
    sensitivity = []
    for axis, name, values in (("common_mode", "vcm_v", (0.7, 0.75, 0.8, 0.85, 0.95, 1.05, 1.15, 1.25)),
                               ("input_delta", "dvin_mv", (0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 20, 50)),
                               ("load", "load_ff", (5, 10, 20, 40, 80))):
        cases = []
        for index, value in enumerate(values):
            for sign, polarity in (("p", 1), ("n", -1)):
                parameters = {"dvin_mv": polarity * NOMINAL_MV, **dimensions}
                parameters[name] = polarity * value if name == "dvin_mv" else value
                cases.append(Case(f"{axis}-{index}-{sign}", **parameters))
        sensitivity.extend({**row, "axis": axis} for row in run_cases(cases, executable, model, output, jobs))
    with ThreadPoolExecutor(max_workers=min(jobs, 5)) as pool:
        offsets = list(pool.map(lambda mismatch: threshold(mismatch, dimensions, executable, model, output), (-4, -2, 0, 2, 4)))
    print("Deterministic offset sweep completed", flush=True)

    seeds = range(3401, 3433)
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        random_offsets = list(pool.map(lambda seed: threshold(0, dimensions, executable, model, output, seed=seed), seeds))
    offsets_mv = [row["offset_mv"] for row in random_offsets]
    repeat_ref = random_offsets[0]["runs"][0]
    repeat = simulate(Case("mc-3401-replay", corner="tt_mm", mismatch_seed=3401, dvin_mv=repeat_ref["dvin_mv"],
                           **dimensions), executable, model, output)
    repeat_ok = (output / repeat_ref["trace_url"]).read_bytes() == (output / repeat["trace_url"]).read_bytes()
    if not repeat_ok:
        raise ValueError("PDK mismatch seed replay produced a different waveform")
    monte_carlo = {"samples": random_offsets, "count": len(offsets_mv), "mean_mv": mean(offsets_mv),
                   "stdev_mv": stdev(offsets_mv), "min_mv": min(offsets_mv), "max_mv": max(offsets_mv),
                   "replay": repeat, "replay_matches": repeat_ok}
    print(f"PDK mismatch completed: {len(offsets_mv)} samples, sample σ={monte_carlo['stdev_mv']:.3f} mV", flush=True)

    # Independent halved-step measurements at nominal and the measured slowest point.
    convergence_cases = [Case(f"step10-{row['run_id']}", **{
        key: row[key] for key in ("corner", "vdd_v", "temp_c", "dvin_mv", "vcm_v", "load_ff", "win_um", "wtail_um")}, step_ps=10)
        for row in [*nominal, worst]]
    convergence = run_cases(list({case.run_id: case for case in convergence_cases}.values()), executable, model, output, jobs)
    original = {"step10-" + row["run_id"]: row for row in [*nominal, worst]}
    for row in convergence:
        coarse = original[row["run_id"]]
        row["delay_delta_ps"] = row["delay_ps"] - coarse["delay_ps"] if row["delay_ps"] is not None else None
        row["energy_delta_fj"] = row["energy_fj"] - coarse["energy_fj"]

    nominal_energy = sum(row["energy_fj"] for row in nominal) / 2
    report = {
        "project": metadata,
        "config": {"vdd_v": 1.8, "temp_c": 27, "vcm_v": 0.95, "load_ff": 20, "clock_mhz": 50,
                   "diff_mv": NOMINAL_MV, "max_delay_ps": MAX_DELAY_PS, "max_energy_fj": MAX_ENERGY_FJ},
        "summary": {**{key: best[key] for key in ("nominal_delay_ps", "nominal_energy_fj")},
                    "avg_power_uw": nominal_energy / PERIOD_NS, "pvt_passed": sum(row["outcome"] == "PASS" for row in pvt),
                    "pvt_total": len(pvt), "nominal_offset_mv": offsets[2]["offset_mv"],
                    "nominal_offset_bracket_uv": offsets[2]["bracket_uv"],
                    "worst_delay_ps": worst["delay_ps"], "worst_run_id": worst["run_id"],
                    "selected": dimensions, "baseline": {key: sizing[0][key] for key in
                         ("win_um", "wtail_um", "nominal_delay_ps", "nominal_energy_fj", "edp_fj_ps")}},
        "pvt": pvt, "sizing": sizing, "offset": offsets, "sensitivity": sensitivity, "convergence": convergence,
        "monte_carlo": monte_carlo, "headroom": headroom,
        "waveforms": [waveform(nominal[0], output, "TT · ΔVIN = +10 mV"), waveform(nominal[1], output, "TT · ΔVIN = −10 mV"),
                      waveform(worst, output, "PVT 最慢实测点")],
        "artifacts": [{"label": label, "url": path} for label, path in
                      (("全部数据 JSON", "results.json"), ("PVT CSV", "pvt.csv"), ("尺寸扫描 CSV", "sizing.csv"),
                       ("阈值提取 CSV", "offset.csv"), ("敏感性扫描 CSV", "sensitivity.csv"),
                       ("工艺失配样本 CSV", "monte_carlo.csv"),
                       ("PMOS 端电压边界 CSV", "headroom.csv"),
                       ("步长核对 CSV", "convergence.csv"), ("受测电路网表", "netlist/strongarm.sp"),
                       ("原理图", "netlist/strongarm-schematic.svg"), ("证据 SHA-256", "SHA256SUMS"))],
        "definitions": [
            "延迟以第二次 CLK 上升沿的 50% 电源电压为起点，以预期低输出首次下降通过 50% 电源电压为终点。",
            "在触发后 7.8 ns 核对差分判决，高输出至少为 90% VDD，低输出至多为 10% VDD。触发前 0.25 ns 核对两输出预充电。",
            "核心能量由 -VDD × I(VSUP) 对第二至第三次 CLK 上升沿之间进行积分，平均功率按 50 MHz 换算。供电积分范围为比较器核心。",
            "阈值为固定采样时刻 V(OUTP)−V(OUTN) 符号翻转的 ΔVIN 二分区间。对称值接近数值分辨率，宽度偏差为受控注入。",
            "随机失配使用 PDK 的 tt_mm 局部失配模型。每个样本的二分点沿用相同 seed，样本标准差以 n−1 为分母。",
            "仿真范围为无版图寄生的晶体管级开源 PDK 模型，输入源和时钟源为理想源。"],
    }
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ngspice", type=Path, required=True, help="ngspice console executable")
    parser.add_argument("--models", type=Path, required=True, help="model library with tt, ss and ff sections")
    parser.add_argument("--out", type=Path, required=True, help="new characterization directory")
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--smoke", action="store_true", help="run one nominal positive-polarity pilot")
    args = parser.parse_args()
    executable, model, output = (path.resolve() for path in (args.ngspice, args.models, args.out))
    try:
        if not executable.is_file() or not model.is_file() or args.jobs < 1:
            raise ValueError("choose an existing ngspice executable, a model library and positive job count")
        output.mkdir(parents=True, exist_ok=False)
        snapshot = output / "netlist"
        snapshot.mkdir()
        shutil.copyfile(ROOT / "spice/strongarm.sp", snapshot / "strongarm.sp")
        schematic = ROOT / "docs/strongarm-schematic.svg"
        if schematic.is_file():
            shutil.copyfile(schematic, snapshot / schematic.name)
        metadata = {"title": "SKY130 StrongARM 动态比较器", "topology": "1.8 V 时钟控制全差分再生比较器",
                    "pdk": "SkyWater SKY130A · nfet_01v8 / pfet_01v8", "model_library": model.name,
                    "pvt_supply_v": PVT_SUPPLIES,
                    "model_sha256": hashlib.sha256(model.read_bytes()).hexdigest(),
                    "simulator": next((line.strip("* ") for line in subprocess.check_output([str(executable), "--version"],
                         text=True, encoding="utf-8", errors="replace", timeout=30).splitlines() if "ngspice-" in line), "ngspice"),
                    "generated_utc": datetime.now(timezone.utc).isoformat()}
        if args.smoke:
            result = simulate(Case("pilot"), executable, model, output)
            write_json(output / "pilot.json", {"project": metadata, "result": result})
            print(json.dumps(result, ensure_ascii=True, indent=2))
            return int(result["outcome"] != "PASS")
        report = characterize(executable, model, output, args.jobs, metadata)
        persist_report(output, report)
        print(f"Results: {output / 'results.json'}")
        return int(report["summary"]["pvt_passed"] != report["summary"]["pvt_total"])
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f"CHARACTERIZATION_ERROR: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
