#include "bt/bar.hpp"

#include <algorithm>
#include <cmath>
#include <fstream>
#include <sstream>
#include <stdexcept>

namespace bt {
namespace {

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

std::vector<std::string> split_fields(std::string line) {
    if (!line.empty() && line.back() == '\r') line.pop_back();
    std::vector<std::string> fields;
    std::stringstream stream(line);
    std::string field;
    while (std::getline(stream, field, ',')) fields.push_back(field);
    if (!line.empty() && line.back() == ',') fields.push_back("");
    return fields;
}

// Runs several times for every bar, so it allocates nothing unless the date is bad.
int day_number(const std::string& date) {
    const auto fail = [&date] {
        throw std::runtime_error("bad date '" + date + "' (want YYYY-MM-DD)");
    };
    if (date.size() != 10 || date[4] != '-' || date[7] != '-') fail();
    for (int i : {0, 1, 2, 3, 5, 6, 8, 9}) {
        if (date[i] < '0' || date[i] > '9') fail();
    }
    const auto digit = [&date](int i) { return date[i] - '0'; };
    int year = 1000 * digit(0) + 100 * digit(1) + 10 * digit(2) + digit(3);
    const int month = 10 * digit(5) + digit(6);
    const int day = 10 * digit(8) + digit(9);
    if (month < 1 || month > 12) fail();

    const int lengths[12] = {31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31};
    const bool leap = year % 4 == 0 && (year % 100 != 0 || year % 400 == 0);
    int length = lengths[month - 1];
    if (month == 2 && leap) length = 29;
    if (day < 1 || day > length) fail();

    // count the year from March so the leap day comes last
    int months_after_march = month - 3;
    if (month <= 2) {
        --year;
        months_after_march = month + 9;
    }
    const int era = year / 400;
    const int year_of_era = year - era * 400;
    const int day_of_year = (153 * months_after_march + 2) / 5 + day - 1;
    const int day_of_era = year_of_era * 365 + year_of_era / 4 - year_of_era / 100 + day_of_year;
    return era * 146097 + day_of_era - 719468;
}

std::vector<Bar> load_csv(const std::string& path) {
    std::ifstream file(path);
    if (!file) throw std::runtime_error("cannot open " + path);

    std::string line;
    if (!std::getline(file, line)) throw std::runtime_error(path + " is empty");
    const std::vector<std::string> header = split_fields(line);

    const std::string names[5] = {"Date", "Open", "High", "Low", "Close"};
    std::size_t column[5];
    for (int i = 0; i < 5; ++i) {
        auto found = std::find(header.begin(), header.end(), names[i]);
        if (found == header.end()) throw std::runtime_error("missing column " + names[i]);
        column[i] = static_cast<std::size_t>(found - header.begin());
    }

    std::vector<Bar> bars;
    while (std::getline(file, line)) {
        const std::vector<std::string> fields = split_fields(line);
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
        bar.day = day_number(bar.date);  // also turns down a bad date
        bar.open = to_price(value[1], bar.date);
        bar.high = to_price(value[2], bar.date);
        bar.low = to_price(value[3], bar.date);
        bar.close = to_price(value[4], bar.date);
        if (bar.high < bar.low) throw std::runtime_error("high below low on " + bar.date);
        if (!bars.empty() && bar.date <= bars.back().date) {
            throw std::runtime_error("dates not strictly increasing at " + bar.date);
        }
        bars.push_back(bar);
    }
    return bars;
}

}  // namespace bt
