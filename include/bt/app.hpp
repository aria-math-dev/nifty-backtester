#pragma once
#include <cstddef>
#include <string>
#include <vector>

#include "bt/walk_forward.hpp"

namespace bt {

struct Options {
    std::string data;
    Costs costs;
    std::size_t train = 504, refit = 126, from = 0;
    bool folds = false, grid = false, sizing = false, years = false;
    std::string csv, falls, signals, summary, trades;
};

const char* usage();

// args: the data file, then the options. Throws std::invalid_argument with a message.
Options parse_options(const std::vector<std::string>& args);

struct Run {
    std::string key;   // short id, used in files
    std::string name;  // shown to people
    std::string kind;  // benchmark, rule or yardstick
    bool shown;        // drawn on the dashboard from the start
    Result result;
};

std::vector<SmaParams> default_grid();

// Every rule the program compares is listed here and nowhere else.
std::vector<Run> run_rules(const std::vector<Bar>& bars, const Options& options,
                           WalkForwardSma& walk);

}  // namespace bt
