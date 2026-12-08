"""Generate repeatable emergency incidents, using only Python's standard library.

Single day: python incident_generator.py --seed 42 --output Scenarios/Scenario1
Many days:  python incident_generator.py --seed 42 --training 96 --validation 24
Online:     IncidentGenerator(seed=42).release_until(simulation_time)
"""
import argparse
import csv
import hashlib
import io
import json
import math
from pathlib import Path
import random
import shutil

from demand_process import HORIZON, make_incidents

HERE = Path(__file__).resolve().parent
CITY = HERE / 'city'
VERSION = 'daily_storm_footprints_v1'
HEADER = ('incident_id', 'location', 'priority', 'deadline',
          'required_capability', 'timestamp', 'time_required')
FIXED_FILES = ('city_graph.json', 'responders.csv', 'shifts.csv',
               'road_reports.csv', 'observed_traffic.csv',
               'road_probabilities.json', 'traffic_probabilities.json')
SPLITS = ('training', 'validation', 'evaluation')


def read_csv(path):
    with Path(path).open(newline='', encoding='utf-8') as stream:
        return list(csv.DictReader(stream))


def episode_seed(seed, day=0, split='training'):
    """Independent streams for each split/day; increasing counts preserves earlier days."""
    if not isinstance(seed, int) or isinstance(seed, bool):
        raise ValueError('seed must be an integer')
    if not isinstance(day, int) or isinstance(day, bool) or day < 0:
        raise ValueError('day must be a nonnegative integer')
    if split not in SPLITS:
        raise ValueError('split must be training, validation or evaluation')
    key = f'{seed}:{VERSION}:{split}:{day}'.encode()
    return int.from_bytes(hashlib.sha256(key).digest()[:8], 'big')


