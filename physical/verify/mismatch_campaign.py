#!/usr/bin/env python3
"""Replay paired schematic and extracted SKY130 local mismatch simulations."""

from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import hashlib
from itertools import groupby, product
import json
from pathlib import Path
import re
import shutil
from statistics import mean, stdev
import subprocess

from run_physical import (Case, DESIGNS, deck, file_digest, ngspice_size, run_command,
                          simulate, simulate_pex, spice_statements, write_json)
from characterize import MAX_DELAY_PS, MAX_ENERGY_FJ, write_csv


SEEDS = tuple(range(3401, 3433))
TOLERANCE_MV = 0.02
NOMINAL_TOLERANCE_MV = 0.005
PROBE_PARAMETERS = ('vth0', 'toxe', 'voff', 'u0')


def instance_key(tokens: list[str]) -> tuple:
    drain, gate, source, body = (token.lower().split('.', 1)[0] for token in tokens[1:5])
    params = dict(entry.lower().split('=', 1) for entry in tokens[6:])
    return (tokens[5].lower(), gate, tuple(sorted((drain, source))), body,
            ngspice_size(params['w']), ngspice_size(params['l']))


def align_extracted(schematic: Path, extracted: Path, destination: Path) -> list[dict]:
    """Give the extracted MOS entries the same names and order as the LVS reference."""
    def transistor_rows(path):
        return [line.split() for line in spice_statements(path.read_text(encoding='ascii'))
                if line.lower().startswith('x')]

    reference = transistor_rows(schematic)
    source_rows = transistor_rows(extracted)
    mapping = {instance_key(tokens): tokens for tokens in source_rows}
    reference_keys = [instance_key(tokens) for tokens in reference]
    if len(reference_keys) != 11 or len(set(reference_keys)) != 11 or len(source_rows) != 11 or mapping.keys() != set(reference_keys):
        raise ValueError('cannot map exactly eleven extracted MOS instances to unique LVS roles')

    names, aligned = [], []
    for tokens, key in zip(reference, reference_keys):
        model, gate, diffusion, body, width, length = key
        original = mapping[key]
        names.append({'schematic_instance': tokens[0], 'extracted_instance': original[0], 'gate': gate,
                      'diffusion_nets': list(diffusion), 'bulk': body, 'model': model, 'w_um': width, 'l_um': length})
        aligned.append(' '.join([tokens[0], *original[1:]]))

    source = extracted.read_text(encoding='ascii').splitlines()
    start = next(index for index, line in enumerate(source) if line.lower().startswith('x'))
    stop = start + len(aligned)
    if not all(line.lower().startswith('x') for line in source[start:stop]):
        raise ValueError('expected contiguous single-line Magic extracted MOS entries')
    destination.write_text('\n'.join([*source[:start], *aligned, *source[stop:]]) + '\n', encoding='ascii')
    return names


def check_schematic_order(source: Path, mapping: list[dict]) -> None:
    actual = [row.split()[0].lower() for row in spice_statements(source.read_text(encoding='ascii'))
              if row.lower().startswith('x')]
    expected = [device['schematic_instance'].lower() for device in mapping]
    if actual != expected:
        raise ValueError('schematic MOS order disagrees with its archived LVS reference')


