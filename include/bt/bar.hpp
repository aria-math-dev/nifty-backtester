#pragma once
#include <string>
#include <vector>

namespace bt {

struct Bar {
    std::string date;  // YYYY-MM-DD
    double open = 0, high = 0, low = 0, close = 0;
};

// Reads a CSV with Date, Open, High, Low, Close columns (other columns are ignored).
// Rows with a missing price ("" or "null") are skipped. Throws std::runtime_error
// on bad numbers, non-positive prices or dates that are not strictly increasing.
std::vector<Bar> load_csv(const std::string& path);

}  // namespace bt
