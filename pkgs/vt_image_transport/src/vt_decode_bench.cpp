// Copyright 2026 nevlife
// Licensed under the Apache License, Version 2.0
// Decode one JPEG file N times, one frame at a time as the plugin does, with VideoToolbox
// and with OpenCV; print wall and CPU milliseconds per frame.

#include <sys/resource.h>

#include <chrono>
#include <cstdio>
#include <fstream>
#include <iterator>
#include <vector>

#include <opencv2/core.hpp>
#include <opencv2/imgcodecs.hpp>

#include "vt_image_transport/vt_jpeg_decoder.hpp"

static double cpu_ms()
{
  rusage u{};
  getrusage(RUSAGE_SELF, &u);
  return (u.ru_utime.tv_sec + u.ru_stime.tv_sec) * 1e3 +
         (u.ru_utime.tv_usec + u.ru_stime.tv_usec) / 1e3;
}

template<typename F>
static void run(const char * name, int n, F && decode_once)
{
  for (int i = 0; i < 5; ++i) {
    decode_once();
  }
  const auto w0 = std::chrono::steady_clock::now();
  const double c0 = cpu_ms();
  for (int i = 0; i < n; ++i) {
    decode_once();
  }
  const double wall = std::chrono::duration<double, std::milli>(
    std::chrono::steady_clock::now() - w0).count();
  std::printf("%s: %.2f ms wall, %.2f ms cpu per frame\n", name, wall / n, (cpu_ms() - c0) / n);
}

int main(int argc, char ** argv)
{
  if (argc < 2) {
    std::fprintf(stderr, "usage: vt_decode_bench FILE.jpg [N]\n");
    return 2;
  }
  std::ifstream in(argv[1], std::ios::binary);
  std::vector<uint8_t> jpg((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
  const int n = argc > 2 ? std::atoi(argv[2]) : 120;
  cv::setNumThreads(1);

  vt_image_transport::VtJpegDecoder decoder;
  bool ok = true;
  run("videotoolbox", n, [&]() {
      CVPixelBufferRef f = decoder.decode(jpg.data(), jpg.size());
      ok = ok && f != nullptr;
      if (f != nullptr) {
        CVPixelBufferRelease(f);
      }
    });
  if (!ok) {
    std::printf("videotoolbox failed: %s\n", decoder.error().c_str());
  }
  run("opencv", n, [&]() {cv::imdecode(cv::Mat(jpg), cv::IMREAD_COLOR);});
  return ok ? 0 : 1;
}
