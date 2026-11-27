#!/usr/bin/env python3
"""Generate the editable SKY130A StrongARM layout on the 5 nm Magic grid."""

from __future__ import annotations

import argparse
from collections import defaultdict
from dataclasses import dataclass, replace
from html import escape
from pathlib import Path


ROOT = Path(__file__).resolve().parent
GRID_NM = 5
ACTIVE_REACH_NM = {"refined": 430, "balanced": 430, "robust": 430, "timing": 430, "energy": 430, "compact": 450, "wide": 1130}
BASELINE_PITCH_NM = 3000
ENERGY_PITCH_NM = 2000
CLOCK_STACK_CLEARANCE_NM = 955
PORTS = ("inp", "inn", "clk", "outp", "outn", "vdd", "vss")
LAYERS = (
    "nwell", "nmos", "pmos", "ndiff", "pdiff", "nsubdiff", "psubdiff",
    "poly", "ndiffc", "pdiffc", "nsubdiffcont", "psubdiffcont", "polycont",
    "locali", "viali", "metal1", "via1", "metal2", "via2", "metal3", "via3", "metal4",
)
ACTIVE_CONTACTS = ("ndiffc", "pdiffc", "nsubdiffcont", "psubdiffcont", "polycont")
CONTACT_ON_LAYER = {
    "ndiff": ("ndiffc",), "pdiff": ("pdiffc",), "nsubdiff": ("nsubdiffcont",),
    "psubdiff": ("psubdiffcont",), "poly": ("polycont",),
    "locali": (*ACTIVE_CONTACTS, "viali"), "metal1": ("viali", "via1"),
    "metal2": ("via1", "via2"), "metal3": ("via2", "via3"), "metal4": ("via3",),
}
TRACKS = {
    "vss": -3600, "inp": 1300, "inn": 1300, "tail": 4300,
    "dinp": 7100, "dinn": 7100, "outn": 10300, "outp": 11400,
    "clk": 14800, "vdd": 16200,
}
COLORS = {
    "nwell": ("#8ba88b", 0.23), "nmos": ("#7c4535", 0.92), "pmos": ("#8d4c5a", 0.92),
    "ndiff": ("#6c9b55", 0.80), "pdiff": ("#a9ad55", 0.78), "nsubdiff": ("#5a864c", 0.80),
    "psubdiff": ("#6c7060", 0.80), "poly": ("#a2554d", 0.85), "locali": ("#718d9e", 0.72),
    "metal1": ("#6078b0", 0.73), "metal2": ("#246d86", 0.53), "metal3": ("#bb8040", 0.68),
    "via1": ("#253754", 0.83), "via2": ("#4a3932", 0.90), "viali": ("#526272", 0.78),
    "via3": ("#87196a", 0.86), "metal4": ("#925087", 0.72),
}


