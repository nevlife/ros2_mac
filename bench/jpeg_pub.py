"""Publish N CompressedImage JPEG topics (/camK/image_raw/compressed) at a fixed rate.

Frames come from a directory of images (re-encoded to the requested size and quality) or are
synthetic. They are encoded once at start, so publishing costs no encoding time.
"""

import argparse
import glob
import os
import sys

import cv2
import numpy as np
import rclpy
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy
from sensor_msgs.msg import CompressedImage


def synthetic_frames(n, width, height, seed=0):
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:height, 0:width].astype(np.float32)
    frames = []
    for k in range(n):
        img = np.stack([(x / width) * 200, (y / height) * 180,
                        ((x + y + 37 * k) % (width + height)) / (width + height) * 220], -1)
        for _ in range(60):
            c = tuple(int(v) for v in rng.integers(0, 255, 3))
            cv2.circle(img, (int(rng.integers(0, width)), int(rng.integers(0, height))),
                       int(rng.integers(20, 200)), c, -1)
        img = cv2.GaussianBlur(img, (0, 0), 3) + rng.normal(0, 6, img.shape)
        frames.append(np.clip(img, 0, 255).astype(np.uint8))
    return frames


def file_frames(directory, n, width, height):
    paths = sorted(glob.glob(os.path.join(directory, '*')))[:n]
    frames = [cv2.resize(cv2.imread(p, cv2.IMREAD_COLOR), (width, height),
                         interpolation=cv2.INTER_CUBIC) for p in paths]
    if not frames:
        sys.exit(f'no images in {directory}')
    return frames


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--cams', type=int, default=4)
    parser.add_argument('--rate', type=float, default=30.0)
    parser.add_argument('--width', type=int, default=1920)
    parser.add_argument('--height', type=int, default=1080)
    parser.add_argument('--quality', type=int, default=90)
    parser.add_argument('--frames', type=int, default=30)
    parser.add_argument('--frames-dir', default='')
    args = parser.parse_args()

    if args.frames_dir:
        images = file_frames(args.frames_dir, args.frames, args.width, args.height)
    else:
        images = synthetic_frames(args.frames, args.width, args.height)
    encoded = []
    for img in images:
        ok, buf = cv2.imencode('.jpg', img, [cv2.IMWRITE_JPEG_QUALITY, args.quality])
        assert ok
        encoded.append(buf.tobytes())
    sizes = [len(b) for b in encoded]
    print(f'{len(encoded)} frames, mean {sum(sizes) / len(sizes) / 1024:.0f} KiB', flush=True)

    rclpy.init()
    node = Node('jpeg_pub')
    qos = QoSProfile(depth=5, reliability=ReliabilityPolicy.RELIABLE)
    pubs = [node.create_publisher(CompressedImage, f'/cam{i}/image_raw/compressed', qos)
            for i in range(args.cams)]
    msgs = [[CompressedImage(format='rgb8; jpeg compressed bgr8', data=b) for b in encoded]
            for _ in pubs]
    for i, per_cam in enumerate(msgs):
        for m in per_cam:
            m.header.frame_id = f'cam{i}'
    state = {'seq': 0, 'published': 0}

    def tick():
        stamp = node.get_clock().now().to_msg()
        k = state['seq'] % len(encoded)
        for i, pub in enumerate(pubs):
            m = msgs[i][(k + 7 * i) % len(encoded)]
            m.header.stamp = stamp
            pub.publish(m)
        state['seq'] += 1
        state['published'] += len(pubs)

    node.create_timer(1.0 / args.rate, tick)
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    print(f'published {state["published"]}', flush=True)
    node.destroy_node()
    rclpy.try_shutdown()


if __name__ == '__main__':
    main()
