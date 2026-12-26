#include <cstdio>
#include <exception>
#include <stdexcept>
#include <vector>

#include "bt/report.hpp"

int main(int argc, char** argv) {
    if (argc < 2) {
        std::fputs(bt::usage(), stderr);
        return 2;
    }
    try {
        const bt::Options options = bt::parse_options({argv + 1, argv + argc});
        const std::vector<bt::Bar> bars = bt::load_csv(options.data);
        bt::WalkForwardSma walk(options.train, options.refit, bt::default_grid(), options.costs);
        if (bars.size() <= options.from + 1) throw std::runtime_error("need more bars than --from");

        const std::vector<bt::Run> runs = bt::run_rules(bars, options, walk);
        bt::print_report(bars, options, runs, walk);
        bt::write_files(bars, options, runs);
    } catch (const std::exception& error) {
        std::fprintf(stderr, "error: %s\n", error.what());
        return 1;
    }
    return 0;
}
