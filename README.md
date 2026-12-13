# ros2_mac

macOS(Apple Silicon)에서 ROS 2 Jazzy와 ros2_plus를 소스로 빌드한다. rviz는 OpenGL 4.1 core(GL3Plus)와 Metal로도 그릴 수 있다.

실험 지원이다. 확인한 환경은 M2, macOS 15.7, 메모리 8 GB 한 대다. 저장소 목록은 이 환경에서 마지막으로 빌드하고 시험한 커밋에 고정돼 있다.

## 구조

| 층 | 폴더 | 목록 | 내용 |
| --- | --- | --- | --- |
| underlay | `underlay/` | `underlay.repos` | 원본 Jazzy(ros2/ros2 jazzy `cf1dbea`)와 rmw_zenoh 0.2.13 |
| ws | `ws/` | `overlay.repos` | ros2_plus 포크 20개 |
| mac | `mac/` | `mac.repos`, `pkgs/` | rviz `macos` 브랜치(GL3Plus, Metal), VideoToolbox JPEG 디코더 |
| 외부 라이브러리 | Homebrew, `ext/` | `Brewfile`, `ext.sh` | Qt 5, Eigen 3 등. OpenCV 4와 Boost.Python은 `ext/`에 직접 빌드한다 |

Linux에서는 underlay가 apt의 `/opt/ros/jazzy`에 해당한다. macOS에는 바이너리 배포가 없어서 underlay도 소스로 빌드한다.

## 설치

필요한 것: Xcode Command Line Tools, Homebrew, 디스크 25 GB. 빌드는 기본으로 코어의 절반을 쓰고, M2에서 1시간 넘게 걸린다.

```bash
git clone https://github.com/nevlife/ros2_mac.git
cd ros2_mac
./setup.sh
```

`setup.sh`는 아래 단계를 차례로 실행한다. 단계 이름을 주면 그 단계만 실행한다(`./setup.sh ws mac`).

| 단계 | 하는 일 |
| --- | --- |
| `brew` | `Brewfile`의 패키지와 Rust stable toolchain(zenoh가 쓴다)을 설치한다 |
| `venv` | `.venv`(Python 3.12)를 만들고 `requirements-mac.txt`를 설치한다 |
| `src` | 세 목록을 `vcs import`로 받고 `patches/<층>/<저장소>/`의 패치를 적용한다 |
| `ext` | OpenCV 4와 Boost.Python을 `ext/`에 빌드한다 |
| `underlay`, `ws`, `mac` | 그 층을 빌드한다(`build.sh`) |

빌드 병렬도는 `BUILD_JOBS`(동시에 빌드할 패키지 수, 기본 2)와 `MAKE_JOBS`(패키지마다 컴파일러 수)로 바꾼다.

## 사용

```bash
source env.sh          # underlay + ws (ros2_plus)
source env.sh mac      # underlay + ws + mac
source env.sh stock    # 원본 Jazzy만
```

- 기본 RMW는 rmw_zenoh다. 노드를 띄우기 전에 `ros2 run rmw_zenoh_cpp rmw_zenohd`로 router를 띄운다. Cyclone DDS도 빌드된다(`RMW_IMPLEMENTATION=rmw_cyclonedds_cpp`).
- rviz는 기본으로 OpenGL 2.1을 쓴다. mac 층에서는 `RVIZ_RENDER_SYSTEM=gl3plus` 또는 `RVIZ_RENDER_SYSTEM=metal`로 바꿀 수 있다. Metal은 Ogre 1.12의 실험 렌더 시스템에 패치를 더해 쓴다.

## 빠진 것

underlay 목록에서 뺀 저장소: Fast DDS와 그 RMW, Connext, iceoryx, rosidl_rust, sros2, rqt와 Qt GUI 바인딩, realtime_support와 tlsf, ros_tutorials, examples, uncrustify_vendor.

빌드되지 않는 패키지:

| 패키지 | 이유 |
| --- | --- |
| demo_nodes_cpp_native | rmw_fastrtps를 쓴다 |
| image_tools, intra_process_demo | OpenCV를 쓴다 |
| lttngpy, tracetools_trace, tracetools_launch, tracetools_test, ros2trace와 그 시험 패키지 | LTTng는 Linux 전용이다. tracetools는 빌드되고 trace 지점은 빈 함수다 |
| pendulum_control | realtime_support를 쓴다 |
| tf2_bullet | Bullet을 설치하지 않는다 |
| test_security | sros2가 없다 |
| theora_image_transport | libtheora가 없다 |

## macOS에서 고친 것

| 저장소 | 위치 | 내용 |
| --- | --- | --- |
| rosbag2 | `patches/underlay/rosbag2`, `patches/ws/rosbag2` | clang은 중괄호 초기화 뒤의 thread safety attribute를 받지 않는다 |
| rviz(ws) | `patches/ws/rviz` | macOS의 `pthread_setname_np`는 인자가 하나다 |
| rviz(mac) | `macos` 브랜치 | GL3Plus용 GLSL 1.50 core 프로그램, Metal 점군과 선택 셰이더, Ogre Metal 수정(`rviz_ogre_vendor/patches/0006`~`0013`) |

## Homebrew와 맞추는 것

| 문제 | 처리 |
| --- | --- |
| Homebrew `opencv`는 Qt 6을 의존해 `qt@5`와 함께 설치되지 않는다 | `ext.sh opencv`로 최소 구성을 빌드한다 |
| Homebrew 기본 `eigen`은 5.x다 | `eigen@3`를 `CMAKE_PREFIX_PATH` 앞에 둔다(`env.sh`) |
| Homebrew `cmake`는 4.x라 오래된 `cmake_minimum_required`를 거절한다 | venv에 cmake 3.31을 설치한다 |
| SIP가 보호된 실행 파일을 거친 프로세스에서 `DYLD_LIBRARY_PATH`를 지운다 | 라이브러리에 rpath를 넣는다(`build.sh`) |
| `qt@5`는 2027-05-19 뒤로 Homebrew에서 새로 설치할 수 없다 | 그 뒤에는 Qt 5를 직접 빌드해야 한다 |

## 시험과 측정 도구

- `tests/`: 원본, ros2_plus, ros2_plus + 공통 executor 사이에서 토픽, 큰 Image, 서비스, 파라미터, 액션, tf를 zenoh와 Cyclone으로 주고받는다. SIGKILL한 노드가 그래프에서 빠지는 시간도 본다. `.venv/bin/python3 -m pytest tests`로 돌린다. 시험이 층마다 깨끗한 환경을 만들므로 `env.sh`를 먼저 불러올 필요는 없다.
- `bench/`: rviz 부하 발행기(`opt_pub.py`, `jpeg_pub.py`)와 실행기(`run_rviz_jpeg.py`, `batch_jpeg.py`). rviz의 `RVIZ_FRAME_LOG`, `RVIZ_LATENCY_LOG`로 프레임과 지연을 기록한다.

## 라이선스

Apache License 2.0(`LICENSE`).
