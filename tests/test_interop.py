"""Stock Jazzy and ros2_plus talk to each other: topics, large messages, services, params, actions.

Each pair is (server side, client side). stock -> stock is the reference: when it fails too,
the failure is not caused by ros2_plus.
"""

import pytest

from conftest import require_layers

PAIRS = [
    ('stock', 'stock'),
    ('stock', 'plus'),
    ('plus', 'stock'),
    ('plus', 'plus'),
    ('stock', 'plus+core'),
    ('plus+core', 'stock'),
]
IDS = [f'{a}-to-{b}' for a, b in PAIRS]


@pytest.mark.parametrize('server,client', PAIRS, ids=IDS)
def test_topic_string(ros, server, client):
    require_layers(server, client)
    ros.start_node(server, 'demo_nodes_cpp', 'talker')
    rec = ros.probe(client, 'sub', '--count', '5', '--timeout', '20')
    assert rec['received'] >= 5, rec


@pytest.mark.parametrize('server,client', PAIRS, ids=IDS)
def test_topic_large_image(ros, server, client):
    require_layers(server, client)
    ros.start_probe(server, 'pub', '--type', 'image', '--topic', 'image', '--rate', '5',
                    '--duration', '40', '--node-name', 'image_pub')
    rec = ros.probe(client, 'sub', '--type', 'image', '--topic', 'image', '--count', '5',
                    '--timeout', '30')
    assert rec['received'] >= 5 and rec['bad'] == 0, rec


@pytest.mark.parametrize('server,client', PAIRS, ids=IDS)
def test_service(ros, server, client):
    require_layers(server, client)
    ros.start_node(server, 'demo_nodes_cpp', 'add_two_ints_server')
    rec = ros.probe(client, 'service', '--timeout', '20')
    assert rec['ok'], rec


@pytest.mark.parametrize('server,client', PAIRS, ids=IDS)
def test_parameters(ros, server, client):
    require_layers(server, client)
    ros.start_node(server, 'demo_nodes_cpp', 'parameter_blackboard')
    rec = ros.probe(client, 'param', '--target', '/parameter_blackboard', '--timeout', '20')
    assert rec['ok'], rec


@pytest.mark.parametrize('server,client', PAIRS, ids=IDS)
def test_action(ros, server, client):
    require_layers(server, client)
    ros.start_node(server, 'action_tutorials_cpp', 'fibonacci_action_server')
    rec = ros.probe(client, 'action', '--timeout', '30')
    assert rec['ok'], rec
