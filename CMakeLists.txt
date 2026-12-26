cmake_minimum_required(VERSION 3.16)
project(nifty_backtester LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
if(NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE Release)
endif()

add_library(bt src/csv.cpp src/strategy.cpp src/engine.cpp src/stats.cpp src/walk_forward.cpp)
target_include_directories(bt PUBLIC include)
target_compile_options(bt PUBLIC -Wall -Wextra -Wpedantic)

add_executable(backtester src/main.cpp)
target_link_libraries(backtester PRIVATE bt)

enable_testing()
add_executable(tests tests/tests.cpp)
target_link_libraries(tests PRIVATE bt)
add_test(NAME tests COMMAND tests)