@dataclass(frozen=True)
class Rect:
    x0: int
    y0: int
    x1: int
    y1: int

    def intersects(self, other: Rect) -> bool:
        return self.x0 < other.x1 and other.x0 < self.x1 and self.y0 < other.y1 and other.y0 < self.y1

    def minus(self, other: Rect) -> list[Rect]:
        if not self.intersects(other):
            return [self]
        left, right = max(self.x0, other.x0), min(self.x1, other.x1)
        bottom, top = max(self.y0, other.y0), min(self.y1, other.y1)
        remainder = (
            Rect(self.x0, self.y0, left, self.y1), Rect(right, self.y0, self.x1, self.y1),
            Rect(left, self.y0, right, bottom), Rect(left, top, right, self.y1),
        )
        return [shape for shape in remainder if shape.x0 < shape.x1 and shape.y0 < shape.y1]

    def mag(self) -> str:
        return " ".join(str(value // GRID_NM) for value in (self.x0, self.y0, self.x1, self.y1))


@dataclass(frozen=True)
class Device:
    name: str
    family: str
    x: int
    y: int
    width: int
    length: int
    drain: str
    gate: str
    source: str


DEVICES = (
    Device("XTAIL", "n", 0, 0, 4500, 150, "tail", "clk", "vss"),
    Device("XINP", "n", -3000, 3100, 4000, 180, "dinp", "inp", "tail"),
    Device("XINN", "n", 3000, 3100, 4000, 180, "dinn", "inn", "tail"),
    Device("XNL", "n", -6000, 6500, 1500, 150, "outn", "outp", "dinp"),
    Device("XNR", "n", 6000, 6500, 1500, 150, "outp", "outn", "dinn"),
    Device("XPL", "p", -9000, 9600, 1800, 150, "outn", "outp", "vdd"),
    Device("XPR", "p", 9000, 9600, 1800, 150, "outp", "outn", "vdd"),
    Device("XRIP", "p", -12000, 12200, 1200, 150, "dinp", "clk", "vdd"),
    Device("XRIN", "p", 12000, 12200, 1200, 150, "dinn", "clk", "vdd"),
    Device("XRON", "p", -15000, 8900, 1200, 150, "outn", "clk", "vdd"),
    Device("XROP", "p", 15000, 8900, 1200, 150, "outp", "clk", "vdd"),
)

ENERGY_WIDTH_NM = {
    "XTAIL": 2350, "XINP": 2800, "XINN": 2800, "XNL": 1200, "XNR": 1200,
    "XPL": 550, "XPR": 550, "XRIP": 500, "XRIN": 500, "XRON": 500, "XROP": 500,
}
ENERGY_ROW_NM = {"XPL": 10100, "XPR": 10100, "XRON": 9350, "XROP": 9350}


@dataclass(frozen=True)
class RoutedLayout:
    pitch_nm: int
    width_nm: dict[str, int]
    length_nm: dict[str, int]
    row_nm: dict[str, int]


ROUTED_LAYOUTS = {
    "refined": RoutedLayout(
        2000,
        {
            "XTAIL": 1720, "XINP": 6400, "XINN": 6400, "XNL": 980,
            "XNR": 980, "XPL": 420, "XPR": 420, "XRIP": 420,
            "XRIN": 420, "XRON": 420, "XROP": 420,
        },
        {"XINP": 330, "XINN": 330},
        {
            "XPL": 10250, "XPR": 10250, "XRON": 9350, "XROP": 9350,
            "XINP": 2150, "XINN": 2150,
        },
    ),
    "balanced": RoutedLayout(
        2000,
        {
            "XTAIL": 1500, "XINP": 6600, "XINN": 6600, "XNL": 960,
            "XNR": 960, "XPL": 420, "XPR": 420, "XRIP": 420,
            "XRIN": 420, "XRON": 420, "XROP": 420,
        },
        {'XINP': 300, 'XINN': 300},
        {'XPL': 10250, 'XPR': 10250, 'XRON': 9350, 'XROP': 9350, 'XINP': 2050, 'XINN': 2050},
    ),
    "robust": RoutedLayout(
        2000,
        {
            "XTAIL": 1950, "XINP": 5300, "XINN": 5300, "XNL": 1100,
            "XNR": 1100, "XPL": 420, "XPR": 420, "XRIP": 420,
            "XRIN": 420, "XRON": 420, "XROP": 420,
        },
        {"XINP": 220, "XINN": 220},
        {
            "XPL": 10250, "XPR": 10250, "XRON": 9350, "XROP": 9350,
            "XINP": 2700, "XINN": 2700,
        },
    ),
    "energy": RoutedLayout(ENERGY_PITCH_NM, ENERGY_WIDTH_NM, {}, ENERGY_ROW_NM),
    "timing": RoutedLayout(
        2000,
        {
            "XTAIL": 2150, "XINP": 3800, "XINN": 3800, "XNL": 1200,
            "XNR": 1200, "XPL": 550, "XPR": 550, "XRIP": 500,
            "XRIN": 500, "XRON": 500, "XROP": 500,
        },
        {'XINP': 150, 'XINN': 150},
        {'XPL': 10100, 'XPR': 10100, 'XRON': 9350, 'XROP': 9350},
    ),
}


class Layout:
    def __init__(self, active_reach: int, devices: tuple[Device, ...] = DEVICES, *, clock_on_metal4: bool = False) -> None:
        self.active_reach = active_reach
        self.devices = devices
        self.clock_on_metal4 = clock_on_metal4
        self.shapes: dict[str, list[Rect]] = defaultdict(list)
        self.columns: dict[str, list[int]] = defaultdict(list)
        self.labels: dict[str, tuple[int, int]] = {}

    def rect(self, layer: str, x0: int, y0: int, x1: int, y1: int) -> None:
        if x0 >= x1 or y0 >= y1 or any(coord % GRID_NM for coord in (x0, y0, x1, y1)):
            raise ValueError(f"Invalid {layer} rectangle {(x0, y0, x1, y1)}")
        self.shapes[layer].append(Rect(x0, y0, x1, y1))

    def square(self, layer: str, x: int, y: int, half: int) -> None:
        self.rect(layer, x - half, y - half, x + half, y + half)

    def lift(self, net: str, x: int, y: int) -> None:
        if self.clock_on_metal4 and net == "clk":
            self.lift_clock(x, y)
            return
        track = TRACKS[net]
        if abs(y - track) < 315:
            raise ValueError(f"Vias for {net} overlap at ({x}, {y})")
        self.square("via1", x, y, 130)
        self.square("via2", x, track, 140)
        if self.clock_on_metal4 and net not in ("vdd", "vss") and abs(y - track) >= 600:
            # Preserve via enclosures while reducing capacitance along signal branches.
            self.square("metal2", x, y, 180)
            self.square("metal2", x, track, 190)
            self.rect("metal2", x - 100, min(y, track), x + 100, max(y, track))
        else:
            self.rect("metal2", x - 200, min(y, track) - 205, x + 200, max(y, track) + 205)
        self.columns[net].append(x)

    def lift_clock(self, x: int, y: int) -> None:
        # Keep each M1-to-M4 stack clear of the signal and supply tracks on M3.
        tracks = {track for net, track in TRACKS.items() if net != "clk"}
        stack_y = next(candidate for distance in range(0, 11000, GRID_NM)
                       for candidate in (y - distance, y + distance)
                       if all(abs(candidate - track) >= CLOCK_STACK_CLEARANCE_NM for track in tracks))
        if y != stack_y:
            self.rect("metal1", x - 220, min(y, stack_y) - 220, x + 220, max(y, stack_y) + 220)
        self.square("via1", x, stack_y, 130)
        self.square("via2", x, stack_y, 140)
        self.square("via3", x, stack_y, 160)
        self.square("metal2", x, stack_y, 230)
        self.square("metal3", x, stack_y, 250)
        track = TRACKS["clk"]
        self.rect("metal4", x - 170, min(stack_y, track) - 170, x + 170, max(stack_y, track) + 170)
        self.columns["clk"].append(x)

    def bus_layer(self, net: str) -> str:
        return "metal4" if self.clock_on_metal4 and net == "clk" else "metal3"

    def diffusion_contact(self, net: str, layer: str, x: int, y: int, half: int, landing: int,
                          cut_x: int | None = None) -> None:
        # The cut centres alternate by 200 nm so licon and mcon retain their own LI tiles.
        cut_x = x if cut_x is None else cut_x
        rows = (half - 190) // 400
        positions = [y + row * 400 for row in range(-rows, rows + 1)]
        for yy in positions:
            self.square(layer, cut_x, yy, 85)
        contact_rows = positions if cut_x == x else (positions[1::3] or positions)
        mcon_positions = [yy + 200 for yy in contact_rows]
        for yy in mcon_positions:
            self.square("viali", x, yy, 85)
        self.rect("locali", cut_x - 200, positions[0] - 195, cut_x + 200,
                  max(positions[-1], mcon_positions[-1]) + 195)
        if cut_x != x:
            for yy in mcon_positions:
                self.rect("locali", min(x, cut_x) - 185, yy - 185, max(x, cut_x) + 185, yy + 185)
        self.rect("metal1", x - 220, mcon_positions[0] - 220, x + 220, landing + 220)
        self.lift(net, x, landing)

    def transistor(self, device: Device, *, contact_offset: int = 300) -> None:
        x, y, family = device.x, device.y, device.family
        half_width, half_length = device.width // 2, device.length // 2
        bottom, top = y - half_width, y + half_width
        self.rect(family + "mos", x - half_length, bottom, x + half_length, top)
        self.rect(family + "diff", x - self.active_reach, bottom, x - half_length, top)
        self.rect(family + "diff", x + half_length, bottom, x + self.active_reach, top)

        gate_pad = top + 620
        gate_mcon = top + 920
        landing = top + 1350
        self.rect("poly", x - half_length, bottom - 260, x + half_length, bottom)
        self.rect("poly", x - half_length, top, x + half_length, gate_pad)
        self.square("poly", x, gate_pad, 205)
        self.square("polycont", x, gate_pad, 85)
        self.rect("locali", x - 200, gate_pad - 195, x + 200, gate_mcon + 195)
        self.square("viali", x, gate_mcon, 85)
        self.rect("metal1", x - 220, gate_mcon - 220, x + 220, landing + 220)
        self.lift(device.gate, x, landing)

        # Mirror the differential halves geometrically, keeping gates on the centre column.
        drain_x = x + (700 if x > 0 else -700)
        source_x = 2 * x - drain_x
        drain_cut = None if self.active_reach == ACTIVE_REACH_NM["wide"] else x + (contact_offset if x > 0 else -contact_offset)
        source_cut = None if drain_cut is None else 2 * x - drain_cut
        self.diffusion_contact(device.drain, family + "diffc", drain_x, y, half_width, landing, drain_cut)
        self.diffusion_contact(device.source, family + "diffc", source_x, y, half_width, landing, source_cut)

    def tap(self, family: str, net: str, x: int, y: int) -> None:
        self.rect(family + "subdiff", x - 350, y - 660, x + 350, y + 660)
        self.diffusion_contact(net, family + "subdiffcont", x, y, 660, y + 1050)

    def buses(self) -> None:
        for net, columns in self.columns.items():
            left, right = min(columns), max(columns)
            track = TRACKS[net]
            half = 385 if net in ("vdd", "vss") else 220
            extension = 570 if net in PORTS else 275
            if self.clock_on_metal4:
                if net not in ("vdd", "vss"):
                    half = 170 if net == "clk" else 165
                if net in PORTS:
                    extension = 430
            self.rect(self.bus_layer(net), left - extension, track - half, right + extension, track + half)
            # Keep the pin labels away from the local via stacks.
            self.labels[net] = (left - extension + 160, track)

    def plane_rectangles(self, layer: str) -> list[Rect]:
        # Magic contact tiles already carry the material on each joined plane.
        shapes = self.shapes[layer]
        for contact in CONTACT_ON_LAYER.get(layer, ()):
            for cut in self.shapes[contact]:
                shapes = [piece for shape in shapes for piece in shape.minus(cut)]
        return shapes

    def magic(self) -> str:
        lines = ["magic", "tech sky130A", "magscale 1 2", "timestamp 0"]
        for layer in LAYERS:
            shapes = self.plane_rectangles(layer)
            if shapes:
                lines.append(f"<< {layer} >>")
                lines.extend(f"rect {shape.mag()}" for shape in shapes)
        lines.append("<< labels >>")
        names = (*PORTS, "dinp", "dinn", "tail")
        for index, name in enumerate(names, start=1):
            x, y = self.labels[name]
            placement = Rect(x - 45, y - 45, x + 45, y + 45).mag()
            lines.append(f"rlabel {self.bus_layer(name)} {placement} 0 {name}")
            if name in PORTS:
                lines.append(f"port {index} nsew")
        lines.append("<< end >>")
        return "\n".join(lines) + "\n"

    def svg(self) -> str:
        # Draw the very same physical masks used to produce the editable cell.
        scale = 0.027
        xx = lambda x: 45 + (x + 17600) * scale
        yy = lambda y: 65 + (17200 - y) * scale
        content = [
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1230 710" role="img" aria-labelledby="title desc">',
            '<title id="title">SKY130A StrongARM comparator physical layout</title>',
            '<desc id="desc">Editable-layout mask overview with eleven labeled MOS devices, '
            'mirrored differential halves, body taps, and seven external ports.</desc>',
            '<rect width="1230" height="710" fill="#fbfaf6"/>',
            '<g font-family="system-ui,sans-serif" fill="#24343a">',
            '<text x="42" y="40" font-size="24" font-weight="650">StrongARM transistor layout</text>',
            '<text x="1008" y="40" font-size="15" text-anchor="end">SKY130A · mask view</text>',
            '<rect x="42" y="64" width="966" height="590" fill="#ffffff" stroke="#ccd1ca"/>',
        ]
        for layer in LAYERS:
            color, opacity = COLORS.get(layer, ("#423e3a", 0.9))
            content.append(f'<g id="{layer}" fill="{color}" opacity="{opacity}">')
            for rect in self.shapes[layer]:
                content.append(f'<rect x="{xx(rect.x0):.2f}" y="{yy(rect.y1):.2f}" '
                               f'width="{(rect.x1 - rect.x0) * scale:.2f}" height="{(rect.y1 - rect.y0) * scale:.2f}"/>')
            content.append('</g>')
        content.append('<g font-size="11" text-anchor="middle" font-weight="600">')
        for device in self.devices:
            x = xx(device.x)
            y = yy(device.y - device.width // 2 - 450)
            content.append(f'<rect x="{x - 19:.2f}" y="{y - 10:.2f}" width="38" height="13" rx="2" '
                           'fill="#fbfaf6" stroke="#d6d7d0" stroke-width="0.7"/>')
            content.append(f'<text x="{x:.2f}" y="{y:.2f}">{escape(device.name)}</text>')
        content.append('</g>')
        for name in PORTS:
            x, y = self.labels[name]
            content.append(f'<circle cx="{xx(x):.2f}" cy="{yy(y):.2f}" r="3.2" fill="#443122"/>')
            content.append(f'<rect x="{xx(x) + 5:.2f}" y="{yy(y) - 19:.2f}" width="43" height="15" rx="2" '
                           'fill="#3a4a50"/>')
            content.append(f'<text x="{xx(x) + 26.5:.2f}" y="{yy(y) - 8:.2f}" font-size="11" font-weight="650" '
                           f'text-anchor="middle" fill="#ffffff">{escape(name.upper())}</text>')
        legend = ("nwell", "ndiff", "pdiff", "poly", "locali", "metal1", "metal2", "metal3", "via2")
        if self.clock_on_metal4:
            legend += ("metal4", "via3")
        content.append('<text x="1034" y="97" font-size="15" font-weight="650">Layers</text>')
        for index, layer in enumerate(legend):
            color, opacity = COLORS[layer]
            y = 116 + 25 * index
            content.extend([f'<rect x="1034" y="{y}" width="15" height="12" fill="{color}" opacity="{opacity}"/>',
                            f'<text x="1059" y="{y + 10}" font-size="13">{layer}</text>'])
        content.extend([
            '<path d="M 46,675 h 270" stroke="#24343a" stroke-width="2"/>',
            '<path d="M 46,670 v 10 M 316,670 v 10" stroke="#24343a" stroke-width="2"/>',
            '<text x="176" y="697" font-size="13" text-anchor="middle">10 µm</text>',
            '</g></svg>',
        ])
        return "\n".join(content) + "\n"


BALANCED_ROUTE = {'cross': ['metal3', 'metal1'], 'short': ['tail', 'dinp', 'dinn', 'outp', 'outn']}
BALANCED_SHORT_NETS = frozenset(BALANCED_ROUTE["short"])


class BalancedLayout(Layout):
    def transistor(self, device):
        original = self.active_reach
        if device.name in ('XINP', 'XINN') and device.length > 310:
            self.active_reach = max(original, device.length // 2 + 270)
        try:
            is_input = device.name in ("XINP", "XINN")
            cut = max(300, device.length // 2 + 145) if is_input else 300
            super().transistor(device, contact_offset=cut)
        finally:
            self.active_reach = original

    def lift(self, net, x, y):
        if net not in ('outn','outp') or 'cross' not in BALANCED_ROUTE:
            return super().lift(net,x,y)
        west = x < 0
        drain = (net == 'outn') == west
        low = drain != BALANCED_ROUTE.get('drains_upper',False)
        track = TRACKS['outn' if low else 'outp']
        old = TRACKS[net]
        TRACKS[net] = track
        try:
            return super().lift(net,x,y)
        finally:
            TRACKS[net] = old

    def diffusion_contact(self, net, layer, x, y, half, landing, cut_x=None):
        if cut_x is None or net not in BALANCED_SHORT_NETS:
            return super().diffusion_contact(net,layer,x,y,half,landing,cut_x)
        cut_rows = (half - 190) // 400
        positions = [y + row * 400 for row in range(-cut_rows,cut_rows+1)]
        mcon = [yy+200 for yy in (positions[1::3] or positions)]
        short = y + 200
        track = TRACKS[net]
        if net in ('outn','outp') and 'cross' in BALANCED_ROUTE:
            drain = (net == 'outn') == (x < 0)
            low = drain != BALANCED_ROUTE.get('drains_upper',False)
            track = TRACKS['outn' if low else 'outp']
        if abs(short-track) < 400 or short < mcon[0]:
            return super().diffusion_contact(net,layer,x,y,half,landing,cut_x)
        for yy in positions:
            self.square(layer,cut_x,yy,85)
        for yy in mcon:
            self.square('viali',x,yy,85)
        self.rect('locali',cut_x-200,positions[0]-195,cut_x+200,max(positions[-1],mcon[-1])+195)
        for yy in mcon:
            self.rect('locali',min(x,cut_x)-185,yy-185,max(x,cut_x)+185,yy+185)
        self.rect('metal1',x-220,mcon[0]-220,x+220,max(short,mcon[-1])+220)
        self.lift(net,x,short)

    def bridge(self, net, plane, x, yw, ye):
        # A crossover keeps the near-side drain rail and cross-coupled gate rail
        # geometrically mirrored across the two halves of the layout.
        half = {'metal1': 170, 'metal2': 170, 'metal3': 165}[plane]
        for xx,yy in ((-x,yw),(x,ye)):
            if plane != 'metal3':
                self.square('via2',xx,yy,140)
                self.square('metal2',xx,yy,230)
            if plane == 'metal1':
                self.square('via1',xx,yy,130)
                self.square('metal1',xx,yy,180)
        jog = BALANCED_ROUTE.get('jog', 0)
        center = (1 if net=='outn' else -1)*jog
        self.rect(plane,-x-half,yw-half,center+half,yw+half)
        self.rect(plane,center-half,min(yw,ye)-half,center+half,max(yw,ye)+half)
        self.rect(plane,center-half,ye-half,x+half,ye+half)

    def buses(self):
        if 'cross' not in BALANCED_ROUTE:
            return super().buses()
        outputs = {key: self.columns.pop(key) for key in ('outn','outp')}
        super().buses()
        self.columns.update(outputs)
        crossing = BALANCED_ROUTE.get('cross_span',800)
        at_west = 'outp' if BALANCED_ROUTE.get('drains_upper',False) else 'outn'
        for (net, columns), plane in zip(outputs.items(),BALANCED_ROUTE['cross'],strict=True):
            low, high = TRACKS['outn'], TRACKS['outp']
            yw,ye = (low,high) if net==at_west else (high,low)
            left,right = min(columns),max(columns)
            self.rect('metal3',left-430,yw-165,-crossing+165,yw+165)
            self.rect('metal3',crossing-165,ye-165,right+430,ye+165)
            self.bridge(net,plane,crossing,yw,ye)
            reference = (left-270,yw) if net=='outn' else (right+270,ye)
            self.labels[net] = reference


def build(active_reach: int, *, variant: str = "compact") -> Layout:
    profile = ROUTED_LAYOUTS.get(variant)
    pitch = profile.pitch_nm if profile else BASELINE_PITCH_NM
    devices = DEVICES
    if profile:
        devices = tuple(replace(device, x=device.x // BASELINE_PITCH_NM * pitch,
                                y=profile.row_nm.get(device.name, device.y), width=profile.width_nm[device.name],
                                length=profile.length_nm.get(device.name, device.length)) for device in devices)
    layout_class = BalancedLayout if variant in ("balanced", "refined") else Layout
    layout = layout_class(active_reach, devices, clock_on_metal4=profile is not None)
    well_edge = 5 * pitch + 2050
    layout.rect("nwell", -well_edge, 8000, well_edge, 14500)
    for device in devices:
        layout.transistor(device)
    for sign in (-1, 1):
        layout.tap("n", "vdd", sign * (5 * pitch + 1200), 13400)
        if profile:
            layout.tap("p", "vss", sign * 1250, -4150)
        else:
            layout.tap("p", "vss", sign * 1245, 4700)
        layout.tap("p", "vss", sign * (5 * pitch + 900), 3850)
    layout.buses()
    return layout


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "strongarm.mag")
    parser.add_argument("--preview", type=Path)
    parser.add_argument("--variant", choices=ACTIVE_REACH_NM, default="refined",
                        help="select the refined layout or a released historical variant")
    args = parser.parse_args()
    layout = build(ACTIVE_REACH_NM[args.variant], variant=args.variant)
    args.out.write_text(layout.magic(), encoding="ascii", newline="\n")
    if args.preview is not None:
        args.preview.write_text(layout.svg(), encoding="utf-8", newline="\n")
    print(f"Wrote {args.out}")


if __name__ == "__main__":
    main()
