"""Publish the load that exercises the fork's rviz GPU paths.

/cloud: PointCloud2, x y z intensity float32, --points points at --cloud-rate.
/mono16, /bayer, /rgb: FHD Image (mono16, bayer_rggb8, rgb8) at --rate.
Messages are built once; only the stamp changes.
"""

import argparse

import numpy as np
import rclpy
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy
from sensor_msgs.msg import Image, PointCloud2, PointField


def make_cloud(n):
    rng = np.random.default_rng(1)
    pts = np.empty((n, 4), np.float32)
    ang = rng.uniform(0, 2 * np.pi, n)
    rad = rng.uniform(1, 20, n)
    pts[:, 0] = rad * np.cos(ang)
    pts[:, 1] = rad * np.sin(ang)
    pts[:, 2] = rng.uniform(-1, 3, n)
    pts[:, 3] = rng.uniform(0, 255, n)
    msg = PointCloud2()
    msg.header.frame_id = 'map'
    msg.height, msg.width = 1, n
    msg.fields = [PointField(name=c, offset=4 * i, datatype=PointField.FLOAT32, count=1)
                  for i, c in enumerate(('x', 'y', 'z', 'intensity'))]
    msg.point_step, msg.row_step = 16, 16 * n
    msg.is_dense = True
    msg.data = pts.tobytes()
    return msg


def make_image(encoding, width, height):
    y, x = np.mgrid[0:height, 0:width]
    msg = Image()
    msg.header.frame_id = 'map'
    msg.width, msg.height, msg.encoding = width, height, encoding
    if encoding == 'mono16':
        data = ((x * 40 + y * 20) % 65536).astype('<u2')
        msg.step = width * 2
    elif encoding == 'rgb8':
        data = np.stack([x % 256, y % 256, (x + y) % 256], -1).astype(np.uint8)
        msg.step = width * 3
    else:
        data = ((x * 3 + y * 5) % 256).astype(np.uint8)
        msg.step = width
    msg.data = data.tobytes()
    return msg


class Pub(Node):

    def __init__(self, args):
        super().__init__('opt_pub')
        qos = QoSProfile(depth=5, reliability=ReliabilityPolicy.BEST_EFFORT)
        self.cloud = make_cloud(args.points)
        self.cloud_pub = self.create_publisher(PointCloud2, '/cloud', qos)
        self.images = []
        for topic, enc in (('/mono16', 'mono16'), ('/bayer', 'bayer_rggb8'), ('/rgb', 'rgb8')):
            self.images.append((self.create_publisher(Image, topic, qos),
                                make_image(enc, args.width, args.height)))
        self.create_timer(1.0 / args.cloud_rate, self.on_cloud)
        self.create_timer(1.0 / args.rate, self.on_images)

    def on_cloud(self):
        self.cloud.header.stamp = self.get_clock().now().to_msg()
        self.cloud_pub.publish(self.cloud)

    def on_images(self):
        stamp = self.get_clock().now().to_msg()
        for pub, msg in self.images:
            msg.header.stamp = stamp
            pub.publish(msg)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--points', type=int, default=262144)
    ap.add_argument('--cloud-rate', type=float, default=10.0)
    ap.add_argument('--rate', type=float, default=30.0)
    ap.add_argument('--width', type=int, default=1920)
    ap.add_argument('--height', type=int, default=1080)
    args = ap.parse_args()
    rclpy.init()
    rclpy.spin(Pub(args))


if __name__ == '__main__':
    main()
