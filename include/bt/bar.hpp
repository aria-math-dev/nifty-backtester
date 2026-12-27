#pragma once
#include <string>
#include <utility>
#include <vector>

namespace bt {

// days since 1970-01-01; throws if the text is not a real YYYY-MM-DD date
int day_number(const std::string& date);

struct Bar {
    std::string date;
    double open = 0, high = 0, low = 0, close = 0;
    int day = 0;  // day_number(date), worked out once because the engine needs it constantly

    Bar() = default;
    Bar(std::string when, double o, double h, double l, double c)
        : date(std::move(when)), open(o), high(h), low(l), close(c), day(day_number(date)) {}
};

std::vector<Bar> load_csv(const std::string& path);

// one line of a CSV file cut at the commas
std::vector<std::string> split_fields(std::string line);

}  // namespace bt