def probe_model_parameters(out: Path, executable: Path, models: Path, design, devices: list[dict],
                           stage: str, seed: int, voltage: int) -> dict:
    run_id = f'binding-{seed}-{stage}-{voltage:+d}'
    place = out / 'binding' / run_id
    place.mkdir(parents=True)
    case = Case(run_id, corner='tt_mm', mismatch_seed=seed, dvin_mv=voltage,
                win_um=design.win_um, wtail_um=design.wtail_um)
    schematic = stage == 'pre'
    circuit = out / 'netlist' / ('strongarm.sp' if schematic else 'strongarm.aligned.pex.spice')
    text = deck(case, models, circuit, place)
    if not schematic:
        text, count = re.subn(r'(Xcmp inp inn clk outp outn vdd 0 strongarm) win=[^\n]+', r'\1', text)
        if count != 1:
            raise ValueError('failed to connect extracted circuit for the model-parameter probe')
    probe_cmds = ['.control', 'op']
    for device in devices:
        role = device['schematic_instance'].lower()
        model = device['model']
        probe_cmds.extend([f'echo PROBE_{role}',
                           f'showmod m.xcmp.{role}.m{model} : {" ".join(PROBE_PARAMETERS)}'])
    probe_cmds.extend(['quit', '.endc', '.end', ''])
    bench = place / 'bench.sp'
    bench.write_text(text.split('.control')[0] + '\n'.join(probe_cmds), encoding='ascii')
    run_command([str(executable), '-b', '-o', 'simulation.log', 'bench.sp'], place, 'launcher.log', timeout=90)
    log = place / 'simulation.log'
    output = log.read_text(encoding='utf-8')
    matches = re.split(r'^PROBE_(\w+)\s*$', output, flags=re.M)
    parameters = {}
    for role, lines in zip(matches[1::2], matches[2::2]):
        parameters[role] = {key: float(value) for key, value in re.findall(
            r'^\s*(vth0|toxe|voff|u0)\s+([+\-\d.eE]+)\s*$', lines, flags=re.M)}
    roles = {device['schematic_instance'].lower() for device in devices}
    if set(parameters) != roles or any(set(values) != set(PROBE_PARAMETERS) for values in parameters.values()):
        raise ValueError(f'incomplete sampled BSIM model parameter output for {run_id}')
    fingerprint = hashlib.sha256(json.dumps(parameters, sort_keys=True, separators=(',', ':')).encode('ascii')).hexdigest()
    return {'stage': stage, 'seed': seed, 'dvin_mv': voltage, 'parameters': parameters, 'sha256': fingerprint,
            'deck_url': bench.relative_to(out).as_posix(), 'log_url': log.relative_to(out).as_posix()}


def verify_binding(out: Path, executable: Path, models: Path, design, devices: list[dict], seeds, jobs: int) -> dict:
    checks = sorted({seeds[0], seeds[-1]})
    cases = list(product(('pre', 'post'), checks, (-10, 10)))
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        results = list(pool.map(lambda item: probe_model_parameters(out, executable, models, design, devices, *item), cases))
    fingerprints = {seed: {row['sha256'] for row in results if row['seed'] == seed} for seed in checks}
    if any(len(values) != 1 for values in fingerprints.values()) or len({next(iter(values)) for values in fingerprints.values()}) != len(checks):
        raise ValueError('per-instance BSIM mismatch fingerprints are not paired or do not vary between seeds')
    report = {'match': True, 'seeds': checks, 'parameters': list(PROBE_PARAMETERS), 'cases': results}
    write_json(out / 'mismatch-binding.json', report)
    return report


def tag_measurement(row: dict) -> dict:
    rails = sorted((row['outp_v'], row['outn_v']))
    vdd = row['vdd_v']
    full_swing = rails[0] <= 0.1 * vdd and rails[1] >= 0.9 * vdd
    signed = row['signed_output_v']
    return {**row, 'decision': 'positive' if signed > 0 else 'negative' if signed < 0 else 'tie',
            'full_swing': full_swing, 'decision_correct': row['rails_ok'],
            'delay_ok': row['delay_ps'] <= MAX_DELAY_PS if row['delay_ps'] is not None else None,
            'energy_ok': 0 < row['energy_fj'] <= MAX_ENERGY_FJ}


