cmake_minimum_required(VERSION 3.16)
project(nifty_backtester LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
if(NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE Release)
endif()

add_library(bt src/csv.cpp src/strategy.cpp src/engine.cpp src/stats.cpp src/walk_forward.cpp
            src/app.cpp src/report.cpp)
target_include_directories(bt PUBLIC include)
target_compile_options(bt PUBLIC -Wall -Wextra -Wpedantic)

option(BT_WERROR "Treat warnings as errors" OFF)
option(BT_SANITIZE "Build with address and undefined-behaviour checks" OFF)
if(BT_WERROR)
  target_compile_options(bt PUBLIC -Werror)
endif()
if(BT_SANITIZE)
  target_compile_options(bt PUBLIC -fsanitize=address,undefined -fno-sanitize-recover=all -g)
  target_link_options(bt PUBLIC -fsanitize=address,undefined)
endif()

add_executable(backtester src/main.cpp)
target_link_libraries(backtester PRIVATE bt)

enable_testing()
add_executable(tests tests/tests.cpp)
target_link_libraries(tests PRIVATE bt)
add_test(NAME tests COMMAND tests)

add_executable(bench bench/bench.cpp)
target_link_libraries(bench PRIVATE bt)
