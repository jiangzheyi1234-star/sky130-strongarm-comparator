#!/usr/bin/env python3
"""Render the portable comparator characterization report using the standard library."""

from __future__ import annotations

import argparse
import html
import json
import math
import os
from pathlib import Path
from urllib.parse import quote


STYLE = """
:root {
  color-scheme:light;
  --ink:#172b38;
  --muted:#4b6170;
  --line:#d9e3e8;
  --paper:#fff;
  --ground:#f3f6f7;
  --accent:#0c6d65;
  --nav:#122b3b;
  --fail:#982938;
  --pass:#175e48;
  --mono:ui-monospace,Consolas,monospace;
  font-family:system-ui,-apple-system,"Segoe UI","Microsoft YaHei",sans-serif;
  font-size:16px;
  line-height:1.55;
  color:var(--ink);
  background:var(--ground);
}
* {
  box-sizing:border-box;
}
body {
  margin:0;
}
main,.mast-inner {
  max-width:1160px;
  margin:auto;
  padding-inline:24px;
}
main {
  padding-block:28px 44px;
}
.mast {
  background:var(--nav);
  color:#f5fafb;
}
.mast-inner {
  display:flex;
  align-items:center;
  justify-content:space-between;
  gap:10px 20px;
  flex-wrap:wrap;
  min-height:54px;
  padding-block:10px;
}
.mast-inner span {
  font-weight:650;
}
.mast nav {
  display:flex;
  flex-wrap:wrap;
  gap:6px 20px;
}
.mast a {
  color:#e3edf0;
  font-size:.875rem;
  text-decoration:none;
}
.mast a:hover {
  text-decoration:underline;
}
a {
  color:var(--accent);
  text-underline-offset:.18em;
}
a:focus-visible,summary:focus-visible {
  outline:3px solid #188e80;
  outline-offset:4px;
}
h1,h2,h3,p {
  margin-top:0;
}
h1 {
  margin-bottom:7px;
  font-size:clamp(1.8rem,4vw,2.7rem);
  line-height:1.2;
  font-weight:680;
}
h2 {
  font-size:1.2rem;
  line-height:1.35;
  margin-bottom:12px;
}
h3 {
  font-size:1rem;
  margin-bottom:7px;
}
.intro {
  margin-bottom:20px;
}
.intro p,.muted {
  color:var(--muted);
}
.intro p {
  margin:0;
}
.block {
  margin-top:16px;
  padding:18px 20px;
  background:var(--paper);
  border:1px solid var(--line);
  border-radius:9px;
  scroll-margin-top:12px;
}
.block>.muted {
  margin-bottom:10px;
}
p:last-child {
  margin-bottom:0;
}
.metrics {
  display:grid;
  grid-template-columns:repeat(auto-fit,minmax(155px,1fr));
  margin:0;
  border:1px solid var(--line);
  border-radius:8px;
  background:#f9fcfc;
  padding:3px 0;
}
.metric {
  min-width:0;
  padding:12px 14px;
}
.metric dt {
  color:var(--muted);
  font-size:.82rem;
}
.metric dd {
  margin:0;
  font-family:var(--mono);
  font-size:1.2rem;
  font-weight:650;
  font-variant-numeric:tabular-nums;
  overflow-wrap:anywhere;
}
.metric dd small {
  font-family:inherit;
  color:var(--muted);
  font-size:.76em;
  font-weight:450;
}
.pass {
  color:var(--pass);
}
.fail {
  color:var(--fail);
}
.evidence-links {
  display:flex;
  flex-wrap:wrap;
  gap:6px 16px;
  margin-top:9px;
  font-size:.875rem;
}
.chart-key,.evidence-links {
  font-variant-numeric:tabular-nums;
}
.figure {
  margin:0;
}
.figure:not([hidden])+.figure {
  margin-top:16px;
  padding-top:16px;
  border-top:1px solid var(--line);
}
.method summary {
  cursor:pointer;
  font-weight:650;
}
.wave-select:not([hidden]) {
  display:flex;
  flex-wrap:wrap;
  align-items:center;
  gap:5px 12px;
  margin-bottom:9px;
  color:var(--muted);
  font-size:.89rem;
}
.wave-select select {
  max-width:100%;
  padding:6px;
  border:1px solid var(--line);
  border-radius:5px;
  color:var(--ink);
  background:var(--paper);
  font:inherit;
}
.wave-select:not([hidden])~#wave-panels .figure {
  border-top:0;
  margin-top:0;
  padding-top:0;
}
.wave-select:not([hidden])~#wave-panels figcaption {
  display:none;
}
.plot-wrap {
  margin-top:8px;
  border:1px solid var(--line);
  border-radius:7px;
  overflow:auto;
}
.plot {
  display:block;
  width:100%;
  height:auto;
  min-width:480px;
  background:#fbfdfd;
}
.plot .trace {
  fill:none;
  stroke-linecap:round;
  stroke-linejoin:round;
  vector-effect:non-scaling-stroke;
}
.plot text {
  font-family:var(--mono);
  fill:var(--muted);
  font-size:12px;
}
.table-wrap {
  overflow:auto;
}
.table-wrap table {
  width:100%;
  border-collapse:collapse;
  font-size:.86rem;
  font-variant-numeric:tabular-nums;
}
.table-wrap th,.table-wrap td {
  padding:8px 11px;
  border-bottom:1px solid var(--line);
  text-align:right;
  white-space:nowrap;
}
.table-wrap th {
  font-weight:620;
  color:var(--muted);
  background:#f6f9fa;
}
.table-wrap th:first-child,.table-wrap td:first-child {
  text-align:left;
}
.table-wrap tbody tr:last-child td {
  border-bottom:0;
}
.table-wrap tbody tr.is-selected td {
  background:#edf7f4;
}
.table-wrap td.test-id {
  font-family:var(--mono);
}
.table-wrap td a {
  font:inherit;
}
#pvt .table-wrap {
  max-height:60vh;
}
#pvt th {
  position:sticky;
  top:0;
}
.table-wrap .evidence-links {
  margin-top:0;
}
.detail-grid {
  display:grid;
  grid-template-columns:repeat(auto-fit,minmax(250px,1fr));
  gap:10px 20px;
  margin:0;
}
.detail-grid dt {
  font-weight:600;
}
.detail-grid dd {
  margin:1px 0 0;
  color:var(--muted);
  font-size:.9rem;
  overflow-wrap:anywhere;
}
.method details {
  margin-top:10px;
}
.schematic img {
  display:block;
  width:100%;
  max-width:800px;
  height:auto;
  margin-block:10px;
}
.method ul {
  padding-left:20px;
  margin-top:8px;
  margin-bottom:0;
}
.method li+li {
  margin-top:7px;
}
.chart-key {
  display:flex;
  flex-wrap:wrap;
  gap:5px 13px;
  padding:8px 0 0;
  font-size:.8rem;
  color:var(--muted);
}
.chart-key span {
  display:inline-flex;
  align-items:center;
  gap:6px;
}
.chart-key i {
  display:block;
  width:14px;
  border-top:2px solid var(--color);
}
.chart-key i.dashed {
  border-top-style:dashed;
}
@media(max-width:600px) {
  main,.mast-inner {
    padding-inline:13px;
  }
  main {
    padding-block:20px 30px;
  }
  .mast nav {
    gap:6px 13px;
  }
  .block {
    padding:13px 12px;
  }
  .metrics {
    grid-template-columns:repeat(2,minmax(0,1fr));
  }
  .metric {
    padding:8px 9px;
  }
  .metric dd {
    font-size:1.02rem;
  }
  .table-wrap th,.table-wrap td {
    padding:7px 9px;
  }
}
@media print {
  .mast {
    display:none;
  }
  main {
    padding:0;
  }
  .figure,.metrics {
    break-inside:avoid;
  }
  .plot {
    min-width:0;
  }
  .table-wrap,.plot-wrap {
    overflow:visible;
  }
  #pvt .table-wrap {
    max-height:none;
  }
  #pvt th {
    position:static;
  }
  :root {
    background:white;
  }
}
"""


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def readable_number(value: float | int | None, digits: int = 3) -> str:
    if type(value) not in (int, float) or not math.isfinite(value):
        return "—"
    formatted = f"{value:.{digits}f}"
    if digits:
        formatted = formatted.rstrip("0").rstrip(".")
    return "0" if formatted == "-0" else formatted