def threshold(run, check_fixed: bool, tolerance_mv: float) -> dict:
    trials = []

    def trial(voltage):
        result = run(f'threshold-{len(trials):02d}', voltage)
        trials.append(result)
        return result

    direct = {'negative': run('negative', -10), 'positive': run('positive', 10)} if check_fixed else {}
    lower, upper = trial(-40), trial(40)
    if not lower['signed_output_v'] < 0 < upper['signed_output_v']:
        lower, upper = trial(-120), trial(120)
    bracketed = lower['signed_output_v'] < 0 < upper['signed_output_v']
    if bracketed:
        while upper['dvin_mv'] - lower['dvin_mv'] > tolerance_mv:
            midpoint = trial((lower['dvin_mv'] + upper['dvin_mv']) / 2)
            if midpoint['signed_output_v'] < 0:
                lower = midpoint
            elif midpoint['signed_output_v'] > 0:
                upper = midpoint
            else:
                delta = min(0.002, (upper['dvin_mv'] - lower['dvin_mv']) / 4)
                before, after = trial(midpoint['dvin_mv'] - delta), trial(midpoint['dvin_mv'] + delta)
                if not before['signed_output_v'] < 0 < after['signed_output_v']:
                    break
                lower, upper = before, after
    low, high = lower['dvin_mv'], upper['dvin_mv']
    observations = sorted([*trials, *direct.values()], key=lambda row: row['dvin_mv'])
    signs = [(row['signed_output_v'] > 0) - (row['signed_output_v'] < 0) for row in observations]
    repeats_consistent = all(len({(row['signed_output_v'] > 0) - (row['signed_output_v'] < 0) for row in group}) == 1
                             for _, group in groupby(observations, key=lambda row: row['dvin_mv']))
    monotonic = repeats_consistent and signs == sorted(signs)
    valid = bracketed and monotonic and 0 < high - low <= tolerance_mv
    return {**direct, 'offset_mv': (low + high) / 2 if valid else None, 'lower_mv': low, 'upper_mv': high,
            'bracket_uv': (high - low) * 1000, 'lower_decision_v': lower['signed_output_v'],
            'upper_decision_v': upper['signed_output_v'], 'threshold_bracketed': bracketed,
            'threshold_valid': valid, 'monotonic': monotonic, 'lower_witness': lower, 'upper_witness': upper,
            'trials': trials}


def collect_summary(samples: list[dict], stage: str) -> dict:
    stage_rows = [row[stage] for row in samples]
    offsets = [row['offset_mv'] for row in stage_rows if row['threshold_valid']]
    direct = [run for row in stage_rows for run in (row['negative'], row['positive'])]
    delays = [run['delay_ps'] for run in direct if run['delay_ps'] is not None]
    energies = [run['energy_fj'] for run in direct]
    return {'count': len(stage_rows), 'valid_thresholds': len(offsets), 'direct_total': len(direct),
            'direct_outcomes': dict(sorted(Counter(run['outcome'] for run in direct).items())),
            'direct_both_pass': sum(row['negative']['outcome'] == row['positive']['outcome'] == 'PASS'
                                    for row in stage_rows),
            'decision_correct': sum(run['decision_correct'] for run in direct),
            'full_swing': sum(run['full_swing'] for run in direct),
            'reset_ok': sum(run['reset_ok'] for run in direct),
            'delay_ok': sum(run['delay_ok'] is True for run in direct),
            'delay_over_limit': sum(run['delay_ok'] is False for run in direct),
            'delay_unavailable': sum(run['delay_ok'] is None for run in direct),
            'energy_ok': sum(run['energy_ok'] for run in direct),
            'max_delay_ps': max(delays, default=None), 'max_energy_fj': max(energies, default=None),
            'mean_mv': mean(offsets) if offsets else None, 'stdev_mv': stdev(offsets) if len(offsets) >= 2 else None,
            'min_mv': min(offsets, default=None), 'max_mv': max(offsets, default=None)}


def verify_checksums(directory: Path, names) -> None:
    manifest = dict(line.split('  ', 1)[::-1] for line in (directory / 'SHA256SUMS').read_text().splitlines())
    for name in names:
        if manifest.get(name) != file_digest(directory / name):
            raise ValueError(f'archive checksum mismatch in {directory.name}: {name}')


def verify_archived_inputs(physical: Path) -> None:
    verify_checksums(physical, ('physical.json', 'strongarm.pex.spice', 'netlist/strongarm.sp', 'schematic.lvs.spice'))


def find_ngspice(command: str) -> Path:
    path = shutil.which(command)
    if not path:
        raise ValueError(f'ngspice executable not found: {command}')
    return Path(path).resolve()


def archived_design(path: Path):
    return json.loads((path / 'physical.json').read_text(encoding='utf-8'))['layout']['design']


