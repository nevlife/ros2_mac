// Copyright 2026 nevlife
// Licensed under the Apache License, Version 2.0

#include "vt_image_transport/vt_jpeg_decoder.hpp"

#include <string>

namespace vt_image_transport
{

bool jpeg_size(const uint8_t * data, size_t size, int * width, int * height, bool * progressive)
{
  if (size < 4 || data[0] != 0xFF || data[1] != 0xD8) {
    return false;
  }
  size_t i = 2;
  while (i + 4 <= size) {
    if (data[i] != 0xFF) {
      return false;
    }
    const uint8_t marker = data[i + 1];
    if (marker == 0xFF) {
      ++i;
      continue;
    }
    const size_t length = (static_cast<size_t>(data[i + 2]) << 8) | data[i + 3];
    // SOF0..SOF15 carry the size, except DHT (C4), JPG (C8) and DAC (CC).
    if (marker >= 0xC0 && marker <= 0xCF && marker != 0xC4 && marker != 0xC8 && marker != 0xCC) {
      if (i + 9 > size) {
        return false;
      }
      *height = (data[i + 5] << 8) | data[i + 6];
      *width = (data[i + 7] << 8) | data[i + 8];
      *progressive = marker == 0xC2;
      return *width > 0 && *height > 0;
    }
    if (marker == 0xDA) {
      return false;
    }
    i += 2 + length;
  }
  return false;
}

VtJpegDecoder::~VtJpegDecoder()
{
  reset();
}

void VtJpegDecoder::reset()
{
  if (session_ != nullptr) {
    VTDecompressionSessionInvalidate(session_);
    CFRelease(session_);
    session_ = nullptr;
  }
  if (format_ != nullptr) {
    CFRelease(format_);
    format_ = nullptr;
  }
  width_ = height_ = 0;
}

void VtJpegDecoder::on_frame(
  void * decoder, void *, OSStatus status, VTDecodeInfoFlags,
  CVImageBufferRef image, CMTime, CMTime)
{
  auto * self = static_cast<VtJpegDecoder *>(decoder);
  self->frame_status_ = status;
  if (status == noErr && image != nullptr) {
    self->decoded_ = CVPixelBufferRetain(image);
  }
}

static CFDictionaryRef make_dict(const void ** keys, const void ** values, CFIndex n)
{
  return CFDictionaryCreate(
    nullptr, keys, values, n, &kCFTypeDictionaryKeyCallBacks, &kCFTypeDictionaryValueCallBacks);
}

bool VtJpegDecoder::ensure_session(int width, int height)
{
  if (session_ != nullptr && width == width_ && height == height_) {
    return true;
  }
  reset();
  OSStatus st = CMVideoFormatDescriptionCreate(
    nullptr, kCMVideoCodecType_JPEG, width, height, nullptr, &format_);
  if (st != noErr) {
    error_ = "CMVideoFormatDescriptionCreate failed: " + std::to_string(st);
    return false;
  }
  const void * spec_keys[] = {kVTVideoDecoderSpecification_RequireHardwareAcceleratedVideoDecoder};
  const void * spec_values[] = {kCFBooleanTrue};
  CFDictionaryRef spec = make_dict(spec_keys, spec_values, 1);

  int32_t bgra = kCVPixelFormatType_32BGRA;
  CFNumberRef pixel_format = CFNumberCreate(nullptr, kCFNumberSInt32Type, &bgra);
  CFDictionaryRef iosurface = make_dict(nullptr, nullptr, 0);
  const void * out_keys[] = {
    kCVPixelBufferPixelFormatTypeKey, kCVPixelBufferIOSurfacePropertiesKey,
    kCVPixelBufferMetalCompatibilityKey, kCVPixelBufferOpenGLCompatibilityKey};
  const void * out_values[] = {pixel_format, iosurface, kCFBooleanTrue, kCFBooleanTrue};
  CFDictionaryRef out = make_dict(out_keys, out_values, 4);

  VTDecompressionOutputCallbackRecord callback{&VtJpegDecoder::on_frame, this};
  st = VTDecompressionSessionCreate(nullptr, format_, spec, out, &callback, &session_);
  CFRelease(out);
  CFRelease(iosurface);
  CFRelease(pixel_format);
  CFRelease(spec);
  if (st != noErr) {
    error_ = "no hardware JPEG decoder for " + std::to_string(width) + "x" +
      std::to_string(height) + " (VTDecompressionSessionCreate " + std::to_string(st) + ")";
    session_ = nullptr;
    reset();
    return false;
  }
  width_ = width;
  height_ = height;
  return true;
}

CVPixelBufferRef VtJpegDecoder::decode(const uint8_t * data, size_t size)
{
  int width = 0, height = 0;
  bool progressive = false;
  if (!jpeg_size(data, size, &width, &height, &progressive)) {
    error_ = "not a JPEG";
    return nullptr;
  }
  if (progressive) {
    error_ = "progressive JPEG";
    return nullptr;
  }
  if (!ensure_session(width, height)) {
    return nullptr;
  }
  CMBlockBufferRef block = nullptr;
  OSStatus st = CMBlockBufferCreateWithMemoryBlock(
    nullptr, const_cast<uint8_t *>(data), size, kCFAllocatorNull, nullptr, 0, size, 0, &block);
  if (st != noErr) {
    error_ = "CMBlockBufferCreateWithMemoryBlock failed: " + std::to_string(st);
    return nullptr;
  }
  CMSampleBufferRef sample = nullptr;
  st = CMSampleBufferCreateReady(nullptr, block, format_, 1, 0, nullptr, 1, &size, &sample);
  CFRelease(block);
  if (st != noErr) {
    error_ = "CMSampleBufferCreateReady failed: " + std::to_string(st);
    return nullptr;
  }
  decoded_ = nullptr;
  frame_status_ = noErr;
  // Synchronous: the block buffer points at the caller's data.
  st = VTDecompressionSessionDecodeFrame(session_, sample, 0, nullptr, nullptr);
  VTDecompressionSessionWaitForAsynchronousFrames(session_);
  CFRelease(sample);
  if (st != noErr || frame_status_ != noErr || decoded_ == nullptr) {
    error_ = "decode failed: " + std::to_string(st != noErr ? st : frame_status_);
    if (decoded_ != nullptr) {
      CVPixelBufferRelease(decoded_);
      decoded_ = nullptr;
    }
    return nullptr;
  }
  CVPixelBufferRef result = decoded_;
  decoded_ = nullptr;
  return result;
}

}  // namespace vt_image_transport
