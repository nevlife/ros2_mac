// Copyright 2026 nevlife
// Licensed under the Apache License, Version 2.0

#ifndef VT_IMAGE_TRANSPORT__VT_JPEG_DECODER_HPP_
#define VT_IMAGE_TRANSPORT__VT_JPEG_DECODER_HPP_

#include <VideoToolbox/VideoToolbox.h>

#include <cstddef>
#include <cstdint>
#include <string>

namespace vt_image_transport
{

/// Read the frame size from the SOF marker. Returns false if the data is not a JPEG.
bool jpeg_size(const uint8_t * data, size_t size, int * width, int * height, bool * progressive);

/// Decodes JPEG frames with the VideoToolbox hardware decoder.
/**
 * The output is a BGRA pixel buffer backed by an IOSurface, so OpenGL and Metal can use it
 * as a texture without a copy. One decoder serves one stream; it is not thread safe.
 */
class VtJpegDecoder
{
public:
  VtJpegDecoder() = default;
  ~VtJpegDecoder();
  VtJpegDecoder(const VtJpegDecoder &) = delete;
  VtJpegDecoder & operator=(const VtJpegDecoder &) = delete;

  /// Decode one frame. Returns a retained buffer that the caller releases, or nullptr.
  CVPixelBufferRef decode(const uint8_t * data, size_t size);

  /// Reason for the last nullptr from decode().
  const std::string & error() const {return error_;}

private:
  bool ensure_session(int width, int height);
  void reset();
  static void on_frame(
    void * decoder, void * frame, OSStatus status, VTDecodeInfoFlags flags,
    CVImageBufferRef image, CMTime pts, CMTime duration);

  VTDecompressionSessionRef session_ = nullptr;
  CMVideoFormatDescriptionRef format_ = nullptr;
  int width_ = 0;
  int height_ = 0;
  CVPixelBufferRef decoded_ = nullptr;
  OSStatus frame_status_ = noErr;
  std::string error_;
};

}  // namespace vt_image_transport

#endif  // VT_IMAGE_TRANSPORT__VT_JPEG_DECODER_HPP_
