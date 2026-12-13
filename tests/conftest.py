"""Fixtures that start ROS processes in the stock or the ros2_plus environment of this Mac.

A layer name is 'stock' (underlay only), 'plus' (underlay and ws) or 'plus+core'
(plus with ROS_EXECUTOR_CORE=1). Every test gets its own domain and, for zenoh, its own
router port. Processes run in their own process group and only those groups are signalled.
"""

import itertools
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import tempfile
import threading
import time

import pytest

ROOT = Path(__file__).resolve().parents[1]
PROBE = str(ROOT / 'tests' / 'probe.py')
PYTHON = str(ROOT / '.venv' / 'bin' / 'python3')
RMWS = ['rmw_zenoh_cpp', 'rmw_cyclonedds_cpp']
_domains = itertools.count(120)
_env_cache = {}


def ws_built():
    return (ROOT / 'ws' / 'install' / 'setup.bash').exists()


def _layer_env(layer):
    base = layer.split('+')[0]
    if base not in _env_cache:
        script = (f'. "{ROOT}/env.sh" {base} >/dev/null 2>&1; '
                  f'exec "{PYTHON}" -c "import json, os; print(json.dumps(dict(os.environ)))"')
        # A clean start, so a workspace sourced in the calling shell does not leak into a layer.
        clean = {k: os.environ[k] for k in ('HOME', 'USER', 'LOGNAME', 'TMPDIR', 'LANG')
                 if k in os.environ}
        brew_bin = os.path.dirname(shutil.which('brew') or '/opt/homebrew/bin/brew')
        clean['PATH'] = f'{brew_bin}:/usr/bin:/bin:/usr/sbin:/sbin'
        out = subprocess.run(['/bin/bash', '-c', script], capture_output=True, text=True,
                             check=True, env=clean)
        _env_cache[base] = json.loads(out.stdout)
    env = dict(_env_cache[base])
    env['ROS_EXECUTOR_CORE'] = '1' if layer.endswith('+core') else '0'
    return env


def _install_dirs(layer):
    dirs = [ROOT / 'underlay' / 'install']
    if layer.startswith('plus'):
        dirs.insert(0, ROOT / 'ws' / 'install')
    return dirs


def executable(layer, package, name):
    for prefix in _install_dirs(layer):
        path = prefix / 'lib' / package / name
        if path.exists():
            return str(path)
    raise FileNotFoundError(f'{package}/{name} not found for layer {layer}')


class Proc:
    """A started process; its stdout JSON lines are collected in the background."""

    def __init__(self, argv, env):
        self.argv = argv
        self.lines = []
        self.popen = subprocess.Popen(argv, env=env, stdout=subprocess.PIPE,
                                      stderr=subprocess.STDOUT, text=True,
                                      start_new_session=True)
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._reader.start()

    def _read(self):
        for line in self.popen.stdout:
            self.lines.append(line.rstrip('\n'))

    def records(self):
        out = []
        for line in list(self.lines):
            if line.startswith('{'):
                try:
                    out.append(json.loads(line))
                except ValueError:
                    pass
        return out

    def last(self):
        recs = self.records()
        return recs[-1] if recs else None

    def wait_for(self, predicate, timeout):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            rec = self.last()
            if rec is not None and predicate(rec):
                return rec
            time.sleep(0.1)
        return self.last()

    def signal(self, sig):
        if self.popen.poll() is None:
            try:
                os.killpg(self.popen.pid, sig)
            except ProcessLookupError:
                pass

    def stop(self, grace=3.0):
        self.signal(signal.SIGINT)
        try:
            self.popen.wait(grace)
        except subprocess.TimeoutExpired:
            self.signal(signal.SIGKILL)
            self.popen.wait(5)
        self._reader.join(2)

    def output(self):
        return '\n'.join(self.lines[-40:])


def _free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


class RosSession:
    """One isolated ROS graph: a domain id, a RMW and, for zenoh, a router port."""

    def __init__(self, rmw):
        self.rmw = rmw
        self.domain = next(_domains)
        self.port = _free_port()
        self.log_dir = tempfile.mkdtemp(prefix='ros2_mac_test_')
        self.procs = []
        self.router = None

    @property
    def zenoh(self):
        return self.rmw == 'rmw_zenoh_cpp'

    def env(self, layer, **extra):
        env = _layer_env(layer)
        env.update(RMW_IMPLEMENTATION=self.rmw, ROS_DOMAIN_ID=str(self.domain),
                   ROS_AUTOMATIC_DISCOVERY_RANGE='LOCALHOST', ROS_LOG_DIR=self.log_dir,
                   PYTHONUNBUFFERED='1', RCUTILS_COLORIZED_OUTPUT='0')
        if self.zenoh:
            env['ZENOH_CONFIG_OVERRIDE'] = (
                f'connect/endpoints=["tcp/127.0.0.1:{self.port}"];'
                'scouting/multicast/enabled=false')
        env.update({k: str(v) for k, v in extra.items()})
        return env

    def start_router(self, layer='stock'):
        if not self.zenoh:
            return None
        env = self.env(layer)
        env['ZENOH_CONFIG_OVERRIDE'] = (
            f'listen/endpoints=["tcp/127.0.0.1:{self.port}"];'
            'scouting/multicast/enabled=false')
        self.router = Proc([executable(layer, 'rmw_zenoh_cpp', 'rmw_zenohd')], env)
        self.procs.append(self.router)
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            with socket.socket() as s:
                if s.connect_ex(('127.0.0.1', self.port)) == 0:
                    return self.router
            time.sleep(0.1)
        raise RuntimeError('zenoh router did not start:\n' + self.router.output())

    def start(self, layer, argv, **extra):
        proc = Proc(argv, self.env(layer, **extra))
        self.procs.append(proc)
        return proc

    def start_node(self, layer, package, name, *args, **extra):
        return self.start(layer, [executable(layer, package, name), *args], **extra)

    def start_probe(self, layer, *args, **extra):
        return self.start(layer, [PYTHON, PROBE, *args], **extra)

    def probe(self, layer, *args, timeout=60, **extra):
        """Run probe.py to completion and return its last JSON record."""
        proc = self.start_probe(layer, *args, **extra)
        try:
            proc.popen.wait(timeout)
        except subprocess.TimeoutExpired:
            proc.stop()
        proc._reader.join(2)
        rec = proc.last()
        assert rec is not None, 'probe printed no result:\n' + proc.output()
        return rec

    def close(self):
        for proc in reversed(self.procs):
            proc.stop()


@pytest.fixture(params=RMWS)
def ros(request):
    session = RosSession(request.param)
    session.start_router()
    yield session
    session.close()


def require_layers(*layers):
    if any(layer.startswith('plus') for layer in layers) and not ws_built():
        pytest.skip('ws (ros2_plus) is not built')
