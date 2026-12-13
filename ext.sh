#!/usr/bin/env bash
# Build the libraries that Homebrew cannot provide for this setup into ext/install:
#   ./ext.sh opencv         OpenCV 4 (C++ and the cv2 module for the venv), no Qt, no video codecs
#   ./ext.sh boost_python   Boost.Python for the venv Python, same Boost version as Homebrew
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
EXT="$ROOT/ext"
PREFIX="$EXT/install"
cores="$(sysctl -n hw.ncpu)"
JOBS="${MAKE_JOBS:-$(( cores / 2 > 0 ? cores / 2 : 1 ))}"
OPENCV_VERSION=4.12.0
# Must match the Homebrew boost headers that other packages see.
BOOST_VERSION="$(brew list --versions boost | awk '{print $2}' | sed 's/_.*//')"

# shellcheck disable=SC1091
. "$ROOT/env.sh" base
PY="$ROOT/.venv/bin/python3"
PY_SITE="$("$PY" -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])')"
mkdir -p "$EXT/src" "$PREFIX"

build_opencv() {
  local src="$EXT/src/opencv-$OPENCV_VERSION"
  [ -d "$src" ] || git clone -q --depth 1 -b "$OPENCV_VERSION" \
    https://github.com/opencv/opencv.git "$src"
  cmake -S "$src" -B "$EXT/build/opencv" -G Ninja \
    -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_INSTALL_PREFIX="$PREFIX" \
    "-DCMAKE_INSTALL_RPATH=$PREFIX/lib" \
    -DBUILD_LIST=core,imgproc,imgcodecs,highgui,videoio,calib3d,features2d,flann,python3 \
    -DBUILD_TESTS=OFF -DBUILD_PERF_TESTS=OFF -DBUILD_EXAMPLES=OFF -DBUILD_DOCS=OFF \
    -DBUILD_opencv_apps=OFF -DBUILD_JAVA=OFF -DBUILD_opencv_python2=OFF \
    -DBUILD_ZLIB=ON -DBUILD_PNG=ON -DBUILD_JPEG=ON \
    -DWITH_TIFF=OFF -DWITH_WEBP=OFF -DWITH_OPENEXR=OFF -DWITH_OPENJPEG=OFF -DWITH_JASPER=OFF \
    -DWITH_AVIF=OFF -DWITH_IMGCODEC_HDR=OFF -DWITH_IMGCODEC_SUNRASTER=OFF \
    -DWITH_FFMPEG=OFF -DWITH_GSTREAMER=OFF -DWITH_QT=OFF -DWITH_OPENCL=OFF -DWITH_EIGEN=OFF \
    -DWITH_PROTOBUF=OFF -DWITH_TBB=OFF -DWITH_IPP=OFF -DWITH_LAPACK=OFF -DWITH_OPENVINO=OFF \
    -DPYTHON3_EXECUTABLE="$PY" \
    -DOPENCV_PYTHON3_INSTALL_PATH="$PY_SITE" \
    -DOPENCV_GENERATE_PKGCONFIG=ON
  cmake --build "$EXT/build/opencv" -j "$JOBS"
  cmake --install "$EXT/build/opencv"
  "$PY" -c 'import cv2; print("cv2", cv2.__version__)'
}

build_boost_python() {
  # Boost's CMake build; the b2 build in this release does not produce Boost.Python on its own.
  local name="boost-$BOOST_VERSION"
  local src="$EXT/src/$name-cmake"
  if [ ! -d "$src" ]; then
    curl -fsSL -o "$EXT/src/$name-cmake.tar.xz" \
      "https://github.com/boostorg/boost/releases/download/$name/$name-cmake.tar.xz"
    mkdir -p "$src"
    tar -C "$src" --strip-components=1 -xJf "$EXT/src/$name-cmake.tar.xz"
  fi
  cmake -S "$src" -B "$EXT/build/boost_python" -G Ninja \
    -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_INSTALL_PREFIX="$PREFIX" \
    "-DCMAKE_INSTALL_RPATH=$PREFIX/lib" \
    -DBUILD_SHARED_LIBS=ON \
    -DBOOST_INCLUDE_LIBRARIES=python \
    -DBOOST_ENABLE_PYTHON=ON \
    -DPython_EXECUTABLE="$PY" \
    -DBUILD_TESTING=OFF
  cmake --build "$EXT/build/boost_python" -j "$JOBS"
  cmake --install "$EXT/build/boost_python"
  ls "$PREFIX"/lib/libboost_python*
}

case "${1:-}" in
  opencv) build_opencv ;;
  boost_python) build_boost_python ;;
  *) echo "usage: ext.sh opencv|boost_python" >&2; exit 2 ;;
esac
