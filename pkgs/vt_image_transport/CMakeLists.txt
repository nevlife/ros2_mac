cmake_minimum_required(VERSION 3.16)
project(vt_image_transport)

if(NOT APPLE)
  message(FATAL_ERROR "vt_image_transport needs macOS (VideoToolbox)")
endif()

find_package(ament_cmake REQUIRED)
find_package(image_transport REQUIRED)
find_package(OpenCV 4 REQUIRED COMPONENTS core imgcodecs)
find_package(pluginlib REQUIRED)
find_package(rclcpp REQUIRED)
find_package(sensor_msgs REQUIRED)

set(apple_frameworks
  "-framework VideoToolbox" "-framework CoreMedia" "-framework CoreVideo"
  "-framework CoreFoundation")

# The decoder alone, for other packages (rviz) that want the IOSurface-backed frames.
add_library(vt_jpeg_decoder SHARED src/vt_jpeg_decoder.cpp)
target_compile_features(vt_jpeg_decoder PUBLIC cxx_std_17)
target_include_directories(vt_jpeg_decoder PUBLIC
  "$<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>"
  "$<INSTALL_INTERFACE:include/${PROJECT_NAME}>")
target_link_libraries(vt_jpeg_decoder PUBLIC ${apple_frameworks})

add_library(${PROJECT_NAME} SHARED src/vt_subscriber.cpp)
target_link_libraries(${PROJECT_NAME}
  vt_jpeg_decoder
  image_transport::image_transport
  pluginlib::pluginlib
  rclcpp::rclcpp
  ${sensor_msgs_TARGETS}
  opencv_core opencv_imgcodecs)

add_executable(vt_decode_bench src/vt_decode_bench.cpp)
target_link_libraries(vt_decode_bench vt_jpeg_decoder opencv_core opencv_imgcodecs)

pluginlib_export_plugin_description_file(image_transport plugins.xml)

install(DIRECTORY include/ DESTINATION include/${PROJECT_NAME})
install(TARGETS vt_jpeg_decoder EXPORT export_vt_jpeg_decoder
  ARCHIVE DESTINATION lib LIBRARY DESTINATION lib RUNTIME DESTINATION bin)
install(TARGETS ${PROJECT_NAME}
  ARCHIVE DESTINATION lib LIBRARY DESTINATION lib RUNTIME DESTINATION bin)
install(TARGETS vt_decode_bench DESTINATION lib/${PROJECT_NAME})

ament_export_targets(export_vt_jpeg_decoder HAS_LIBRARY_TARGET)
ament_package()
