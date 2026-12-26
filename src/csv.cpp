#include "bt/bar.hpp"

#include <algorithm>
#include <cmath>
#include <fstream>
#include <sstream>
#include <stdexcept>

namespace bt {
namespace {

std::vector<std::string> split(std::string line) {
    if (!line.empty() && line.back() == '\r') line.pop_back();
    std::vector<std::string> fields;
    std::stringstream stream(line);
    std::string field;
    while (std::getline(stream, field, ',')) fields.push_back(field);
    if (!line.empty() && line.back() == ',') fields.push_back("");
    return fields;
}

double to_price(const std::string& text, const std::string& date) {
    std::size_t used = 0;
    double value = 0;
    try {
        value = std::stod(text, &used);
    } catch (const std::exception&) {
        used = 0;
    }
    if (used == 0 || used != text.size() || !std::isfinite(value) || value <= 0) {
        throw std::runtime_error("bad price '" + text + "' on " + date);
    }
    return value;
}

}  // namespace

std::vector<Bar> load_csv(const std::string& path) {
    std::ifstream file(path);
    if (!file) throw std::runtime_error("cannot open " + path);

    std::string line;
    if (!std::getline(file, line)) throw std::runtime_error(path + " is empty");
    const std::vector<std::string> header = split(line);

    const std::string names[5] = {"Date", "Open", "High", "Low", "Close"};
    std::size_t column[5];
    for (int i = 0; i < 5; ++i) {
        auto found = std::find(header.begin(), header.end(), names[i]);
        if (found == header.end()) throw std::runtime_error("missing column " + names[i]);
        column[i] = static_cast<std::size_t>(found - header.begin());
    }

    std::vector<Bar> bars;
    while (std::getline(file, line)) {
        const std::vector<std::string> fields = split(line);
        if (fields.empty()) continue;

        std::string value[5];
        bool missing = false;
        for (int i = 0; i < 5; ++i) {
            if (column[i] < fields.size()) value[i] = fields[column[i]];
            if (value[i].empty() || value[i] == "null") missing = true;
        }
        if (missing) continue;

        Bar bar;
        bar.date = value[0].substr(0, 10);
        bar.open = to_price(value[1], bar.date);
        bar.high = to_price(value[2], bar.date);
        bar.low = to_price(value[3], bar.date);
        bar.close = to_price(value[4], bar.date);
        if (!bars.empty() && bar.date <= bars.back().date) {
            throw std::runtime_error("dates not strictly increasing at " + bar.date);
        }
        bars.push_back(bar);
    }
    return bars;
}

}  // namespace bt
