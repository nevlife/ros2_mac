"""Abnormal termination: SIGKILL a publisher, a subscriber or the zenoh router.

Checks that the killed node leaves the graph, that the peers keep working and that a
restarted node is received again. The time a killed node stays in the graph is printed.
"""

import signal
import time

import pytest

from conftest import require_layers

LAYERS = ['stock', 'plus', 'plus+core']


def _count(rec):
    return -1 if rec is None else rec.get('received', -1)


def _start_observer(ros, layer):
    """A node that is up before the kill, so it has seen the victim (a new node may not)."""
    observer = ros.start_probe(layer, 'watch', '--topic', 'unused', '--node-name', 'observer')
    observer.wait_for(lambda r: 'observer' in r['nodes'], 20)
    return observer


def _seconds_until_gone(observer, name, timeout=40):
    assert observer.wait_for(lambda r: name in r['nodes'], 20) is not None
    start = time.monotonic()
    rec = observer.wait_for(lambda r: name not in r['nodes'], timeout)
    gone = rec is not None and name not in rec['nodes']
    return gone, round(time.monotonic() - start, 1)


@pytest.mark.parametrize('layer', LAYERS)
def test_kill_publisher_then_restart(ros, layer):
    require_layers(layer)
    observer = _start_observer(ros, layer)
    watch = ros.start_probe(layer, 'watch', '--node-name', 'watcher')
    talker = ros.start_node(layer, 'demo_nodes_cpp', 'talker')
    assert _count(watch.wait_for(lambda r: r['received'] > 0, 20)) > 0, watch.output()
    assert observer.wait_for(lambda r: 'talker' in r['nodes'], 20) is not None

    talker.signal(signal.SIGKILL)
    gone, seconds = _seconds_until_gone(observer, 'talker')
    print(f'{ros.rmw} {layer}: killed talker left the graph after {seconds} s')
    assert gone, observer.output()

    before = _count(watch.last())
    ros.start_node(layer, 'demo_nodes_cpp', 'talker')
    after = watch.wait_for(lambda r: r['received'] > before + 3, 20)
    assert _count(after) > before + 3, watch.output()


@pytest.mark.parametrize('layer', LAYERS)
def test_kill_subscriber(ros, layer):
    require_layers(layer)
    observer = _start_observer(ros, layer)
    talker = ros.start_node(layer, 'demo_nodes_cpp', 'talker')
    watch = ros.start_probe(layer, 'watch', '--node-name', 'watcher')
    assert _count(watch.wait_for(lambda r: r['received'] > 0, 20)) > 0, watch.output()

    watch.signal(signal.SIGKILL)
    gone, seconds = _seconds_until_gone(observer, 'watcher')
    print(f'{ros.rmw} {layer}: killed subscriber left the graph after {seconds} s')
    assert gone, observer.output()

    rec = ros.probe(layer, 'sub', '--count', '5', '--timeout', '20')
    assert rec['received'] >= 5, rec
    assert talker.popen.poll() is None, 'talker exited after its subscriber was killed'


@pytest.mark.parametrize('layer', LAYERS)
def test_router_restart(ros, layer):
    require_layers(layer)
    if not ros.zenoh:
        pytest.skip('only zenoh has a router')
    ros.start_node(layer, 'demo_nodes_cpp', 'talker')
    watch = ros.start_probe(layer, 'watch', '--node-name', 'watcher')
    assert _count(watch.wait_for(lambda r: r['received'] > 0, 20)) > 0, watch.output()

    ros.router.signal(signal.SIGKILL)
    ros.router.popen.wait(5)
    time.sleep(2)
    before = _count(watch.last())
    ros.start_router()
    after = watch.wait_for(lambda r: r['received'] > before + 3, 40)
    assert _count(after) > before + 3, watch.output()
