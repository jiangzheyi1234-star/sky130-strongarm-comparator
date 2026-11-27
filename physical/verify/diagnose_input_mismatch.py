#!/usr/bin/env python3
"""Trace three archived StrongARM failures to selected device mismatch parameters."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
import json
from pathlib import Path
import re
import shutil
import subprocess

from mismatch_campaign import (PROBE_PARAMETERS, align_extracted, find_ngspice, probe_model_parameters,
                               tag_measurement, verify_archived_inputs)
from run_physical import (BAD_LOG, DESIGNS, Case, deck, file_digest, measure, read_external_trace,
                          run_command, simulate_pex, write_json)


SEEDS = (3421, 3423, 3430)
ROLE_PAIRS = {'input_pair': ('xinp', 'xinn'), 'nmos_regeneration': ('xnl', 'xnr'),
              'internal_precharge': ('xrip', 'xrin')}
PARAMETER_ROW = re.compile(r'^\s*(vth0|toxe|voff|u0)\s+([+\-\d.eE]+)\s*$', flags=re.M)


def equalize(output, executable, model, circuit, design, seed, group_name, groups, sampled, models_by_role):
    case = Case(f'diagnose-{seed}-{group_name}', corner='tt_mm', dvin_mv=-10, mismatch_seed=seed,
                win_um=design.win_um, wtail_um=design.wtail_um)
    place = output / 'runs' / case.run_id
    place.mkdir(parents=True)
    text = deck(case, model, circuit, place).split('.control')[0]
    text, count = re.subn(r'(Xcmp inp inn clk outp outn vdd 0 strongarm) win=[^\n]+', r'\1', text)
    if count != 1:
        raise ValueError('could not attach the extracted comparator to the bench')
    commands = ['.control', 'set wr_singlescale', 'set wr_vecnames', 'set numdgt=15', 'op']
    for a, b in groups:
        average = {key: (sampled[a][key] + sampled[b][key]) / 2 for key in PROBE_PARAMETERS}
        for role in (a, b):
            instance = f'm.xcmp.{role}.m{models_by_role[role]}'
            commands.extend(f'altermod {instance} {key} = {value:.15g}' for key, value in average.items())
    for role, model_name in models_by_role.items():
        instance = f'm.xcmp.{role}.m{model_name}'
        commands.extend((f'echo READBACK_{role}', f'showmod {instance} : {" ".join(PROBE_PARAMETERS)}'))
    commands.extend(('run', 'wrdata trace.dat v(clk) v(outp) v(outn) i(vsup)', 'quit', '.endc', '.end', ''))
    bench = place / 'bench.sp'
    bench.write_text(text + '\n'.join(commands), encoding='ascii', newline='\n')
    run_command([str(executable), '-b', '-o', 'simulation.log', bench.name], place, 'launcher.log', timeout=300)
    log = place / 'simulation.log'
    transcript = log.read_text(encoding='utf-8', errors='replace')
    if any(pattern in transcript.lower() for pattern in BAD_LOG):
        raise ValueError(f'ngspice could not complete {case.run_id}')
    records = re.split(r'^READBACK_(\w+)\s*$', transcript, flags=re.M)
    observed = {role: {key: float(value) for key, value in PARAMETER_ROW.findall(section)}
                for role, section in zip(records[1::2], records[2::2])}
    changed_roles = {role for pair in groups for role in pair}
    if set(observed) != set(sampled) or any(observed[role] != sampled[role] for role in sampled.keys() - changed_roles):
        raise ValueError(f'untouched model parameters changed for {case.run_id}')
    for a, b in groups:
        if set(observed.get(a, ())) != set(PROBE_PARAMETERS) or observed.get(a) != observed.get(b):
            raise ValueError(f'equalization read-back disagrees for {case.run_id}: {a}, {b}')
    trace = place / 'trace.dat'
    result = tag_measurement({**asdict(case), **measure(case, read_external_trace(trace)),
                              'trace_url': trace.relative_to(output).as_posix(),
                              'deck_url': bench.relative_to(output).as_posix(),
                              'log_url': log.relative_to(output).as_posix()})
    return {'equalized_roles': [list(pair) for pair in groups], 'parameter_readback': observed, 'result': result}


def diagnose(source: Path, output: Path, executable: Path, model: Path, jobs: int) -> dict:
    verify_archived_inputs(source)
    physical = json.loads((source / 'physical.json').read_bytes())
    if physical['layout'].get('design') != 'robust':
        raise ValueError('pass the archived robust design in which all three seed failures were observed')
    version = subprocess.run([str(executable), '--version'], capture_output=True, text=True, check=True).stdout
    if not re.search(r'\bngspice-47\b', version):
        raise ValueError('the archived seeds require the original ngspice 47 engine')
    design = DESIGNS['robust']
    output.mkdir(parents=True)
    netlists = output / 'netlist'
    netlists.mkdir()
    for name in ('schematic.lvs.spice', 'strongarm.pex.spice'):
        shutil.copyfile(source / name, netlists / name)
    circuit = netlists / 'strongarm.aligned.pex.spice'
    devices = align_extracted(netlists / 'schematic.lvs.spice', netlists / 'strongarm.pex.spice', circuit)
    models_by_role = {row['schematic_instance'].lower(): row['model'] for row in devices}

    def test(seed):
        baseline = Case(f'diagnose-{seed}-unchanged', corner='tt_mm', dvin_mv=-10, mismatch_seed=seed,
                        win_um=design.win_um, wtail_um=design.wtail_um)
        row = tag_measurement(simulate_pex(baseline, executable, model, output, circuit, internal=False)[0])
        if row['outcome'] != 'WRONG_DECISION':
            raise ValueError(f'expected archived mismatch misdecision for unmodified seed {seed}')
        probe = probe_model_parameters(output, executable, model, design, devices, 'post', seed, -10)
        experiments = {name: equalize(output, executable, model, circuit, design, seed, name, [pair],
                                      probe['parameters'], models_by_role) for name, pair in ROLE_PAIRS.items()}
        return {'seed': seed, 'unchanged': row, 'model_probe': probe, 'experiments': experiments}

    with ThreadPoolExecutor(max_workers=jobs) as pool:
        observations = list(pool.map(test, SEEDS))
    report = {'evidence_kind': 'counterfactual_device_pair_parameter_equalization',
              'source': {'physical_sha256': file_digest(source / 'physical.json'),
                         'original_pex_sha256': file_digest(source / 'strongarm.pex.spice'),
                         'aligned_pex_sha256': file_digest(circuit), 'model_selector_sha256': file_digest(model),
                         'ngspice_sha256': file_digest(executable)},
              'seeds': list(SEEDS), 'corner': 'tt_mm', 'dvin_mv': -10, 'equalized_parameters': list(PROBE_PARAMETERS),
              'observations': observations}
    write_json(output / 'diagnosis.json', report)
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--physical', type=Path, required=True, help='sealed physical archive of the robust design')
    parser.add_argument('--models', type=Path, required=True)
    parser.add_argument('--ngspice', required=True)
    parser.add_argument('--out', type=Path, required=True, help='new directory for diagnostic outputs')
    parser.add_argument('--jobs', type=int, default=3)
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error('--jobs must be positive')
    result = diagnose(args.physical.resolve(), args.out.resolve(), find_ngspice(args.ngspice), args.models.resolve(), args.jobs)
    for trial in result['observations']:
        print(trial['seed'], trial['unchanged']['outcome'],
              {name: case['result']['outcome'] for name, case in trial['experiments'].items()})
