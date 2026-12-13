"""tf2 across processes: late-joining static transforms, a moving chain, and a killed broadcaster."""

import signal

import pytest

from conftest import require_layers

PAIRS = [('stock', 'stock'), ('stock', 'plus'), ('plus', 'stock'), ('plus', 'plus')]
IDS = [f'{a}-to-{b}' for a, b in PAIRS]
STATIC = ('--x', '1', '--y', '2', '--z', '3', '--frame-id', 'odom', '--child-frame-id',
          'base_link')


@pytest.mark.parametrize('server,client', PAIRS, ids=IDS)
def test_static_late_joiner(ros, server, client):
    require_layers(server, client)
    ros.start_node(server, 'tf2_ros', 'static_transform_publisher', *STATIC)
    rec = ros.probe(client, 'tf_lookup', '--target', 'odom', '--source', 'base_link',
                    '--timeout', '20')
    assert rec['ok'], rec
    assert (rec['x'], rec['y'], rec['z']) == (1.0, 2.0, 3.0), rec


@pytest.mark.parametrize('server,client', PAIRS, ids=IDS)
def test_dynamic_chain(ros, server, client):
    require_layers(server, client)
    ros.start_node(server, 'tf2_ros', 'static_transform_publisher', *STATIC)
    ros.start_probe(server, 'tf_pub', '--node-name', 'tf_pub')
    rec = ros.probe(client, 'tf_lookup', '--target', 'map', '--source', 'base_link',
                    '--timeout', '20')
    assert rec['ok'], rec
    assert rec['z'] == 3.0 and rec['x'] > 1.0, rec
    assert rec['age'] < 1.0, rec


@pytest.mark.parametrize('server,client', PAIRS, ids=IDS)
def test_broadcaster_killed_and_restarted(ros, server, client):
    require_layers(server, client)
    pub = ros.start_probe(server, 'tf_pub', '--node-name', 'tf_pub')
    assert ros.probe(client, 'tf_lookup', '--target', 'map', '--source', 'odom',
                     '--timeout', '20')['ok']

    pub.signal(signal.SIGKILL)
    pub.popen.wait(5)
    rec = ros.probe(client, 'tf_lookup', '--target', 'map', '--source', 'odom',
                    '--timeout', '3')
    assert not rec['ok'], f'transform still available after the broadcaster died: {rec}'

    ros.start_probe(server, 'tf_pub', '--node-name', 'tf_pub2')
    rec = ros.probe(client, 'tf_lookup', '--target', 'map', '--source', 'odom',
                    '--timeout', '20')
    assert rec['ok'], rec