def load_city(directory=CITY):
    directory = Path(directory)
    graph = json.loads((directory/'city_graph.json').read_text(encoding='utf-8'))
    districts = {zone: [] for zone in range(6)}
    for node in graph['nodes']:
        zone = int(node['x']//5000 + 3*(node['y']//5000))
        if zone not in districts:
            raise ValueError('This generator expects the supplied six-district city')
        districts[zone].append(node['id'])
    if not all(districts.values()):
        raise ValueError('Every district needs at least one node')
    responders = [(r['responder_id'], r['type'], r['start_location'], r['capabilities'],
                   r['availability'], float(r['time_until_available']))
                  for r in read_csv(directory/'responders.csv')]
    shifts = [(s['responder_id'], float(s['shift_start']), float(s['shift_end']))
              for s in read_csv(directory/'shifts.csv')]
    return districts, responders, shifts


def generate_incidents(seed=42, day=0, split='training', demand_scale=1.0, city=CITY):
    """Offline training data: return one complete day in the original CSV schema.

    All semicolon-separated required skills must be present on scene
    for the incident to be resolved. Times are seconds and deadline is latest arrival.
    This function may see future rows because it creates a historical dataset;
    a running planner must receive released incidents only.
    """
    if not math.isfinite(demand_scale) or demand_scale <= 0:
        raise ValueError('demand_scale must be finite and positive')
    derived = episode_seed(seed, day, split)
    districts, responders, shifts = load_city(city)
    incidents, _ = make_incidents(random.Random(derived), districts, responders, shifts, demand_scale)
    # A varying daily storm footprint retains the benchmark demand distribution.
    rng = random.Random(derived+2)
    offset = rng.randrange(6)
    by_node = {node: zone for zone, nodes in districts.items() for node in nodes}
    result = []
    for incident in incidents:
        incident = list(incident)
        zone = (by_node[incident[1]]+offset) % 6
        incident[1] = rng.choice(districts[zone])
        result.append(dict(zip(HEADER, incident)))
    return result


def incidents_csv(incidents):
    stream = io.StringIO(newline='')
    writer = csv.DictWriter(stream, fieldnames=HEADER, lineterminator='\n')
    writer.writeheader()
    writer.writerows(incidents)
    return stream.getvalue()


class IncidentGenerator:
    """Release newly occurring incidents to an existing simulation.

    Only returned incident dictionaries are planner inputs. Generator seeds,
    internal state, private attributes and future CSV rows are not model inputs.
    Each new simulation starts with a fresh generator instance.
    """
    def __init__(self, seed=42, day=0, split='training', demand_scale=1.0, city=CITY):
        self._incidents = generate_incidents(seed, day, split, demand_scale, city)
        self._index = 0
        self._time = 0.0

    def release_until(self, simulation_time):
        """Return new incidents with timestamp <= time; repeated calls do not repeat rows."""
        if not math.isfinite(simulation_time) or simulation_time < self._time:
            raise ValueError('simulation time must be finite, nonnegative and nondecreasing')
        released = []
        while self._index < len(self._incidents):
            row = self._incidents[self._index]
            if row['timestamp'] > simulation_time:
                break
            released.append(row.copy())
            self._index += 1
        self._time = float(simulation_time)
        return released


def check_output(directory, overwrite):
    directory = Path(directory)
    if directory.exists() and not directory.is_dir():
        raise ValueError(f'Output is not a directory: {directory}')
    if not overwrite:
        existing = [name for name in (*FIXED_FILES, 'incidents.csv') if (directory/name).exists()]
        if existing:
            raise ValueError(f'{directory} already contains scenario files. Choose another output or --overwrite.')


def write_scenario(directory, seed=42, day=0, split='training', demand_scale=1.0,
                   city=CITY, overwrite=False):
    directory = Path(directory)
    check_output(directory, overwrite)
    for name in FIXED_FILES:
        if not (Path(city)/name).is_file():
            raise ValueError(f'Missing fixed city file: {name}')
    if directory.resolve() == Path(city).resolve():
        raise ValueError('Choose an output directory separate from the supplied city')
    incidents = generate_incidents(seed, day, split, demand_scale, city)
    directory.mkdir(parents=True, exist_ok=True)
    for name in FIXED_FILES:
        shutil.copyfile(Path(city)/name, directory/name)
    (directory/'incidents.csv').write_text(incidents_csv(incidents), encoding='utf-8', newline='')
    return len(incidents)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--seed', type=int, default=42, help='Master seed for repeatable generation')
    parser.add_argument('--output', type=Path, help='One scenario directory, or batch root when counts are given')
    parser.add_argument('--day', type=int, default=0, help='Zero-based day index for a single scenario')
    parser.add_argument('--split', choices=SPLITS, default='training', help='Single-scenario random stream')
    parser.add_argument('--training', type=int, help='Generate this many training days in batch mode')
    parser.add_argument('--validation', type=int, help='Generate this many validation days in batch mode')
    parser.add_argument('--evaluation', type=int, help='Generate this many held-out evaluation days')
    parser.add_argument('--demand-scale', type=float, default=1.0, help='Scale background demand; 1.0 is the tested workload')
    parser.add_argument('--overwrite', action='store_true', help='Replace generated files in an existing output')
    args = parser.parse_args()
    counts = {split: getattr(args, split) for split in SPLITS}
    batch = any(count is not None for count in counts.values())
    try:
        if not math.isfinite(args.demand_scale) or args.demand_scale <= 0:
            raise ValueError('--demand-scale must be finite and positive')
        if args.day < 0:
            raise ValueError('--day must be nonnegative')
        if not batch:
            output = args.output or Path('Scenarios/Scenario1')
            count = write_scenario(output, args.seed, args.day, args.split, args.demand_scale,
                                   overwrite=args.overwrite)
            print(f'Generated {count} incidents over 12 hours in {output}')
            print(f'Seed {args.seed}, {args.split} day {args.day}; all original scenario columns retained.')
            return
        if args.day != 0 or args.split != 'training':
            raise ValueError('--day and --split are for single scenarios; batch counts define their own streams')
        counts = {split: count or 0 for split, count in counts.items()}
        if min(counts.values()) < 0 or not sum(counts.values()):
            raise ValueError('Batch counts must be nonnegative and total at least one day')
        output = args.output or Path('Scenarios')
        if (output/'splits.csv').exists() and not args.overwrite:
            raise ValueError(f'{output}/splits.csv exists; choose another output or --overwrite')
        planned = [(split, day) for split, count in counts.items() for day in range(count)]
        for index in range(len(planned)):
            check_output(output/f'Scenario{index+1}', args.overwrite)
        splits = []
        for index, (split, day) in enumerate(planned):
            scenario = f'Scenario{index+1}'
            count = write_scenario(output/scenario, args.seed, day, split, args.demand_scale,
                                   overwrite=args.overwrite)
            splits.append((scenario, split))
            print(f'{scenario}: {split}, {count} incidents')
        with (output/'splits.csv').open('w', newline='', encoding='utf-8') as stream:
            writer = csv.writer(stream, lineterminator='\n')
            writer.writerow(('scenario', 'split'));writer.writerows(splits)
        print(f'Generated {len(splits)} days in {output}; seed {args.seed}.')
    except (ValueError, FileNotFoundError) as error:
        parser.error(str(error))


if __name__ == '__main__':
    main()
