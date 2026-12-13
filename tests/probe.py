"""Small rclpy client used by the tests: one subcommand per check, one JSON line out."""

import argparse
import hashlib
import json
import sys
import time

import rclpy
from rclpy.action import ActionClient
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy


def emit(**fields):
    print(json.dumps(fields), flush=True)


def image_bytes(seq, size):
    # Deterministic payload, so the receiver can check every byte through the hash.
    block = hashlib.sha256(str(seq).encode()).digest()
    return (block * (size // len(block) + 1))[:size]


def cmd_pub(node, args):
    from sensor_msgs.msg import Image
    from std_msgs.msg import String
    qos = QoSProfile(depth=10, reliability=ReliabilityPolicy.RELIABLE)
    if args.type == 'image':
        pub = node.create_publisher(Image, args.topic, qos)
    else:
        pub = node.create_publisher(String, args.topic, qos)
    seq = 0
    deadline = time.monotonic() + args.duration
    while rclpy.ok() and time.monotonic() < deadline:
        if args.type == 'image':
            msg = Image(height=1080, width=1920, encoding='rgb8', step=1920 * 3)
            msg.header.frame_id = str(seq)
            msg.data = image_bytes(seq, 1920 * 1080 * 3)
        else:
            msg = String(data=f'probe {seq}')
        pub.publish(msg)
        seq += 1
        rclpy.spin_once(node, timeout_sec=1.0 / args.rate)
    emit(published=seq)


def cmd_sub(node, args):
    from sensor_msgs.msg import Image
    from std_msgs.msg import String
    state = {'count': 0, 'bad': 0}

    def on_string(msg):
        state['count'] += 1

    def on_image(msg):
        seq = int(msg.header.frame_id)
        if bytes(msg.data) != image_bytes(seq, msg.height * msg.step):
            state['bad'] += 1
        state['count'] += 1

    qos = QoSProfile(depth=10, reliability=ReliabilityPolicy.RELIABLE)
    if args.type == 'image':
        node.create_subscription(Image, args.topic, on_image, qos)
    else:
        node.create_subscription(String, args.topic, on_string, qos)
    deadline = time.monotonic() + args.timeout
    while rclpy.ok() and time.monotonic() < deadline and state['count'] < args.count:
        rclpy.spin_once(node, timeout_sec=0.1)
    emit(received=state['count'], bad=state['bad'])


def cmd_watch(node, args):
    """Report the receive count every 0.5 s until killed, for tests that restart the peer."""
    from std_msgs.msg import String
    state = {'count': 0}
    qos = QoSProfile(depth=10, reliability=ReliabilityPolicy.RELIABLE)
    node.create_subscription(String, args.topic, lambda _: state.__setitem__(
        'count', state['count'] + 1), qos)
    last = 0.0
    while rclpy.ok():
        rclpy.spin_once(node, timeout_sec=0.1)
        if time.monotonic() - last > 0.5:
            last = time.monotonic()
            emit(received=state['count'], nodes=sorted(node.get_node_names()))


def cmd_graph(node, args):
    """Wait until NAME is present (or absent) in the node graph; report how long it took."""
    start = time.monotonic()
    while rclpy.ok() and time.monotonic() - start < args.timeout:
        present = args.name in node.get_node_names()
        if present != args.absent:
            emit(ok=True, seconds=round(time.monotonic() - start, 2))
            return
        rclpy.spin_once(node, timeout_sec=0.1)
    emit(ok=False, seconds=args.timeout)


def wait_future(node, future, timeout):
    rclpy.spin_until_future_complete(node, future, timeout_sec=timeout)
    return future.result() if future.done() else None


def cmd_service(node, args):
    from example_interfaces.srv import AddTwoInts
    client = node.create_client(AddTwoInts, 'add_two_ints')
    if not client.wait_for_service(timeout_sec=args.timeout):
        emit(ok=False, error='service not available')
        return
    res = wait_future(node, client.call_async(AddTwoInts.Request(a=40, b=2)), args.timeout)
    emit(ok=res is not None and res.sum == 42, sum=None if res is None else res.sum)


def cmd_param(node, args):
    from rcl_interfaces.msg import Parameter, ParameterType, ParameterValue
    from rcl_interfaces.srv import GetParameters, SetParameters
    target = args.target
    set_client = node.create_client(SetParameters, f'{target}/set_parameters')
    get_client = node.create_client(GetParameters, f'{target}/get_parameters')
    if not (set_client.wait_for_service(timeout_sec=args.timeout) and
            get_client.wait_for_service(timeout_sec=args.timeout)):
        emit(ok=False, error='parameter services not available')
        return
    value = ParameterValue(type=ParameterType.PARAMETER_STRING, string_value='from probe')
    req = SetParameters.Request(parameters=[Parameter(name='probe_value', value=value)])
    set_res = wait_future(node, set_client.call_async(req), args.timeout)
    get_res = wait_future(
        node, get_client.call_async(GetParameters.Request(names=['probe_value'])), args.timeout)
    got = None if get_res is None else get_res.values[0].string_value
    emit(ok=bool(set_res and set_res.results[0].successful and got == 'from probe'), value=got)


def cmd_action(node, args):
    from action_tutorials_interfaces.action import Fibonacci
    client = ActionClient(node, Fibonacci, 'fibonacci')
    if not client.wait_for_server(timeout_sec=args.timeout):
        emit(ok=False, error='action server not available')
        return
    handle = wait_future(node, client.send_goal_async(Fibonacci.Goal(order=5)), args.timeout)
    if handle is None or not handle.accepted:
        emit(ok=False, error='goal rejected')
        return
    res = wait_future(node, handle.get_result_async(), args.timeout)
    seq = None if res is None else list(res.result.sequence)
    emit(ok=seq == [0, 1, 1, 2, 3, 5], sequence=seq)


def cmd_tf_pub(node, args):
    """Broadcast map -> odom moving along x at 1 m/s."""
    from geometry_msgs.msg import TransformStamped
    from tf2_ros import TransformBroadcaster
    broadcaster = TransformBroadcaster(node)
    start = node.get_clock().now()
    while rclpy.ok():
        now = node.get_clock().now()
        t = TransformStamped()
        t.header.stamp = now.to_msg()
        t.header.frame_id = 'map'
        t.child_frame_id = 'odom'
        t.transform.translation.x = (now - start).nanoseconds / 1e9
        t.transform.rotation.w = 1.0
        broadcaster.sendTransform(t)
        rclpy.spin_once(node, timeout_sec=0.02)


def cmd_tf_lookup(node, args):
    """Look up TARGET <- SOURCE until it works or times out; report the translation."""
    from rclpy.duration import Duration
    from rclpy.time import Time
    from tf2_ros import Buffer, TransformListener
    buffer = Buffer()
    TransformListener(buffer, node, spin_thread=False, static_qos=QoSProfile(
        depth=100, durability=DurabilityPolicy.TRANSIENT_LOCAL,
        reliability=ReliabilityPolicy.RELIABLE))
    deadline = time.monotonic() + args.timeout
    error = ''
    while rclpy.ok() and time.monotonic() < deadline:
        rclpy.spin_once(node, timeout_sec=0.05)
        try:
            tf = buffer.lookup_transform(args.target, args.source, Time(),
                                         timeout=Duration(seconds=0))
        except Exception as exc:  # noqa: B902 - any tf2 exception means not ready yet
            error = type(exc).__name__
            continue
        age = (node.get_clock().now() - Time.from_msg(tf.header.stamp)).nanoseconds / 1e9
        tr = tf.transform.translation
        emit(ok=True, x=tr.x, y=tr.y, z=tr.z, age=round(age, 3))
        return
    emit(ok=False, error=error)


COMMANDS = {
    'pub': cmd_pub, 'sub': cmd_sub, 'watch': cmd_watch, 'graph': cmd_graph,
    'service': cmd_service, 'param': cmd_param, 'action': cmd_action,
    'tf_pub': cmd_tf_pub, 'tf_lookup': cmd_tf_lookup,
}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('command', choices=sorted(COMMANDS))
    parser.add_argument('--topic', default='chatter')
    parser.add_argument('--type', choices=['string', 'image'], default='string')
    parser.add_argument('--rate', type=float, default=10.0)
    parser.add_argument('--duration', type=float, default=10.0)
    parser.add_argument('--count', type=int, default=5)
    parser.add_argument('--timeout', type=float, default=15.0)
    parser.add_argument('--name', default='')
    parser.add_argument('--absent', action='store_true')
    parser.add_argument('--target', default='')
    parser.add_argument('--source', default='')
    parser.add_argument('--node-name', default='probe')
    args = parser.parse_args()
    rclpy.init()
    node = Node(args.node_name)
    try:
        COMMANDS[args.command](node, args)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()
    return 0


if __name__ == '__main__':
    sys.exit(main())