def artifact_href(reference: str, source: Path, output: Path) -> str:
    path = (source.parent / reference).resolve()
    try:
        return quote(Path(os.path.relpath(path, output.parent)).as_posix(), safe="/")
    except ValueError:
        return path.as_uri()


def artifact_link(label: str, reference: str, source: Path, output: Path) -> str:
    return f'<a href="{esc(artifact_href(reference, source, output))}">{esc(label)}</a>'


def cell(text: str, *, cls: str = "") -> str:
    return f'<td class="{esc(cls)}">{text}</td>' if cls else f'<td>{text}</td>'


def table(headers: list[str], rows: list[tuple[str, list[str]]], label: str) -> str:
    head = "".join(f'<th scope="col">{esc(header)}</th>' for header in headers)
    body = "".join(f'<tr class="{esc(cls)}">{"".join(cells)}</tr>' for cls, cells in rows)
    return f'<div class="table-wrap" role="region" aria-label="{esc(label)}" tabindex="0"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def metric(label: str, value: object, unit: str = "") -> str:
    suffix = f' <small>{esc(unit)}</small>' if unit and value != "—" else ""
    return f'<div class="metric"><dt>{esc(label)}</dt><dd>{esc(value)}{suffix}</dd></div>'


def details_grid(pairs: list[tuple[str, object]]) -> str:
    return '<dl class="detail-grid">' + "".join(
        f'<div><dt>{esc(label)}</dt><dd>{esc(value)}</dd></div>' for label, value in pairs if value is not None
    ) + '</dl>'


