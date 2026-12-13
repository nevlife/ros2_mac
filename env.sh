# Environment for the macOS Jazzy workspaces. Source it from zsh or bash.
#   source env.sh         stock Jazzy (underlay) plus the ros2_plus overlay (ws), when built
#   source env.sh stock   stock Jazzy only
#   source env.sh mac     plus the macOS layer (mac): rviz macos branch, vt_image_transport
#   source env.sh base    build tools only (venv, Homebrew prefixes, cargo), no workspace

if [ -n "${ZSH_VERSION:-}" ]; then
  _ros2_mac_src="${(%):-%x}"
else
  _ros2_mac_src="${BASH_SOURCE[0]}"
fi
ROS2_MAC_ROOT="$(cd "$(dirname "$_ros2_mac_src")" && pwd)"
export ROS2_MAC_ROOT
unset _ros2_mac_src

_ros2_mac_layer="${1:-plus}"

# shellcheck disable=SC1091
. "$ROS2_MAC_ROOT/.venv/bin/activate"

_ros2_mac_brew="$(brew --prefix)"
# Jazzy expects Qt 5 and Eigen 3. Both are keg-only in Homebrew (the default eigen is 5.x),
# so CMake finds them only through this. OpenCV 4 is built into ext/ (ext.sh).
export CMAKE_PREFIX_PATH="$ROS2_MAC_ROOT/ext/install:$_ros2_mac_brew/opt/qt@5:$_ros2_mac_brew/opt/eigen@3${CMAKE_PREFIX_PATH:+:$CMAKE_PREFIX_PATH}"
export PKG_CONFIG_PATH="$_ros2_mac_brew/opt/eigen@3/share/pkgconfig${PKG_CONFIG_PATH:+:$PKG_CONFIG_PATH}"
export OPENSSL_ROOT_DIR="$_ros2_mac_brew/opt/openssl@3"
export PATH="$HOME/.cargo/bin:$_ros2_mac_brew/opt/rustup/bin:$_ros2_mac_brew/opt/qt@5/bin:$PATH"
unset _ros2_mac_brew

_ros2_mac_shell=bash
[ -n "${ZSH_VERSION:-}" ] && _ros2_mac_shell=zsh

case "$_ros2_mac_layer" in
  base) ;;
  stock)
    . "$ROS2_MAC_ROOT/underlay/install/setup.$_ros2_mac_shell"
    ;;
  plus)
    . "$ROS2_MAC_ROOT/underlay/install/setup.$_ros2_mac_shell"
    if [ -f "$ROS2_MAC_ROOT/ws/install/setup.$_ros2_mac_shell" ]; then
      . "$ROS2_MAC_ROOT/ws/install/setup.$_ros2_mac_shell"
    else
      echo "env.sh: ws is not built yet, using stock Jazzy only" >&2
    fi
    ;;
  mac)
    . "$ROS2_MAC_ROOT/underlay/install/setup.$_ros2_mac_shell"
    . "$ROS2_MAC_ROOT/ws/install/setup.$_ros2_mac_shell"
    . "$ROS2_MAC_ROOT/mac/install/setup.$_ros2_mac_shell"
    ;;
  *)
    echo "env.sh: unknown layer '$_ros2_mac_layer' (use plus, mac, stock or base)" >&2
    ;;
esac
unset _ros2_mac_layer _ros2_mac_shell

export RMW_IMPLEMENTATION="${RMW_IMPLEMENTATION:-rmw_zenoh_cpp}"
