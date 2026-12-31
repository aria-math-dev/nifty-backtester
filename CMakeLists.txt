cmake_minimum_required(VERSION 3.16)
project(nifty_backtester LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
if(NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE Release)
endif()

add_library(bt src/csv.cpp src/strategy.cpp src/engine.cpp src/stats.cpp src/walk_forward.cpp
            src/app.cpp src/report.cpp src/portfolio.cpp src/event_engine.cpp)
target_include_directories(bt PUBLIC include)
# no fused multiply-add: results must not depend on the machine, and a * s - a * s must be zero
target_compile_options(bt PUBLIC -Wall -Wextra -Wpedantic -ffp-contract=off)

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

# the multi-share simulator, driven by target weights from the research code
add_executable(portfolio src/portfolio_main.cpp)
target_link_libraries(portfolio PRIVATE bt)

enable_testing()
add_executable(tests tests/tests.cpp)
target_link_libraries(tests PRIVATE bt)
add_test(NAME tests COMMAND tests)
add_executable(portfolio_tests tests/portfolio_tests.cpp)
target_link_libraries(portfolio_tests PRIVATE bt)
add_test(NAME portfolio COMMAND portfolio_tests)
add_executable(event_tests tests/event_tests.cpp)
target_link_libraries(event_tests PRIVATE bt)
add_test(NAME events COMMAND event_tests)

# the Python and Node checks run from ctest too, where the tools for them are installed
find_package(Python3 COMPONENTS Interpreter)
find_program(BT_NODE node)
find_program(BT_WASM_LD wasm-ld)
find_program(BT_CLANGXX clang++)
if(Python3_FOUND)
  add_test(NAME crosscheck COMMAND ${Python3_EXECUTABLE} ${CMAKE_SOURCE_DIR}/scripts/crosscheck.py
           ${CMAKE_SOURCE_DIR}/data/sample.csv $<TARGET_FILE:backtester>)
  add_test(NAME golden COMMAND ${Python3_EXECUTABLE} ${CMAKE_SOURCE_DIR}/tests/test_golden.py
           $<TARGET_FILE:backtester>)
  add_test(NAME merge COMMAND ${Python3_EXECUTABLE} ${CMAKE_SOURCE_DIR}/tests/test_merge.py)
  add_test(NAME fetch COMMAND ${Python3_EXECUTABLE} ${CMAKE_SOURCE_DIR}/tests/test_fetch.py)
  add_test(NAME history COMMAND ${Python3_EXECUTABLE} ${CMAKE_SOURCE_DIR}/tests/test_history.py)
  if(BT_NODE AND BT_WASM_LD AND BT_CLANGXX)
    add_test(NAME page COMMAND ${BT_NODE} ${CMAKE_SOURCE_DIR}/tests/test_page.mjs
             $<TARGET_FILE:backtester>)
  endif()
endif()

add_executable(bench bench/bench.cpp)
target_link_libraries(bench PRIVATE bt)
