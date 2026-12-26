#pragma once
#include <string>
#include <vector>

namespace bt {

struct Bar {
    std::string date;
    double open = 0, high = 0, low = 0, close = 0;
};

int day_number(const std::string& date);

std::vector<Bar> load_csv(const std::string& path);

}  // namespace bt