def run_campaign(args) -> dict:
    source = args.physical.resolve()
    model = args.models.resolve()
    out = args.out.resolve()
    executable = find_ngspice(args.ngspice)
    verify_archived_inputs(source)
    design_name = archived_design(source)
    design = DESIGNS[design_name]
    archive = args.historical.resolve() if args.historical else None
    historical = None
    reference = None
    if archive:
        report_path = archive / 'results.json'
        verify_checksums(archive, ('results.json', 'netlist/strongarm.sp'))
        report = json.loads(report_path.read_text(encoding='utf-8'))
        if report['project']['model_sha256'] != file_digest(model):
            raise ValueError('model selector differs from the archived schematic campaign')
        old = report['monte_carlo']
        reference = old['samples'][0]['runs'][0]
        verify_checksums(archive, (reference['trace_url'],))
        historical = {key: old[key] for key in ('count', 'mean_mv', 'stdev_mv', 'min_mv', 'max_mv', 'replay_matches')}
        historical['results_sha256'] = file_digest(report_path)
        historical['ngspice_version'] = report['project']['simulator']

    out.mkdir(parents=True)
    netlist_path = out / 'netlist'
    netlist_path.mkdir()
    for name in ('netlist/strongarm.sp', 'schematic.lvs.spice', 'strongarm.pex.spice'):
        shutil.copyfile(source / name, netlist_path / Path(name).name)
    aligned = netlist_path / 'strongarm.aligned.pex.spice'
    devices = align_extracted(netlist_path / 'schematic.lvs.spice', netlist_path / 'strongarm.pex.spice', aligned)
    check_schematic_order(netlist_path / 'strongarm.sp', devices)
    executable_version = subprocess.run([str(executable), '--version'], check=True, capture_output=True, text=True).stdout
    version_line = next((line.strip(' *') for line in executable_version.splitlines() if 'ngspice-' in line), executable_version.strip())
    metadata = {'physical_manifest_sha256': file_digest(source / 'SHA256SUMS'),
                'physical_json_sha256': file_digest(source / 'physical.json'), 'physical_design': design_name,
                'model_selector_sha256': file_digest(model), 'ngspice_version': version_line,
                'ngspice_sha256': file_digest(executable),
                'seed_scope': 'Fixed ngspice random seed and identical model, instance order and topology within each effect sweep.',
                'instance_alignment': 'Reorder and rename the 11 extracted MOS entries using unique LVS roles; original terminal order, geometry and all RC entries retained.',
                'netlists': {key: {'url': path.relative_to(out).as_posix(), 'sha256': file_digest(path)}
                             for key, path in [('pre', netlist_path / 'strongarm.sp'),
                                               ('post_original', netlist_path / 'strongarm.pex.spice'),
                                               ('post_aligned', aligned), ('lvs', netlist_path / 'schematic.lvs.spice')]}}
    verify_binding(out, executable, model, design, devices, args.seeds, args.jobs)
    metadata['binding_url'] = 'mismatch-binding.json'

    def run(stage, tag, seed, dvin, *, circuit=aligned):
        corner = 'tt_mm' if seed is not None else 'tt'
        case = Case(f'{tag}-{stage}', corner=corner, dvin_mv=dvin, mismatch_seed=seed,
                    win_um=design.win_um, wtail_um=design.wtail_um)
        result = (simulate(case, executable, model, out) if stage == 'pre' else
                  simulate_pex(case, executable, model, out, circuit, internal=False)[0])
        return tag_measurement(result)

    def sweep(stage, tag, seed, tolerance):
        return threshold(lambda label, value: run(stage, f'{tag}-{label}', seed, value), True, tolerance)

    nominal = {stage: sweep(stage, 'nominal', None, NOMINAL_TOLERANCE_MV) for stage in ('pre', 'post')}
    deterministic = {}
    for polarity, value in [('negative', -10), ('positive', 10)]:
        original = run('post', f'align-control-{polarity}', None, value, circuit=netlist_path / 'strongarm.pex.spice')
        normalized = nominal['post'][polarity]
        delay_delta = normalized['delay_ps'] - original['delay_ps']
        energy_delta = normalized['energy_fj'] - original['energy_fj']
        if abs(delay_delta) > 0.1 or abs(energy_delta) > 0.02 or normalized['outcome'] != original['outcome']:
            raise ValueError('ordering/parsing changed the nominal PEX reference')
        deterministic[polarity] = {'original': original, 'delay_delta_ps': delay_delta, 'energy_delta_fj': energy_delta}
    metadata['normalization_controls'] = deterministic

    def sample(seed):
        outcome = {'seed': seed}
        for stage in ('pre', 'post'):
            outcome[stage] = sweep(stage, f'mc-{seed}', seed, TOLERANCE_MV)
        pre, post = (outcome[stage]['offset_mv'] for stage in ('pre', 'post'))
        outcome['post_minus_pre_mv'] = post - pre if pre is not None and post is not None else None
        print(f'{seed}: schematic {pre}, extracted {post}', flush=True)
        return outcome

    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        samples = list(pool.map(sample, args.seeds))

    replay_seed = args.seeds[0]
    replay = {}
    for stage in ('pre', 'post'):
        original = samples[0][stage]['trials'][0]
        repeated = run(stage, f'mc-{replay_seed}-replay', replay_seed, original['dvin_mv'])
        matches = file_digest(out / original['trace_url']) == file_digest(out / repeated['trace_url'])
        if not matches:
            raise ValueError(f'mismatch seed {replay_seed} failed byte-for-byte waveform replay for {stage}')
        replay[stage] = {'matches': matches, 'original': original, 'replay': repeated}

    if reference:
        historic_case = Case('historical-mc-3401-replay', corner='tt_mm', dvin_mv=reference['dvin_mv'],
                             mismatch_seed=reference['mismatch_seed'], win_um=reference['win_um'],
                             wtail_um=reference['wtail_um'])
        historic_out = out / 'historical-replay'
        (historic_out / 'netlist').mkdir(parents=True)
        shutil.copyfile(archive / 'netlist/strongarm.sp', historic_out / 'netlist/strongarm.sp')
        historic_replay = simulate(historic_case, executable, model, historic_out)
        historic_hash = file_digest(archive / reference['trace_url'])
        historical['verification'] = {'matches': historic_hash == file_digest(historic_out / historic_replay['trace_url']),
                                      'seed': reference['mismatch_seed'], 'reference_trace_sha256': historic_hash,
                                      'replay_ngspice_version': version_line,
                                      **{key: 'historical-replay/' + historic_replay[key]
                                         for key in ('trace_url', 'log_url', 'deck_url')}}

    summary = {stage: collect_summary(samples, stage) for stage in ('pre', 'post')}
    report = {'schema_version': 1, 'config': {'corner': 'tt_mm', 'vdd_v': 1.8, 'temp_c': 27, 'vcm_v': 0.95,
               'load_ff': 20, 'step_ps': 20, 'diff_mv': 10, 'clock_mhz': 50, 'seeds': list(args.seeds),
               'max_delay_ps': MAX_DELAY_PS, 'max_energy_fj': MAX_ENERGY_FJ, 'threshold_tolerance_mv': TOLERANCE_MV},
              'provenance': metadata, 'device_map': devices, 'nominal': nominal, 'samples': samples,
              'summary': summary, 'replay': replay, 'historical': historical}
    write_json(out / 'mismatch.json', report)
    write_csv(out / 'mismatch.csv', [{'seed': row['seed'], 'stage': stage, 'offset_mv': row[stage]['offset_mv'],
              **{f'{sign}_{key}': row[stage][sign][key] for sign in ('negative', 'positive') for key in
                 ('outcome', 'delay_ps', 'energy_fj', 'reset_ok', 'full_swing', 'decision_correct', 'delay_ok', 'energy_ok')}}
              for row in samples for stage in ('pre', 'post')])
    files = sorted(path for path in out.rglob('*') if path.is_file())
    (out / 'SHA256SUMS').write_text(''.join(f'{file_digest(path)}  {path.relative_to(out).as_posix()}\n' for path in files),
                                    encoding='ascii', newline='\n')
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--physical', type=Path, required=True, help='Hash-verified physical verification output')
    parser.add_argument('--models', type=Path, required=True, help='Repository SKY130 corner selector')
    parser.add_argument('--historical', type=Path, help='Optional archived schematic characterization output')
    parser.add_argument('--ngspice', default='ngspice')
    parser.add_argument('--out', type=Path, required=True, help='New campaign output directory')
    parser.add_argument('--jobs', type=int, default=4)
    parser.add_argument('--seeds', type=int, nargs='+', default=SEEDS)
    options = parser.parse_args()
    if options.jobs < 1 or len(set(options.seeds)) != len(options.seeds) or any(seed < 1 for seed in options.seeds):
        parser.error('jobs and unique seeds must be positive')
    report = run_campaign(options)
    print(json.dumps(report['summary'], indent=2))
