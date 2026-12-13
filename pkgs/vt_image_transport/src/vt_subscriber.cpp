// Copyright 2026 nevlife
// Licensed under the Apache License, Version 2.0

#include <cstring>
#include <memory>
#include <string>

#include <opencv2/imgcodecs.hpp>

#include "image_transport/simple_subscriber_plugin.hpp"
#include "pluginlib/class_list_macros.hpp"
#include "rclcpp/logging.hpp"
#include "sensor_msgs/msg/compressed_image.hpp"
#include "sensor_msgs/msg/image.hpp"
#include "vt_image_transport/vt_jpeg_decoder.hpp"

namespace vt_image_transport
{

using sensor_msgs::msg::CompressedImage;
using sensor_msgs::msg::Image;

/// Reads the standard compressed topic and decodes JPEG with VideoToolbox into bgra8.
/**
 * Frames the hardware decoder refuses (PNG, progressive JPEG) are decoded with OpenCV.
 */
class VtSubscriber : public image_transport::SimpleSubscriberPlugin<CompressedImage>
{
public:
  std::string getTransportName() const override {return "vtcompressed";}

protected:
  std::string getTopicToSubscribe(const std::string & base_topic) const override
  {
    return base_topic + "/compressed";
  }

  void internalCallback(
    const CompressedImage::ConstSharedPtr & msg, const Callback & user_cb) override
  {
    auto image = std::make_shared<Image>();
    image->header = msg->header;
    CVPixelBufferRef frame = decoder_.decode(msg->data.data(), msg->data.size());
    if (frame != nullptr) {
      copy_bgra(frame, *image);
      CVPixelBufferRelease(frame);
    } else if (!decode_with_opencv(*msg, *image)) {
      return;
    }
    user_cb(image);
  }

private:
  static void copy_bgra(CVPixelBufferRef frame, Image & image)
  {
    CVPixelBufferLockBaseAddress(frame, kCVPixelBufferLock_ReadOnly);
    const auto * src = static_cast<const uint8_t *>(CVPixelBufferGetBaseAddress(frame));
    const size_t src_step = CVPixelBufferGetBytesPerRow(frame);
    image.width = static_cast<uint32_t>(CVPixelBufferGetWidth(frame));
    image.height = static_cast<uint32_t>(CVPixelBufferGetHeight(frame));
    image.encoding = "bgra8";
    image.step = image.width * 4;
    image.data.resize(static_cast<size_t>(image.step) * image.height);
    for (uint32_t row = 0; row < image.height; ++row) {
      std::memcpy(&image.data[row * image.step], src + row * src_step, image.step);
    }
    CVPixelBufferUnlockBaseAddress(frame, kCVPixelBufferLock_ReadOnly);
  }

  bool decode_with_opencv(const CompressedImage & msg, Image & image)
  {
    RCLCPP_WARN_ONCE(
      logger_, "VideoToolbox did not decode a frame (%s), using OpenCV for such frames",
      decoder_.error().c_str());
    cv::Mat mat = cv::imdecode(cv::Mat(msg.data), cv::IMREAD_UNCHANGED);
    if (mat.empty()) {
      RCLCPP_ERROR_THROTTLE(logger_, clock_, 5000, "could not decode a compressed image");
      return false;
    }
    image.width = mat.cols;
    image.height = mat.rows;
    image.encoding = mat.channels() == 1 ? "mono8" : (mat.channels() == 4 ? "bgra8" : "bgr8");
    if (mat.depth() == CV_16U) {
      image.encoding = mat.channels() == 1 ? "mono16" : "bgr16";
    }
    image.step = static_cast<uint32_t>(mat.cols * mat.elemSize());
    image.data.resize(static_cast<size_t>(image.step) * mat.rows);
    for (int row = 0; row < mat.rows; ++row) {
      std::memcpy(&image.data[row * image.step], mat.ptr(row), image.step);
    }
    return true;
  }

  VtJpegDecoder decoder_;
  rclcpp::Logger logger_ = rclcpp::get_logger("vt_image_transport");
  rclcpp::Clock clock_{RCL_STEADY_TIME};
};

}  // namespace vt_image_transport

PLUGINLIB_EXPORT_CLASS(vt_image_transport::VtSubscriber, image_transport::SubscriberPlugin)
