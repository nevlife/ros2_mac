"""One rviz run under the JPEG camera load; prints one JSON line of results.

  run_rviz_jpeg.py --layer plus --render gl --transport compressed --out runs/x

The publisher runs here (--publisher local) or elsewhere (--publisher none --router
tcp/HOST:PORT, with its zenoh router at that endpoint). rviz runs for --warmup + --window
seconds; only the window is reported.
"""

import argparse
import json
import os
from pathlib import Path
import re
import signal
import socket
import statistics
import subprocess
import sys
import threading
import time

import psutil

ROOT = Path(__file__).resolve().parents[1]
PYTHON = str(ROOT / '.venv' / 'bin' / 'python3')


def layer_env(layer):
    script = (f'. "{ROOT}/env.sh" {layer} >/dev/null 2>&1; '
              f'exec "{PYTHON}" -c "import json, os; print(json.dumps(dict(os.environ)))"')
    out = subprocess.run(['/bin/bash', '-c', script], capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def install_prefix(layer, package):
    prefixes = [ROOT / 'underlay' / 'install']
    if layer in ('plus', 'mac'):
        prefixes.insert(0, ROOT / 'ws' / 'install')
    if layer == 'mac':
        prefixes.insert(0, ROOT / 'mac' / 'install')
    for p in prefixes:
        if (p / 'share' / package).exists():
            return p
    raise FileNotFoundError(package)


def steady_ns():
    """The clock of std::chrono::steady_clock on macOS, which the rviz logs use."""
    return time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def start(argv, env, log):
    return subprocess.Popen(argv, env=env, stdout=open(log, 'w'), stderr=subprocess.STDOUT,
                            start_new_session=True)


def stop(proc, grace=5.0, kill_first=False):
    if proc is None or proc.poll() is not None:
        return
    steps = [(signal.SIGKILL, 5)] if kill_first else [(signal.SIGINT, grace), (signal.SIGKILL, 5)]
    for sig, wait in steps:
        try:
            os.killpg(proc.pid, sig)
            proc.wait(wait)
            return
        except ProcessLookupError:
            return
        except subprocess.TimeoutExpired:
            continue


def gpu_sampler(samples, stop_event):
    pattern = re.compile(r'"Device Utilization %"=(\d+)')
    while not stop_event.is_set():
        out = subprocess.run(['ioreg', '-r', '-d', '1', '-w', '0', '-c', 'IOAccelerator'],
                             capture_output=True, text=True).stdout
        m = pattern.search(out)
        if m:
            samples.append((time.monotonic(), int(m.group(1))))
        stop_event.wait(0.5)


def proc_tree_cpu(proc):
    try:
        procs = [psutil.Process(proc.pid)] + psutil.Process(proc.pid).children(recursive=True)
    except psutil.NoSuchProcess:
        return 0.0
    total = 0.0
    for p in procs:
        try:
            t = p.cpu_times()
            total += t.user + t.system
        except psutil.NoSuchProcess:
            pass
    return total


def pct(values, q):
    if not values:
        return None
    values = sorted(values)
    return values[min(len(values) - 1, int(round(q / 100 * (len(values) - 1))))]


def summarize_frames(path, t0_ns, t1_ns, period_ms):
    frames = []
    if path.exists():
        for line in path.read_text().splitlines():
            parts = line.split()
            if len(parts) == 5 and parts[0] == 'frame':
                ts = int(parts[1])
                if t0_ns <= ts <= t1_ns:
                    frames.append((ts, int(parts[2]), int(parts[3]), int(parts[4])))
    if len(frames) < 2:
        return {'frames': len(frames)}
    intervals = [(b[0] - a[0]) / 1e6 for a, b in zip(frames, frames[1:])]
    window_s = (t1_ns - t0_ns) / 1e9
    return {
        'frames': len(frames),
        'fps': round(len(frames) / window_s, 1),
        'interval_p50_ms': round(pct(intervals, 50), 1),
        'interval_p99_ms': round(pct(intervals, 99), 1),
        'interval_max_ms': round(max(intervals), 1),
        'missed': sum(max(0, round(i / period_ms) - 1) for i in intervals),
        'update_p50_ms': round(statistics.median(f[1] for f in frames) / 1e3, 2),
        'render_p50_ms': round(statistics.median(f[2] for f in frames) / 1e3, 2),
        'render_p99_ms': round(pct([f[2] for f in frames], 99) / 1e3, 2),
        'gui_thread_cpu_s': round(sum(f[3] for f in frames) / 1e6, 2),
    }


def summarize_latency(path, t0_ns, t1_ns):
    ages, kinds = [], {}
    if path.exists():
        for line in path.read_text().splitlines():
            parts = line.split()
            if len(parts) == 3 and t0_ns <= int(parts[1]) <= t1_ns:
                kinds[parts[0]] = kinds.get(parts[0], 0) + 1
                if parts[0] == 'image':
                    ages.append(float(parts[2]) / 1e3)
    window_s = (t1_ns - t0_ns) / 1e9
    result = {f'{k}_per_s': round(v / window_s, 1) for k, v in sorted(kinds.items())}
    if ages:
        result.update(textures_per_s=round(len(ages) / window_s, 1),
                      age_p50_ms=round(pct(ages, 50), 1), age_p99_ms=round(pct(ages, 99), 1))
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--layer', choices=['stock', 'plus', 'mac'], default='mac')
    ap.add_argument('--render', default='gl', help='gl, gl3plus or metal (RVIZ_RENDER_SYSTEM)')
    ap.add_argument('--transport', default='compressed', help='compressed or vtcompressed')
    ap.add_argument('--publisher', choices=['local', 'none'], default='local')
    ap.add_argument('--router', default='', help='zenoh endpoint of an existing router')
    ap.add_argument('--frames-dir', default='')
    ap.add_argument('--domain', type=int, default=160)
    ap.add_argument('--warmup', type=float, default=5.0)
    ap.add_argument('--window', type=float, default=20.0)
    ap.add_argument('--view', default=str(ROOT / 'bench' / 'view_jpeg4.rviz'))
    ap.add_argument('--pub', default=str(ROOT / 'bench' / 'jpeg_pub.py'))
    ap.add_argument('--pub-args', default='', help='extra publisher arguments, space separated')
    ap.add_argument('--rviz-args', default='', help='extra rviz2 arguments, space separated')
    ap.add_argument('--out', required=True)
    args = ap.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    env = layer_env(args.layer)
    env.update(RMW_IMPLEMENTATION='rmw_zenoh_cpp', ROS_DOMAIN_ID=str(args.domain),
               ROS_LOG_DIR=str(out / 'roslog'), PYTHONUNBUFFERED='1')
    procs = {}
    try:
        if args.router:
            endpoint = args.router
        else:
            port = free_port()
            endpoint = f'tcp/127.0.0.1:{port}'
            renv = dict(env, ZENOH_CONFIG_OVERRIDE=f'listen/endpoints=["{endpoint}"];'
                        'scouting/multicast/enabled=false')
            zenohd = install_prefix(args.layer, 'rmw_zenoh_cpp') / 'lib/rmw_zenoh_cpp/rmw_zenohd'
            procs['router'] = start([str(zenohd)], renv, out / 'router.log')
            time.sleep(1.0)
        env['ZENOH_CONFIG_OVERRIDE'] = (f'connect/endpoints=["{endpoint}"];'
                                        'scouting/multicast/enabled=false')
        if args.publisher == 'local':
            pub_args = [PYTHON, args.pub] + args.pub_args.split()
            if args.frames_dir:
                pub_args += ['--frames-dir', args.frames_dir]
            procs['pub'] = start(pub_args, env, out / 'pub.log')
        renv = dict(env, RVIZ_FRAME_LOG=str(out / 'frames.log'),
                    RVIZ_LATENCY_LOG=str(out / 'latency.log'))
        if args.render != 'gl':
            renv['RVIZ_RENDER_SYSTEM'] = args.render
        if args.transport != 'compressed':
            renv['RVIZ_COMPRESSED_TRANSPORT'] = args.transport
        rviz = install_prefix(args.layer, 'rviz2') / 'lib/rviz2/rviz2'
        procs['rviz'] = start([str(rviz), '-d', args.view] + args.rviz_args.split(),
                              renv, out / 'rviz.log')

        # rviz takes a while to start on macOS; the window opens after its first frame plus
        # --warmup seconds.
        # Only the mac layer's rviz writes the frame log; the others get a fixed start time.
        deadline = time.monotonic() + (60 if args.layer == 'mac' else 15)
        while args.layer == 'mac' and (
                not (out / 'frames.log').exists() or (out / 'frames.log').stat().st_size == 0):
            if procs['rviz'].poll() is not None or time.monotonic() > deadline:
                raise RuntimeError('rviz drew no frame, see ' + str(out / 'rviz.log'))
            time.sleep(0.2)
        while args.layer != 'mac' and time.monotonic() < deadline:
            time.sleep(0.2)
        time.sleep(args.warmup)
        if procs['rviz'].poll() is not None:
            raise RuntimeError('rviz exited during warmup, see ' + str(out / 'rviz.log'))
        gpu, gpu_stop = [], threading.Event()
        sampler = threading.Thread(target=gpu_sampler, args=(gpu, gpu_stop), daemon=True)
        sampler.start()
        own = {name: proc_tree_cpu(p) for name, p in procs.items()}
        sys0 = psutil.cpu_times()
        t0 = steady_ns()
        time.sleep(args.window)
        t1 = steady_ns()
        sys1 = psutil.cpu_times()
        own_end = {name: proc_tree_cpu(p) for name, p in procs.items()}
        gpu_stop.set()
        sampler.join(2)
        alive = procs['rviz'].poll() is None
    finally:
        # rviz crashes on its SIGINT shutdown path (also stock rviz), and macOS shows a dialog
        # for every crash. The measurement is done, so it is killed instead.
        stop(procs.get('rviz'), kill_first=True)
        for name in ('pub', 'router'):
            stop(procs.get(name))

    used = {name: round(own_end[name] - own[name], 2) for name in procs}
    busy = ((sys1.user + sys1.system) - (sys0.user + sys0.system))
    result = {
        'view': Path(args.view).stem, 'layer': args.layer, 'render': args.render, 'transport': args.transport,
        'publisher': args.publisher, 'window_s': args.window, 'rviz_alive': alive,
        'rviz_cpu_s': used['rviz'],
        'publisher_cpu_s': used.get('pub'),
        'other_cpu_s': round(busy - sum(used.values()), 2),
        'gpu_util_mean': round(statistics.mean(v for _, v in gpu), 1) if gpu else None,
    }
    result.update(summarize_frames(out / 'frames.log', t0, t1, 1000.0 / 30))
    result.update(summarize_latency(out / 'latency.log', t0, t1))
    (out / 'result.json').write_text(json.dumps(result, indent=1))
    print(json.dumps(result))
    return 0


if __name__ == '__main__':
    sys.exit(main())
