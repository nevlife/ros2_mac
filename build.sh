#!/usr/bin/env bash
# Build one layer: ./build.sh underlay|ws|mac [extra colcon build arguments]
# mac holds the macOS-only work (rviz macos branch in mac/src, pkgs/) on top of ws.
# BUILD_JOBS packages build at once, each with MAKE_JOBS compiler processes.
# The defaults use half of the cores.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
layer="${1:?usage: build.sh underlay|ws|mac [colcon args]}"
shift

cores="$(sysctl -n hw.ncpu)"
half=$(( cores / 2 > 0 ? cores / 2 : 1 ))
JOBS="${BUILD_JOBS:-2}"
MAKE_JOBS="${MAKE_JOBS:-$(( half / JOBS > 0 ? half / JOBS : 1 ))}"

case "$layer" in
  underlay)
    # shellcheck disable=SC1091
    set +u  # the colcon setup scripts read unset variables
    . "$ROOT/env.sh" base
    set -u
    rpath="$ROOT/underlay/install/lib"
    base_paths=("$ROOT/underlay/src")
    # Fast DDS, OpenCV, LTTng, realtime_support, Bullet or libtheora: not provided here.
    skip=(demo_nodes_cpp_native image_tools intra_process_demo lttngpy pendulum_control
      tracetools_trace tracetools_launch tracetools_test ros2trace test_ros2trace test_tracetools
      test_tracetools_launch tf2_bullet theora_image_transport image_transport_plugins)
    ;;
  ws)
    # shellcheck disable=SC1091
    set +u  # the colcon setup scripts read unset variables
    . "$ROOT/env.sh" stock
    set -u
    rpath="$ROOT/ws/install/lib;$ROOT/underlay/install/lib"
    base_paths=("$ROOT/ws/src")
    # sros2, Bullet and libtheora are not provided; image_transport_plugins only groups them.
    skip=(test_security tf2_bullet theora_image_transport image_transport_plugins)
    ;;
  mac)
    # shellcheck disable=SC1091
    set +u  # the colcon setup scripts read unset variables
    . "$ROOT/env.sh" plus
    set -u
    rpath="$ROOT/mac/install/lib;$ROOT/ws/install/lib;$ROOT/underlay/install/lib"
    base_paths=("$ROOT/mac/src" "$ROOT/pkgs")
    skip=()
    mkdir -p "$ROOT/mac"
    ;;
  *)
    echo "build.sh: unknown layer '$layer'" >&2
    exit 2
    ;;
esac

cd "$ROOT/$layer"
echo "build.sh: $layer, $JOBS packages at once, -j$MAKE_JOBS each, load: $(sysctl -n vm.loadavg)"

# SIP removes DYLD_LIBRARY_PATH when a protected binary (/bin/sh, /usr/bin/env) starts a
# process, so the libraries also carry their search path as rpath.
MAKEFLAGS="-j$MAKE_JOBS" colcon build --merge-install \
  --base-paths "${base_paths[@]}" \
  --parallel-workers "$JOBS" \
  ${skip[@]+--packages-skip "${skip[@]}"} \
  --event-handlers console_direct- console_cohesion- status- \
  --cmake-args \
    -DCMAKE_BUILD_TYPE=RelWithDebInfo \
    -DBUILD_TESTING=OFF \
    "-DPython3_EXECUTABLE=$ROOT/.venv/bin/python3" \
    "-DPYTHON_EXECUTABLE=$ROOT/.venv/bin/python3" \
    "-DCMAKE_INSTALL_RPATH=$rpath" \
    -DCMAKE_INSTALL_RPATH_USE_LINK_PATH=ON \
  "$@"
