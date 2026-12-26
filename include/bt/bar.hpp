#pragma once
#include <string>
#include <vector>

namespace bt {

struct Bar {
    std::string date;  // YYYY-MM-DD
    double open = 0, high = 0, low = 0, close = 0;
};

// Days since 1970-01-01. Throws std::runtime_error unless `date` is a real YYYY-MM-DD date.
int day_number(const std::string& date);

// Reads a CSV with Date, Open, High, Low, Close columns (other columns are ignored).
// Rows with a missing price ("" or "null") are skipped. Throws std::runtime_error on
// bad numbers, non-positive prices, high below low, bad dates, or dates that are not
// strictly increasing.
std::vector<Bar> load_csv(const std::string& path);

}  // namespace bt
