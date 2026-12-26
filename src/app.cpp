#include "bt/app.hpp"

#include <cmath>
#include <stdexcept>

namespace bt {
namespace {

constexpr std::size_t kLongestFixedWarmup = 200;

double to_number(const std::string& flag, const std::string& text, double limit) {
    std::size_t used = 0;
    double value = -1;
    try {
        value = std::stod(text, &used);
    } catch (const std::exception&) {
        used = 0;
    }
    if (used == 0 || used != text.size() || !std::isfinite(value) || value < 0) {
        throw std::invalid_argument("bad number for " + flag + ": " + text);
    }
    if (value >= limit) {
        if (flag == "--rf" || flag == "--div-yield") {
            throw std::invalid_argument(flag + " is a fraction: 0.065 means 6.5%, so " + text +
                                        " is too large");
        }
        throw std::invalid_argument(flag + " is too large: " + text);
    }
    return value;
}

std::size_t to_count(const std::string& flag, const std::string& text) {
    const double value = to_number(flag, text, 1e9);
    if (value != std::floor(value)) {
        throw std::invalid_argument(flag + " must be a whole number: " + text);
    }
    return static_cast<std::size_t>(value);
}

bool set_switch(Options& options, const std::string& flag) {
    if (flag == "--folds") options.folds = true;
    else if (flag == "--grid") options.grid = true;
    else if (flag == "--sizing") options.sizing = true;
    else if (flag == "--years") options.years = true;
    else if (flag == "--tax") options.costs.tax.on = true;
    else return false;
    return true;
}

void set_value(Options& options, const std::string& flag, const std::string& text) {
    Costs& costs = options.costs;
    if (flag == "--buy-bps") costs.buy_bps = to_number(flag, text, 10000);
    else if (flag == "--sell-bps") costs.sell_bps = to_number(flag, text, 10000);
    else if (flag == "--slippage-bps") costs.slippage_bps = to_number(flag, text, 10000);
    else if (flag == "--rf") costs.annual_rf = to_number(flag, text, 1);
    else if (flag == "--div-yield") costs.dividend_yield = to_number(flag, text, 1);
    else if (flag == "--from") options.from = to_count(flag, text);
    else if (flag == "--train") options.train = to_count(flag, text);
    else if (flag == "--refit") options.refit = to_count(flag, text);
    else if (flag == "--csv") options.csv = text;
    else if (flag == "--falls") options.falls = text;
    else if (flag == "--signals") options.signals = text;
    else if (flag == "--summary") options.summary = text;
    else if (flag == "--trades") options.trades = text;
    else if (flag == "--capital") {
        costs.tax.capital = to_number(flag, text, 1e12);
        if (costs.tax.capital <= 0) throw std::invalid_argument("--capital must be above 0");
    } else {
        throw std::invalid_argument("unknown option " + flag);
    }
}

}  // namespace

const char* usage() {
    return "usage: backtester <data.csv> [options]\n"
           "  --buy-bps N       charge on buys        (default 10)\n"
           "  --sell-bps N      charge on sells       (default 10)\n"
           "  --slippage-bps N  price slippage        (default 5)\n"
           "  --rf R            annual risk-free rate as a fraction (default 0; 6.5% is 0.065)\n"
           "  --div-yield R     annual dividend yield added to price-only data (default 0)\n"
           "  --from N          first bar to score (default --train). Below --train, only the\n"
           "                    fixed rules run; at least 200\n"
           "  --train N         walk-forward fit window in bars (default 504)\n"
           "  --refit N         bars between refits             (default 126)\n"
           "  --folds           print the parameters chosen at each refit\n"
           "  --grid            Sharpe of every SMA pair, and whether the best beats luck\n"
           "  --tax             Indian capital gains tax\n"
           "  --capital N       starting rupees, for the tax-free allowance (default 100000)\n"
           "  --sizing          hold less when the index is jumpy (10% volatility target)\n"
           "  --years           return of each strategy by calendar year\n"
           "  --summary FILE    write each strategy's headline numbers to FILE\n"
           "  --csv FILE        write every strategy's daily value to FILE\n"
           "  --falls FILE      write every strategy's daily fall from its peak to FILE\n"
           "  --signals FILE    write what each strategy does at the next open to FILE\n"
           "  --trades FILE     write every buy and sell, with its fill price, to FILE\n";
}

Options parse_options(const std::vector<std::string>& args) {
    if (args.empty()) throw std::invalid_argument("no data file");
    Options options;
    options.data = args[0];
    for (std::size_t i = 1; i < args.size(); ++i) {
        const std::string& flag = args[i];
        if (set_switch(options, flag)) continue;
        if (i + 1 >= args.size()) throw std::invalid_argument("missing value for " + flag);
        set_value(options, flag, args[++i]);
    }
    if (options.from == 0) options.from = options.train;
    if (options.from < options.train) {
        if (options.from < kLongestFixedWarmup) {
            throw std::invalid_argument("--from must be at least 200 so the averages are ready");
        }
        if (!options.csv.empty()) {
            throw std::invalid_argument("--csv needs --from at or after --train");
        }
    }
    return options;
}

std::vector<SmaParams> default_grid() {
    std::vector<SmaParams> grid;
    for (int fast : {5, 10, 20, 50}) {
        for (int slow : {50, 100, 150, 200}) {
            if (fast < slow) grid.push_back({fast, slow});
        }
    }
    return grid;
}

std::vector<Run> run_rules(const std::vector<Bar>& bars, const Options& options,
                           WalkForwardSma& walk) {
    const Costs& costs = options.costs;
    const std::size_t from = options.from;
    BuyAndHold hold;
    SmaCross sma(50, 200);
    Momentum momentum(126);

    std::vector<Run> runs;
    runs.push_back({"buy_and_hold", "Buy and hold", "benchmark", true,
                    run_backtest(bars, hold, costs, from)});
    runs.push_back({"sma_50_200", "SMA 50/200", "rule", false, run_backtest(bars, sma, costs, from)});
    runs.push_back({"momentum_126", "Momentum 126", "rule", false,
                    run_backtest(bars, momentum, costs, from)});
    if (from < options.train) return runs;

    runs.push_back({"walk_forward", "Walk-forward SMA", "rule", true,
                    run_backtest(bars, walk, costs, from)});
    // same average time in the market as walk-forward, with no timing
    const double share = compute_metrics(runs.back().result).exposure;
    const std::string name = "Fixed mix " + std::to_string(std::lround(100 * share)) + "%";
    FixedShare mix(share);
    runs.push_back({"fixed_mix", name, "yardstick", true, run_backtest(bars, mix, costs, from)});
    return runs;
}

}  // namespace bt
