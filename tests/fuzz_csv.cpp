// Random bytes into the price reader, the one place this program takes input it did not make.
// It may refuse them; it may not crash. CI builds this with clang's fuzzer and runs it for 30 s.
#include <cstdint>
#include <cstdio>
#include <stdexcept>
#include "bt/bar.hpp"

extern "C" int LLVMFuzzerTestOneInput(const std::uint8_t* data, std::size_t size) {
    static const char* path = "fuzz_input.csv";  // the reader takes a file name
    std::FILE* file = std::fopen(path, "wb");
    std::fwrite(data, 1, size, file);
    std::fclose(file);
    try {
        bt::load_csv(path);
    } catch (const std::runtime_error&) {
    }
    return 0;
}