def plot_samples(times: list[float], values: list[float], limit: int = 1000) -> list[tuple[float, float]]:
    """Thin dense traces in time order, retaining the extrema of each bucket."""
    if len(times) != len(values) or len(times) < 2:
        raise ValueError("Each trace needs matching time and voltage samples")
    if not all(math.isfinite(t) and math.isfinite(y) for t, y in zip(times, values)):
        raise ValueError("Non-finite waveform sample")
    if times[0] >= times[-1] or any(a > b for a, b in zip(times, times[1:])):
        raise ValueError("Waveform time samples are not monotonic")
    if len(times) <= limit:
        return list(zip(times, values))
    width = math.ceil(len(times) / (limit // 2))
    indices = {0, len(times) - 1}
    for start in range(0, len(times), width):
        chunk = range(start, min(start + width, len(times)))
        indices.update((min(chunk, key=values.__getitem__), max(chunk, key=values.__getitem__)))
    return [(times[i], values[i]) for i in sorted(indices)]


SIGNAL_STYLE = {
    "clk": ("CLK", "#526779", True),
    "outp": ("OUTP", "#087669", False),
    "outn": ("OUTN", "#af541a", False),
    "dinp": ("DINP", "#315eaa", False),
    "dinn": ("DINN", "#864a83", True),
}
RUN_LINKS = (("log_url", "日志"), ("trace_url", "原始采样"), ("deck_url", "仿真 deck"))


def links(record: dict, source: Path, output: Path, fields=RUN_LINKS) -> str:
    return "".join(artifact_link(label, record[key], source, output) for key, label in fields if record.get(key))


def waveform(wave: dict, source: Path, output: Path) -> str:
    times, signals = wave["time_ns"], wave["signals"]
    upper = [key for key in ("clk", "outp", "outn") if key in signals]
    lower = [key for key in ("dinp", "dinn") if key in signals]
    if len(times) < 2 or not upper + lower:
        raise ValueError(f"Waveform {wave['id']} is missing its time or signal samples")
    t_min, t_max = times[0], times[-1]
    if not t_min < t_max:
        raise ValueError(f"Waveform {wave['id']} has an invalid time range")
    width, left, right = 920, 61, 899
    y_start, y_end = 26, 150
    x = lambda value: left + (value - t_min) / (t_max - t_min) * (right - left)
    y_offsets = [(upper, y_start, y_end)] if upper else []
    if lower:
        y_offsets.append((lower, 176 if upper else y_start, 250 if upper else y_end))
    last = y_offsets[-1][2]
    body = []

    for i in range(7):
        time = t_min + (t_max - t_min) * i / 6
        px = x(time)
        body.append(f'<path d="M{px:.2f} {y_start} V{last}" stroke="#e3ebed"/>')
        body.append(f'<text x="{px:.2f}" y="{last+21}" text-anchor="middle">{readable_number(time)}</text>')
    body.append(f'<text x="{(left+right)/2:.0f}" y="{last+44}" text-anchor="middle">时间 (ns)</text>')

    for series, low, high in y_offsets:
        samples = [value for key in series for value in signals[key]]
        y_min, y_max = min(samples), max(samples)
        y_min, y_max = min(0, y_min), max(wave.get("vdd_v") or 0, y_max)
        margin = max((y_max - y_min) * .04, .000001)
        bottom, top = y_min - margin, y_max + margin

        def y(value: float) -> float:
            return high - (value - bottom) / (top - bottom) * (high - low)

        for value in (y_min, (y_max + y_min) / 2, y_max):
            py = y(value)
            body.append(f'<path d="M{left} {py:.2f} H{right}" stroke="#dbe6e8"/>')
            body.append(f'<text x="{left-6}" y="{py+4:.2f}" text-anchor="end">{readable_number(value, 4)}</text>')
        body.append(f'<text x="14" y="{low-10}">V</text>')
        for key in series:
            _, color, dashed = SIGNAL_STYLE[key]
            points = " ".join(f"{x(t):.2f},{y(v):.2f}" for t, v in plot_samples(times, signals[key]))
            pattern = ' stroke-dasharray="5 3"' if dashed else ""
            body.append(f'<polyline class="trace" stroke="{color}" stroke-width="1.7"{pattern} points="{points}"/>')

    cross = wave.get("clock_cross_ns")
    if type(cross) in (int, float) and t_min <= cross <= t_max:
        px = x(cross)
        body.append(f'<path d="M{px:.2f} {y_start} V{last}" stroke="#3a5263" stroke-dasharray="2 3"/>')
        body.append(f'<text x="{max(px-54,left):.2f}" y="16">CLK 50%</text>')
    decision = wave.get("decision_cross_ns")
    if type(decision) in (int, float) and t_min <= decision <= t_max:
        px = x(decision)
        body.append(f'<path d="M{px:.2f} {y_start} V{last}" stroke="#087669" stroke-dasharray="2 3"/>')
        body.append(f'<text x="{min(max(px+6,left+64),right-58):.2f}" y="16">OUT 50%</text>')

    legends = []
    for key in upper + lower:
        label, color, dashed = SIGNAL_STYLE[key]
        style = ' class="dashed"' if dashed else ""
        legends.append(f'<span><i{style} style="--color:{color}"></i>{label}</span>')
    return (f'<div class="plot-wrap" tabindex="0" role="region" aria-label="{esc(wave["title"])}采样曲线">'
            f'<svg class="plot" viewBox="0 0 {width} {last+55}" role="img" aria-label="{esc(wave["title"])}电压随时间变化">'
            f'{"".join(body)}</svg></div><div class="chart-key">{"".join(legends)}</div>'
            f'<div class="evidence-links">{links(wave, source, output)}</div>')


def waveform_section(waves: list[dict], source: Path, output: Path) -> str:
    if not waves:
        return ""
    if len(waves) == 1:
        figures = f'<figure class="figure"><figcaption>{esc(waves[0]["title"])}</figcaption>{waveform(waves[0], source, output)}</figure>'
    else:
        selection = "".join(f'<option value="wave-{i}">{esc(wave["title"])}</option>' for i, wave in enumerate(waves))
        panels = "".join(
            f'<figure class="figure" id="wave-{i}" data-wave><figcaption>{esc(wave["title"])}</figcaption>'
            f'{waveform(wave, source, output)}</figure>' for i, wave in enumerate(waves)
        )
        figures = (f'<label class="wave-select" hidden>查看工况 <select id="wave-select" data-wave-select aria-controls="wave-panels">'
                   f'{selection}</select></label><div id="wave-panels">{panels}</div>')
    return '<section class="block" id="waves"><h2>瞬态波形</h2>' + figures + '</section>'


def sizing_scatter(rows: list[dict]) -> str:
    measured = [row for row in rows if all(type(row.get(key)) in (float, int) and math.isfinite(row[key])
                                         for key in ("nominal_delay_ps", "nominal_energy_fj"))]
    if len(measured) < 2:
        return ""
    delay = [row["nominal_delay_ps"] for row in measured]
    energy = [row["nominal_energy_fj"] for row in measured]
    left, right, top, bottom = 65, 826, 17, 162
    x_lo, x_hi, y_lo, y_hi = min(delay), max(delay), min(energy), max(energy)
    x_pad = max((x_hi - x_lo) * .1, 1)
    y_pad = max((y_hi - y_lo) * .1, 1)
    x_lo, x_hi, y_lo, y_hi = x_lo - x_pad, x_hi + x_pad, y_lo - y_pad, y_hi + y_pad
    to_x = lambda value: left + (value - x_lo) / (x_hi - x_lo) * (right - left)
    to_y = lambda value: bottom - (value - y_lo) / (y_hi - y_lo) * (bottom - top)
    marks = []
    for i in range(6):
        value = x_lo + (x_hi - x_lo) * i / 5
        px = to_x(value)
        marks.append(f'<path d="M{px:.1f} {top} V{bottom}" stroke="#dfe8eb"/><text x="{px:.1f}" y="181" text-anchor="middle">{readable_number(value,1)}</text>')
    for i in range(4):
        value = y_lo + (y_hi - y_lo) * i / 3
        py = to_y(value)
        marks.append(f'<path d="M{left} {py:.1f} H{right}" stroke="#dfe8eb"/><text x="{left-7}" y="{py+4:.1f}" text-anchor="end">{readable_number(value,1)}</text>')
    marks.append(f'<text x="{(left+right)/2:.1f}" y="203" text-anchor="middle">标称延迟 (ps)</text><text x="12" y="14">fJ</text>')
    for row in measured:
        delay_ps, energy_fj = row["nominal_delay_ps"], row["nominal_energy_fj"]
        title = esc(f'{row["id"]} · {readable_number(delay_ps)} ps · {readable_number(energy_fj)} fJ')
        color = "#087669" if row.get("selected") else "#aa5925" if row.get("baseline") else "#69818f"
        radius = 6 if row.get("selected") or row.get("baseline") else 4
        marks.append(f'<circle cx="{to_x(delay_ps):.1f}" cy="{to_y(energy_fj):.1f}" r="{radius}" fill="{color}" stroke="#fff"><title>{title}</title></circle>')
    return ('<div class="plot-wrap" tabindex="0" role="region" aria-label="尺寸扫描散点图">'
            f'<svg class="plot" viewBox="0 0 850 215" role="img" aria-label="比较各候选尺寸的标称延迟和每次判决能量">{"".join(marks)}</svg></div>'
            '<div class="chart-key"><span><i style="--color:#087669"></i>选用</span>'
            '<span><i style="--color:#aa5925"></i>基线</span><span><i style="--color:#69818f"></i>其他候选</span></div>')


def overview(summary: dict, config: dict) -> str:
    passed, total = summary.get("pvt_passed"), summary.get("pvt_total")
    coverage = f"{passed}/{total}" if type(passed) is int and type(total) is int else "—"
    values = (
        ("标称最大判决延迟", "nominal_delay_ps", "ps", 1),
        ("标称平均判决能量", "nominal_energy_fj", "fJ", 2),
        ("标称平均供电功耗", "avg_power_uw", "µW", 2),
        ("PVT 最慢判决", "worst_delay_ps", "ps", 1),
    )
    metrics = "".join(metric(label, readable_number(summary.get(key), digits), unit) for label, key, unit, digits in values)
    offset, bracket = summary.get("nominal_offset_mv"), summary.get("nominal_offset_bracket_uv")
    offset_value = readable_number(offset, 4)
    if isinstance(offset, (int, float)) and isinstance(bracket, (int, float)) and abs(offset) * 2000 <= bracket:
        offset_value = "约 0"
    metrics += metric("标称输入翻转阈值", offset_value, "mV")
    metrics += metric("PVT 通过", coverage)
    conditions = [("电源", "vdd_v", "V"), ("温度", "temp_c", "°C"), ("共模", "vcm_v", "V"), ("每端负载", "load_ff", "fF"),
                  ("时钟", "clock_mhz", "MHz"), ("差分输入", "diff_mv", "mV")]
    formatted = [f"{label} {'±' if key == 'diff_mv' else ''}{readable_number(config[key])} {unit}"
                 for label, key, unit in conditions if config.get(key) is not None]
    context = f'<p class="muted">{esc(" · ".join(formatted))}</p>' if formatted else ""
    return (f'<section class="block" id="summary"><h2>仿真摘要</h2>{context}'
            f'<dl class="metrics">{metrics}</dl></section>')


def result(value: object) -> str:
    if isinstance(value, bool):
        return '<span class="pass">PASS</span>' if value else '<span class="fail">FAIL</span>'
    if value is None:
        return "—"
    label = esc(value)
    return f'<span class="pass">{label}</span>' if value == "PASS" else f'<span class="fail">{label}</span>'


def numeric_cells(row: dict, keys: tuple[str, ...]) -> list[str]:
    return [cell(readable_number(row.get(key))) for key in keys]


def pvt_section(records: list[dict], config: dict, headroom: list[dict], source: Path, output: Path) -> str:
    if not records:
        return ""
    rows = []
    columns = ("vdd_v", "temp_c", "dvin_mv", "delay_ps", "energy_fj", "avg_power_uw")
    for row in records:
        run_id = row.get("run_id", "—")
        evidence = links(row, source, output)
        rows.append(("", [cell(esc(run_id), cls="test-id"), cell(esc(row.get("corner", "—"))),
                          *numeric_cells(row, columns), cell(result(row.get("outcome"))),
                          cell(f'<div class="evidence-links">{evidence}</div>' if evidence else "—")]))
    limits = [("max_delay_ps", "延迟 ≤", "ps"), ("max_energy_fj", "供电能量 ≤", "fJ")]
    criteria = [f"{label} {readable_number(config[key])} {unit}" for key, label, unit in limits if config.get(key) is not None]
    subtitle = f'<p class="muted">{esc(" · ".join(criteria))}</p>' if criteria else ""
    headers = ["运行编号", "工艺角", "VDD (V)", "温度 (°C)", "ΔVIN (mV)", "延迟 (ps)", "能量 (fJ)", "功耗 (µW)", "结果", "证据"]
    return (f'<section class="block method" id="pvt"><h2>PVT 阵列 · {len(records)} 次</h2>{subtitle}'
            f'{table(headers, rows, "PVT 仿真记录")}{headroom_table(headroom, source, output)}</section>')


def headroom_table(records: list[dict], source: Path, output: Path) -> str:
    if not records:
        return ""
    verdict = {True: '<span class="pass">范围内</span>', False: '<span class="fail">超出范围</span>'}
    columns = ("vdd_v", "temp_c", "dvin_mv", "pmos_vgs_peak_v", "pmos_vds_peak_v", "model_limit_v")
    rows = []
    for row in records:
        evidence = links(row, source, output)
        rows.append(("", [cell(esc(row.get("corner", "—"))), *numeric_cells(row, columns),
                          cell(verdict.get(row.get("within_model_limit"), "—")),
                          cell(f'<div class="evidence-links">{evidence}</div>' if evidence else "—")]))
    headers = ["工艺角", "VDD (V)", "温度 (°C)", "ΔVIN (mV)", "PMOS 峰值 |VGS| (V)",
               "PMOS 峰值 |VDS| (V)", "模型限值 (V)", "模型范围", "证据"]
    title = "供电上限与器件端口电压核对"
    return f'<details open><summary>{title}</summary>{table(headers, rows, title)}</details>'


def sizing_section(records: list[dict]) -> str:
    if not records:
        return ""
    rows = []
    edp = any("edp_fj_ps" in row for row in records)
    columns = ("win_um", "wtail_um", "nominal_delay_ps", "nominal_energy_fj", "worst_delay_ps")
    if edp:
        columns += ("edp_fj_ps",)
    for row in records:
        label = esc(row["id"])
        if row.get("baseline"):
            label += " · 基线"
        if row.get("selected"):
            label += " · 选用"
        passes = row.get("passes")
        rows.append(("is-selected" if row.get("selected") else "", [cell(label, cls="test-id"),
                     *numeric_cells(row, columns),
                     cell(result(passes) if isinstance(passes, bool) else readable_number(passes))]))
    headers = ["尺寸组合", "W 输入对 (µm)", "W 尾管 (µm)", "标称延迟 (ps)", "标称能量 (fJ)", "最慢仿真 (ps)"]
    method = ""
    if edp:
        headers.append("标称 EDP (fJ·ps)")
        method = '<p class="muted">按 TT 与低压 SS 的双极性判决筛选，在通过的组合中选标称能量延迟积最小者。</p>'
    headers.append("筛选结果")
    return (f'<section class="block" id="sizing"><h2>尺寸扫描</h2>{method}{sizing_scatter(records)}'
            f'{table(headers, rows, "尺寸扫描记录")}</section>')


def threshold_evidence(row: dict, source: Path, output: Path) -> str:
    runs = row.get("runs", [])
    evidence = []
    for point, label in (("lower_mv", "下界波形"), ("upper_mv", "上界波形")):
        run = next((item for item in runs if item.get("dvin_mv") == row.get(point)), None)
        if run and run.get("trace_url"):
            evidence.append(artifact_link(label, run["trace_url"], source, output))
    return cell(f'<div class="evidence-links">{"".join(evidence)}</div>' if evidence else "—")


def offset_section(records: list[dict], source: Path, output: Path) -> str:
    if not records:
        return ""
    rows = []
    for row in records:
        mismatch = readable_number(row.get("mismatch_pct"))
        rows.append(("", [cell(mismatch), *numeric_cells(row, ("lower_mv", "upper_mv", "offset_mv", "bracket_uv")),
                          threshold_evidence(row, source, output)]))
    headers = ["输入对尺寸扰动 (%)", "翻转下界 (mV)", "翻转上界 (mV)", "阈值估计 (mV)", "区间宽度 (µV)", "证据"]
    return f'<section class="block" id="offset"><h2>输入翻转阈值</h2>{table(headers, rows, "输入阈值和扰动敏感性")}</section>'


def offset_histogram(samples: list[float], mean: float | None) -> str:
    if not samples:
        return ""
    bin_count = min(12, max(4, math.ceil(math.sqrt(len(samples)))))
    minimum, maximum = min(samples), max(samples)
    margin = max((maximum - minimum) / 20, .0005)
    minimum, maximum = minimum - margin, maximum + margin
    interval = (maximum - minimum) / bin_count
    counts = [0] * bin_count
    for sample in samples:
        counts[min(int((sample - minimum) / interval), bin_count - 1)] += 1

    left, right, top, bottom = 51, 826, 21, 160
    x = lambda value: left + (value - minimum) / (maximum - minimum) * (right - left)
    ceiling = max(counts)
    y = lambda count: bottom - count / ceiling * (bottom - top)
    marks = []
    for count in sorted({0, ceiling // 2, ceiling}):
        py = y(count)
        marks.append(f'<path d="M{left} {py:.1f} H{right}" stroke="#dfe8eb"/><text x="{left-8}" y="{py+4:.1f}" text-anchor="end">{count}</text>')
    for index, count in enumerate(counts):
        low = minimum + index * interval
        high = low + interval
        marks.append(f'<rect x="{x(low)+3:.1f}" y="{y(count):.1f}" width="{x(high)-x(low)-6:.1f}" height="{bottom-y(count):.1f}" fill="#249384">'
                     f'<title>{readable_number(low)} 至 {readable_number(high)} mV，{count} 个样本</title></rect>')
        marks.append(f'<text x="{x(low):.1f}" y="180" text-anchor="middle">{readable_number(low, 2)}</text>')
    marks.append(f'<text x="{right}" y="180" text-anchor="middle">{readable_number(maximum, 2)}</text>')
    if type(mean) in (float, int) and minimum <= mean <= maximum:
        px = x(mean)
        marks.append(f'<path d="M{px:.1f} {top} V{bottom}" stroke="#2d4559" stroke-width="1.5" stroke-dasharray="4 3"/>')
        marks.append(f'<text x="{min(px+5,right-44):.1f}" y="16">μ</text>')
    marks.append(f'<text x="{(left+right)/2:.1f}" y="205" text-anchor="middle">输入翻转阈值 (mV)</text>')
    return ('<div class="plot-wrap" tabindex="0" role="region" aria-label="失配样本分布">'
            f'<svg class="plot" viewBox="0 0 850 217" role="img" aria-label="随机失配样本的输入翻转阈值直方图">{"".join(marks)}</svg></div>')


def monte_carlo_section(record: dict, config: dict, source: Path, output: Path) -> str:
    records = record.get("samples", [])
    if not records:
        return ""
    values = [row["offset_mv"] for row in records if type(row.get("offset_mv")) in (float, int) and math.isfinite(row["offset_mv"])]
    count = readable_number(record.get("count", len(records)), 0)
    statistics = [metric("样本数", count), *(
        metric(label, readable_number(record.get(key)), "mV")
        for key, label in (("mean_mv", "阈值均值"), ("stdev_mv", "样本标准差"), ("min_mv", "最小值"), ("max_mv", "最大值"))
    )]
    nominal_input = config.get("diff_mv")
    if isinstance(nominal_input, (int, float)) and nominal_input > 0 and values:
        exceeds_input = sum(abs(value) > nominal_input for value in values)
        statistics.append(metric(f"阈值幅值 > {readable_number(nominal_input)} mV", f"{exceeds_input}/{len(values)}"))
    rows = [("", [cell(esc(row.get("seed", "—")), cls="test-id"),
                  *numeric_cells(row, ("lower_mv", "upper_mv", "offset_mv", "bracket_uv")),
                  threshold_evidence(row, source, output)]) for row in records]
    headers = ["Seed", "翻转下界 (mV)", "翻转上界 (mV)", "阈值估计 (mV)", "区间宽度 (µV)", "证据"]
    return ('<section class="block method" id="monte-carlo"><h2>随机失配 · Monte Carlo</h2>'
            '<p class="muted">器件失配模型下的有限样本统计，用于表征输入阈值分布。</p>'
            f'<dl class="metrics">{"".join(statistics)}</dl>{offset_histogram(values, record.get("mean_mv"))}'
            f'<details><summary>样本及 Seed</summary>{table(headers, rows, "Monte Carlo 各样本测量")}</details></section>')


AXIS_LABELS = {"common_mode": "输入共模", "input_delta": "差分输入", "load": "输出负载"}


def sensitivity_section(records: list[dict], source: Path, output: Path) -> str:
    if not records:
        return ""
    rows = []
    for row in records:
        evidence = links(row, source, output)
        axis = row.get("axis", "—")
        rows.append(("", [cell(esc(AXIS_LABELS.get(axis, axis))),
                          *numeric_cells(row, ("vcm_v", "dvin_mv", "load_ff", "delay_ps", "energy_fj")),
                          cell(result(row.get("outcome"))),
                          cell(f'<div class="evidence-links">{evidence}</div>' if evidence else "—")]))
    headers = ["扫描项", "VCM (V)", "ΔVIN (mV)", "每端负载 (fF)", "延迟 (ps)", "能量 (fJ)", "结果", "证据"]
    return f'<section class="block" id="sensitivity"><h2>工况敏感性</h2>{table(headers, rows, "共模、差分输入与负载扫描")}</section>'


def convergence_table(records: list[dict], source: Path, output: Path) -> str:
    if not records:
        return ""
    rows = []
    for row in records:
        evidence = links(row, source, output)
        rows.append(("", [cell(esc(row.get("run_id", "—")), cls="test-id"),
                          *numeric_cells(row, ("delay_delta_ps", "energy_delta_fj")),
                          cell(result(row.get("outcome"))),
                          cell(f'<div class="evidence-links">{evidence}</div>' if evidence else "—")]))
    headers = ["运行编号", "延迟变化 (ps)", "能量变化 (fJ)", "结果", "证据"]
    title = "最大时间步长减半核对"
    return f'<details><summary>{title}</summary>{table(headers, rows, title)}</details>'


def schematic_section(artifacts: list[dict], summary: dict, source: Path, output: Path) -> str:
    schematic = next((a.get("url") for a in artifacts if a.get("label") == "原理图"), None)
    if not schematic or not (source.parent / schematic).is_file():
        return ""
    selected = summary.get("selected", {})
    dimensions = [(label, f'{readable_number(selected[key])} µm')
                  for key, label in (("win_um", "输入对宽度"), ("wtail_um", "尾管宽度")) if selected.get(key) is not None]
    path = esc(artifact_href(schematic, source, output))
    return ('<section class="block method schematic" id="schematic"><details>'
            f'<summary>电路原理图与选定尺寸</summary><img src="{path}" loading="lazy"'
            f' alt="StrongARM 输入差分对、再生锁存器、预充电器件和尾电流管">{details_grid(dimensions)}'
            '</details></section>')


def methods(data: dict, source: Path, output: Path) -> str:
    project = data["project"]
    definitions = "".join(f'<li>{esc(text)}</li>' for text in data.get("definitions", []))
    evidence = "".join(artifact_link(record["label"], record["url"], source, output)
                       for record in data.get("artifacts", []) if record.get("url"))
    metadata = details_grid([("器件模型", project.get("pdk")), ("仿真器", project.get("simulator")),
                             ("模型库", project.get("model_library")), ("模型库 SHA-256", project.get("model_sha256")),
                             ("生成时间 UTC", project.get("generated_utc"))])
    gloss = f'<details open><summary>测量口径</summary><ul>{definitions}</ul></details>' if definitions else ""
    bibliography = f'<div class="evidence-links">{evidence}</div>' if evidence else ""
    convergence = convergence_table(data.get("convergence", []), source, output)
    return f'<section class="block method" id="methods"><h2>测量方法与产物</h2>{metadata}{bibliography}{gloss}{convergence}</section>'


def paired_waveform(pre: dict, post: dict, row: dict, previous_post: dict | None = None) -> str:
    """Overlay the falling output on a common clock-relative time axis."""
    signal = "outn" if row["dvin_mv"] > 0 else "outp"
    traces = []
    series = [(pre, "#526779", ' stroke-dasharray="5 3"', "本版原理图前仿真")]
    if previous_post:
        series.append((previous_post, "#9c4f29", ' stroke-dasharray="3 3"', "优化前版图后仿真"))
    series.append((post, "#087669", "", "本版寄生后仿真"))
    for record, _, _, _ in series:
        clock = record["clock_cross_ns"]
        samples = [(1000 * (t - clock), v) for t, v in
                   zip(record["time_ns"], record["signals"][signal], strict=True)]
        traces.append(samples)
    first = max(-150, *(samples[0][0] for samples in traces))
    latest_decision = max((item.get("delay_ps") or 0) for item in (row["pre"], row["post"]))
    last = min(max(1200, latest_decision * 1.25), *(samples[-1][0] for samples in traces))
    if not first < 0 < last:
        raise ValueError("Physical traces do not share a clock-aligned domain")
    traces = [[(t, v) for t, v in samples if first <= t <= last] for samples in traces]
    if any(len(samples) < 2 for samples in traces):
        raise ValueError("Physical traces contain too few samples in the displayed interval")
    vdd = row["vdd_v"]
    low = min(0, *(min(v for _, v in samples) for samples in traces))
    high = max(vdd, *(max(v for _, v in samples) for samples in traces))
    width, left, right = 820, 52, 800
    top, bottom = 22, 158
    x = lambda time: left + (time - first) * (right - left) / (last - first)
    y = lambda value: bottom - (value - low) * (bottom - top) / (high - low)
    marks = []
    for voltage in (0, vdd / 2, vdd):
        level = y(voltage)
        marks.append(f'<path d="M{left} {level:.2f} H{right}" stroke="#dbe6e8"/>')
        marks.append(f'<text x="{left-7}" y="{level+4:.2f}" text-anchor="end">{readable_number(voltage)}</text>')
    for time in (first, 0, last / 3, 2 * last / 3, last):
        tick = x(time)
        dash = ' stroke-dasharray="4 3"' if time == 0 else ""
        marks.append(f'<path d="M{tick:.2f} {top} V{bottom}" stroke="#b8cbd1"{dash}/>')
        marks.append(f'<text x="{tick:.2f}" y="{bottom+20}" text-anchor="middle">{readable_number(time, 0)}</text>')
    for samples, (record, color, dash, label) in zip(traces, series, strict=True):
        times, values = zip(*samples)
        points = " ".join(f"{x(time):.2f},{y(value):.2f}" for time, value in plot_samples(times, values))
        marks.append(f'<polyline class="trace" stroke="{color}" stroke-width="2"{dash} points="{points}"/>')
        crossing = record.get("decision_cross_ns")
        if crossing is not None:
            delay = 1000 * (crossing - record["clock_cross_ns"])
            if first <= delay <= last:
                marks.append(f'<circle cx="{x(delay):.2f}" cy="{y(vdd / 2):.2f}" r="3" fill="{color}">'
                             f'<title>{label} {delay:.2f} ps</title></circle>')
    caption = f"ΔVIN {row['dvin_mv']:+g} mV · {signal.upper()}"
    legend = []
    for record, color, dash, label in series:
        crossing = record.get("decision_cross_ns")
        delay = f' · {(crossing - record["clock_cross_ns"]) * 1000:.2f} ps' if crossing is not None else ""
        legend.append(f'<span><i class="{"dashed" if dash else ""}" style="--color:{color}"></i>{label}{delay}</span>')
    aria = "、".join(label for _, _, _, label in series)
    return (f'<figure class="figure"><figcaption>{esc(caption)}</figcaption>'
            f'<div class="plot-wrap" tabindex="0" role="region" aria-label="{esc(caption)}前后仿真波形">'
            f'<svg class="plot" viewBox="0 0 {width} 208" role="img" aria-label="{aria}">'
            f'{"".join(marks)}<text x="14" y="14">V</text>'
            f'<text x="{(left+right)/2:.0f}" y="201" text-anchor="middle">相对 CLK 50% 的时间 (ps)</text></svg></div>'
            f'<div class="chart-key">{"".join(legend)}</div></figure>')


def timing_and_energy(data: dict, source: Path, baseline: tuple[dict, Path], output: Path) -> str:
    old_data, old_source = baseline
    old_cases = {row["id"]: row["post"] for row in old_data["comparisons"]}
    new_cases = {row["id"]: row["post"] for row in data["comparisons"]}
    rows = []
    for case_id, name, metric in (("ss-n", "SS · −10 mV 延迟 (ps)", "delay_ps"),
                                  ("ff-p", "FF · +10 mV 能量 (fJ)", "energy_fj"),
                                  ("ff-n", "FF · −10 mV 能量 (fJ)", "energy_fj")):
        if case_id not in old_cases or case_id not in new_cases:
            continue
        prior = old_cases[case_id]
        current = new_cases[case_id]
        values = (prior.get(metric), current.get(metric))
        numbers = [cell(f"{number:.2f}" if number is not None else "—") for number in values]
        old_log = artifact_link("优化前", prior["log_url"], old_source, output) if prior.get("log_url") else ""
        new_log = artifact_link("优化后", current["log_url"], source, output) if current.get("log_url") else ""
        rows.append(("", [cell(name), *numbers, cell(result(current.get("outcome"))),
                          cell(f'<div class="evidence-links">{old_log}{new_log}</div>')]))
    return table(["测量项", "优化前", "优化后", "本版结果", "仿真日志"], rows, "慢角延迟与快角能量") if rows else ""


def output_timing_note(analysis: tuple[dict, Path] | None) -> str:
    if not analysis:
        return ""
    for row in analysis[0]["rows"]:
        if row["id"] == "ss-n" and all("output_80_to_50_ps" in row[side] for side in ("before", "after")):
            before, after = row["before"], row["after"]
            return ('<p class="muted">SS −10 mV 下，CLK 过半到 OUTP 降至 80% VDD 的时间由 '
                    f'{before["clock_to_80_ps"]:.2f} 变为 {after["clock_to_80_ps"]:.2f} ps。OUTP 从 80% '
                    f'降到 50% VDD 的时间由 {before["output_80_to_50_ps"]:.2f} 变为 {after["output_80_to_50_ps"]:.2f} ps。</p>')
    return ""


def layout_iteration(data: dict, baseline: tuple[dict, Path] | None, output: Path) -> str:
    if not baseline:
        return ""
    initial, path = baseline
    previous = {row["id"]: row for row in initial["comparisons"]}
    headers = ["工况", "优化前能量 (fJ)", "优化后能量 (fJ)", "优化前延迟 (ps)", "优化后延迟 (ps)", "优化前结果", "优化后结果", "优化前证据"]
    rows = []
    for row in data["comparisons"]:
        old = previous.get(row["id"])
        if not old:
            continue
        scope = f'{row["corner"].upper()} · {row["vdd_v"]:g} V · {row["temp_c"]:g} °C · {row["dvin_mv"]:+g} mV'
        old_run, new_run = old["post"], row["post"]
        values = (old_run.get("energy_fj"), new_run.get("energy_fj"), old_run.get("delay_ps"), new_run.get("delay_ps"))
        evidence = links(old_run, path, output)
        rows.append(("", [cell(esc(scope)), *(cell(f"{value:.2f}" if value is not None else "—") for value in values),
                          cell(result(old_run.get("outcome"))), cell(result(new_run.get("outcome"))),
                          cell(f'<div class="evidence-links">{evidence}</div>')]))
    return (f'<details><summary>查看版图优化前后的后仿真</summary>{table(headers, rows, "版图优化对照")}'
            f'<div class="evidence-links">{artifact_link("优化前的检查及测量数据", path.name, path, output)}</div></details>')


def energy_section(analysis: tuple[dict, Path] | None, output: Path, *, expanded: bool = True) -> str:
    if not analysis:
        return ""
    data, source = analysis
    rows = []
    for row in data["rows"]:
        if row["corner"].lower() != "ff":
            continue
        before, after = row["before"], row["after"]
        values = (before["evaluate_fj"], after["evaluate_fj"], before["recharge_fj"], after["recharge_fj"],
                  before["total_fj"], after["total_fj"])
        rows.append(("", [cell(f'{row["dvin_mv"]:+g} mV'), *(cell(f"{value:.2f}") for value in values)]))
    headers = ["FF 输入差分", "评估段 · 优化前 (fJ)", "评估段 · 优化后 (fJ)", "预充段 · 优化前 (fJ)", "预充段 · 优化后 (fJ)",
               "每周期优化前 (fJ)", "每周期优化后 (fJ)"]
    open_attr = " open" if expanded else ""
    return (f'<details{open_attr}><summary>FF 能量按时钟阶段分解</summary>'
            '<p class="muted">以 CLK 下降穿过 VDD/2 为界，将一个完整周期的核心供电能量拆成评估与预充两段。</p>'
            f'{table(headers, rows, "FF 能量分解")}'
            f'<div class="evidence-links">{artifact_link("各工况分段积分数据", source.name, source, output)}</div></details>')


def physical_section(data: dict, source: Path, output: Path, baseline: tuple[dict, Path] | None = None,
                     analysis: tuple[dict, Path] | None = None, focus: str | None = None) -> str:
    case_rows = data.get("comparisons", [])
    layout = data.get("layout", {})
    drc, lvs, pex = (data.get(key, {}) for key in ("drc", "lvs", "pex"))
    checks = []
    for title, record, description, artifacts in (
        ("DRC", drc, f"违规数 {readable_number(drc.get('violations'), 0)}",
         (("log_url", "DRC 日志"), ("report_url", "规则报告"))),
        ("LVS", lvs, "版图抽取网表对原理图",
         (("report_url", "LVS 对照"), ("log_url", "LVS 日志"), ("reference_url", "参考网表"), ("extracted_url", "抽取网表"))),
        ("寄生提取", pex, f"{readable_number(pex.get('resistors'), 0)} 个 R · {readable_number(pex.get('capacitors'), 0)} 个 C",
         (("log_url", "提取日志"), ("netlist_url", "寄生网表"), ("resistance_url", "电阻提取中间结果"))),
    ):
        if record:
            checks.append(("", [cell(title), cell(result(record.get("status"))), cell(esc(description)),
                                cell(f'<div class="evidence-links">{links(record, source, output, artifacts)}</div>')]))
    rows = []
    wave_by_id = {wave["id"]: wave for wave in data.get("waveforms", [])}
    old_data = baseline[0] if baseline else {}
    old_case_by_id = {row["id"]: row for row in old_data.get("comparisons", [])}
    old_wave_by_id = {wave["id"]: wave for wave in old_data.get("waveforms", [])}
    figures, options = [], []
    selection = focus or ("ff-n" if analysis else None)
    for row in case_rows:
        pre, post = row["pre"], row["post"]
        difference = []
        for key in ("delay_ps", "energy_fj"):
            values = (pre.get(key), post.get(key))
            delta = values[1] - values[0] if all(type(value) in (int, float) for value in values) else None
            difference.extend(cell(readable_number(value, 2)) for value in (*values, delta))
        scope = f'{row["corner"].upper()} · {row["vdd_v"]:g} V · {row["temp_c"]:g} °C · {row["dvin_mv"]:+g} mV'
        run_links = "".join(
            links(item, source, output, tuple((key, f"{stage}{label}") for key, label in RUN_LINKS))
            for stage, item in (("前仿真", pre), ("后仿真", post)))
        rows.append(("", [cell(esc(scope)), *difference, cell(result(post.get("outcome"))),
                          cell(f'<div class="evidence-links">{run_links}</div>')]))
        if pre["run_id"] in wave_by_id and post["run_id"] in wave_by_id:
            key = f"physical-wave-{len(figures)}"
            selected = " selected" if row["id"] == selection else ""
            options.append(f'<option value="{key}"{selected}>{esc(scope)}</option>')
            old_post = old_case_by_id.get(row["id"], {}).get("post", {})
            old_wave = old_wave_by_id.get(old_post.get("run_id"))
            figure = paired_waveform(wave_by_id[pre["run_id"]], wave_by_id[post["run_id"]], row, old_wave)
            figures.append(f'<div id="{key}" data-wave>{figure}</div>')
    preview = ""
    if layout.get("svg_url"):
        url = artifact_href(layout["svg_url"], source, output)
        preview = ('<details><summary>查看版图</summary>'
                   f'<div class="plot-wrap"><img class="plot" src="{esc(url)}" alt="比较器实际版图"></div></details>')
    layout_links = links(layout, source, output, (("gds_url", "GDS"), ("mag_url", "Magic 版图"),
                                                ("svg_url", "版图预览"), ("generator_url", "版图生成脚本"),
                                                ("gds_drc_url", "GDS 回读 DRC 日志"), ("schematic_url", "本版前仿真网表")))
    checklist = table(["检查", "结果", "测量范围", "证据"], checks, "版图检查") if checks else ""
    comparison = table(["条件", "前延迟 (ps)", "后延迟 (ps)", "Δ延迟 (ps)", "前能量 (fJ)",
                        "后能量 (fJ)", "Δ能量 (fJ)", "后仿真", "证据"], rows, "前后仿真对照") if rows else ""
    waveforms = "".join(figures)
    if len(figures) > 1:
        waveforms = (f'<label class="wave-select" hidden>查看工况 <select data-wave-select aria-controls="physical-wave-panels">'
                     f'{"".join(options)}</select></label><div id="physical-wave-panels">{waveforms}</div>')
    conditions = [pex.get("method")]
    for key, label, unit in (("vcm_v", "共模", "V"), ("load_ff", "每侧负载", "fF")):
        values = {row.get(key) for row in case_rows}
        if len(values) == 1 and None not in values:
            conditions.append(f"{label} {readable_number(next(iter(values)))} {unit}")
    scope = " · ".join(condition for condition in conditions if condition)
    note = f'<p class="muted">{esc(scope)}</p>' if scope else ""
    timing = timing_and_energy(data, source, baseline, output) if baseline and focus == "ss-n" else ""
    timing_note = output_timing_note(analysis) if timing else ""
    return (f'<section class="block" id="physical"><h2>版图与后仿真</h2>{note}'
            f'{timing}{timing_note}{energy_section(analysis, output, expanded=not timing)}{layout_iteration(data, baseline, output)}{waveforms}'
            f'<div class="evidence-links">{layout_links}</div>{checklist}{preview}{comparison}</section>')


def render(data: dict, source: Path, output: Path, *, physical: tuple[dict, Path] | None = None,
           baseline: tuple[dict, Path] | None = None, analysis: tuple[dict, Path] | None = None,
           focus: str | None = None) -> None:
    if source.resolve() == output.resolve():
        raise ValueError("The report HTML must be written to a different path from the source JSON")
    project = data["project"]
    title = esc(project["title"])
    topology = f'<p>{esc(project["topology"])}</p>' if project.get("topology") else ""
    sections = [
        ("summary", "摘要", overview(data.get("summary", {}), data.get("config", {}))),
        ("schematic", "电路", schematic_section(data.get("artifacts", []), data.get("summary", {}), source, output)),
        ("physical", "版图与后仿真", physical_section(*physical, output, baseline, analysis, focus) if physical else ""),
        ("waves", "波形", waveform_section(data.get("waveforms", []), source, output)),
        ("pvt", "PVT", pvt_section(data.get("pvt", []), data.get("config", {}), data.get("headroom", []), source, output)),
        ("sizing", "尺寸", sizing_section(data.get("sizing", []))),
        ("offset", "阈值", offset_section(data.get("offset", []), source, output)),
        ("monte-carlo", "失配", monte_carlo_section(data.get("monte_carlo", {}), data.get("config", {}), source, output)),
        ("sensitivity", "工况", sensitivity_section(data.get("sensitivity", []), source, output)),
        ("methods", "证据", methods(data, source, output)),
    ]
    nav = "".join(f'<a href="#{anchor}">{label}</a>' for anchor, label, section in sections if section)
    body = "".join(section for _, _, section in sections)
    page = f'''<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{title}</title>
  <style>{STYLE}</style>
</head>
<body>
  <header class="mast"><div class="mast-inner"><span>比较器表征</span><nav aria-label="报告目录">{nav}</nav></div></header>
  <main><div class="intro"><h1>{title}</h1>{topology}</div>{body}</main>
  <script>
    for (const waveChoice of document.querySelectorAll("[data-wave-select]")) {{
      const group = document.getElementById(waveChoice.getAttribute("aria-controls"));
      function showWave() {{
        for (const figure of group.querySelectorAll("[data-wave]")) {{
          figure.hidden = figure.id !== waveChoice.value;
        }}
      }}
      waveChoice.addEventListener("change", showWave);
      waveChoice.closest("label").hidden = false;
      showWave();
    }}
  </script>
</body>
</html>
'''
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(page, encoding="utf-8", newline="\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path, help="characterization result JSON")
    parser.add_argument("--out", type=Path, help="output HTML (default: report.html beside the JSON)")
    parser.add_argument("--physical", type=Path, help="physical verification and post-layout results JSON")
    parser.add_argument("--physical-baseline", type=Path, help="initial layout post-simulation results JSON")
    parser.add_argument("--energy-breakdown", type=Path, help="paired extracted energy by clock phase")
    parser.add_argument("--focus", choices=("ss-n", "ff-n"), help="initial physical waveform and comparison focus")
    args = parser.parse_args()
    source = args.data.resolve()
    output = args.out.resolve() if args.out else source.with_name("report.html")
    data = json.loads(source.read_text(encoding="utf-8-sig"))
    physical = (json.loads(args.physical.read_text(encoding="utf-8-sig")), args.physical.resolve()) if args.physical else None
    baseline = (json.loads(args.physical_baseline.read_text(encoding="utf-8-sig")), args.physical_baseline.resolve()) if args.physical_baseline else None
    analysis = (json.loads(args.energy_breakdown.read_text(encoding="utf-8-sig")), args.energy_breakdown.resolve()) if args.energy_breakdown else None
    render(data, source, output, physical=physical, baseline=baseline, analysis=analysis, focus=args.focus)
    print(output)


if __name__ == "__main__":
    main()
