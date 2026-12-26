// How long the engine takes. Usage: bench <data.csv>
#include <chrono>
#include <cstdio>

#include "bt/app.hpp"

namespace {

// fastest of several tries, which leaves out pauses caused by other programs
template <class Work>
double best_ms(Work work, int tries) {
    double best = 1e300;
    for (int i = 0; i < tries; ++i) {
        const auto start = std::chrono::steady_clock::now();
        work();
        const std::chrono::duration<double, std::milli> took = std::chrono::steady_clock::now() - start;
        if (took.count() < best) best = took.count();
    }
    return best;
}

}  // namespace

int main(int argc, char** argv) {
    if (argc != 2) return std::fputs("usage: bench <data.csv>\n", stderr), 1;
    const auto bars = bt::load_csv(argv[1]);
    const bt::Options options = bt::parse_options({argv[1], "--rf", "0.065", "--div-yield", "0.013"});

    std::size_t made = 0;  // used and printed, so the compiler cannot drop the work
    const double one = best_ms([&] {
        bt::BuyAndHold rule;
        made += bt::run_backtest(bars, rule, options.costs).equity.size();
    }, 200);
    const double all = best_ms([&] {
        bt::WalkForwardSma walk(options.train, options.refit, bt::default_grid(), options.costs);
        made += bt::run_rules(bars, options, walk).size();
    }, 20);

    std::printf("%zu bars\n", bars.size());
    std::printf("one rule    %8.3f ms  (%.0f ns a bar)\n", one, one * 1e6 / static_cast<double>(bars.size()));
    std::printf("every rule  %8.3f ms\n", all);
    return made == 0;
}
