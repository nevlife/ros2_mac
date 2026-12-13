"""Run every rviz variant under the JPEG load in rounds and print a median table.

  batch_jpeg.py --rounds 3 --window 20 --out bench/results/jpeg4_YYYY-MM-DD

Each round runs all variants once, in a rotated order, so slow drifts of the background load
spread over all variants. Results of each run stay in <out>/<variant>_r<k>/result.json.
"""

import argparse
import json
from pathlib import Path
import statistics
import subprocess
import sys
import time

import psutil

ROOT = Path(__file__).resolve().parents[1]
PYTHON = str(ROOT / '.venv' / 'bin' / 'python3')

VARIANTS = [
    ('stock', 'gl', 'compressed'),
    ('plus', 'gl', 'compressed'),
] + [('mac', render, transport)
     for render in ('gl', 'gl3plus', 'metal')
     for transport in ('compressed', 'vtcompressed', 'vtdirect')]

FIELDS = ['rviz_cpu_s', 'gui_thread_cpu_s', 'textures_per_s', 'fps', 'interval_p99_ms',
          'missed', 'update_p50_ms', 'render_p50_ms', 'age_p50_ms', 'age_p99_ms',
          'gpu_util_mean', 'other_cpu_s']


def name(variant):
    return '_'.join(variant)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--rounds', type=int, default=3)
    ap.add_argument('--window', type=float, default=20.0)
    ap.add_argument('--out', required=True)
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    env_info = {'cpu': psutil.cpu_count(), 'start': time.strftime('%Y-%m-%d %H:%M:%S'),
                'variants': [name(v) for v in VARIANTS], 'window_s': args.window}
    (out / 'batch.json').write_text(json.dumps(env_info, indent=1))

    for k in range(args.rounds):
        order = VARIANTS[k % len(VARIANTS):] + VARIANTS[:k % len(VARIANTS)]
        for layer, render, transport in order:
            run_dir = out / f'{name((layer, render, transport))}_r{k}'
            if (run_dir / 'result.json').exists():
                continue
            cmd = [PYTHON, str(ROOT / 'bench' / 'run_rviz_jpeg.py'), '--layer', layer,
                   '--render', render, '--transport', transport, '--window', str(args.window),
                   '--out', str(run_dir)]
            proc = subprocess.run(cmd, capture_output=True, text=True)
            status = 'ok' if proc.returncode == 0 else f'failed ({proc.returncode})'
            print(f'round {k} {name((layer, render, transport))}: {status}', flush=True)
            if proc.returncode != 0:
                (run_dir / 'error.txt').parent.mkdir(parents=True, exist_ok=True)
                (run_dir / 'error.txt').write_text(proc.stdout + proc.stderr)

    rows = []
    for variant in VARIANTS:
        results = []
        for run in sorted(out.glob(f'{name(variant)}_r*/result.json')):
            results.append(json.loads(run.read_text()))
        row = {'variant': name(variant), 'runs': len(results)}
        for field in FIELDS:
            values = [r[field] for r in results if r.get(field) is not None]
            row[field] = round(statistics.median(values), 2) if values else None
        rows.append(row)
    (out / 'summary.json').write_text(json.dumps(rows, indent=1))
    header = ['variant', 'runs'] + FIELDS
    print('| ' + ' | '.join(header) + ' |')
    print('|' + ' --- |' * len(header))
    for row in rows:
        print('| ' + ' | '.join('-' if row[h] is None else str(row[h]) for h in header) + ' |')
    return 0


if __name__ == '__main__':
    sys.exit(main())
