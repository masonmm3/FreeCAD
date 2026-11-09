# SPDX-License-Identifier: LGPL-2.1-or-later

add_subdirectory(App)

if(BUILD_GUI)
    add_executable(SketcherPointInference_tests_run Gui/PointInference.cpp)
    target_include_directories(SketcherPointInference_tests_run PRIVATE ${CMAKE_SOURCE_DIR}/src)
    target_link_libraries(SketcherPointInference_tests_run gtest_main)
    add_test(NAME SketcherPointInference_tests_run COMMAND SketcherPointInference_tests_run)
endif()

target_link_libraries(Sketcher_tests_run
    GTest::gtest_main
    ${Python3_LIBRARIES}
    Sketcher
)
