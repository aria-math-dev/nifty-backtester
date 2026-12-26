#include <cstdio>
#include <exception>
#include <stdexcept>
#include <string>
#include <vector>

#include "bt/walk_forward.hpp"

namespace {

const char* kUsage =
    "usage: backtester <data.csv> [options]\n"
    "  --buy-bps N       charge on buys        (default 10)\n"
    "  --sell-bps N      charge on sells       (default 10)\n"
    "  --slippage-bps N  price slippage        (default 5)\n"
    "  --rf R            annual risk-free rate (default 0, e.g. 0.065)\n"
    "  --train N         walk-forward fit window in bars (default 504)\n"
    "  --refit N         bars between refits             (default 126)\n"
    "  --folds           print the parameters chosen at each refit\n";

double to_number(const std::string& text) {
    std::size_t used = 0;
    const double value = std::stod(text, &used);
    if (used != text.size() || !(value >= 0)) throw std::invalid_argument("bad number: " + text);
    return value;
}

void print_row(const char* name, const bt::Result& result, double rf) {
    const bt::Metrics m = bt::compute_metrics(result, rf);
    std::printf("%-18s %9.1f%% %7.1f%% %7.1f%% %7.2f %7.1f%% %8.0f%% %7zu\n", name,
                100 * m.total_return, 100 * m.cagr, 100 * m.volatility, m.sharpe,
                100 * m.max_drawdown, 100 * m.exposure, m.trades);
}

}  // namespace

int main(int argc, char** argv) {
    if (argc < 2) {
        std::fputs(kUsage, stderr);
        return 2;
    }
    try {
        bt::Costs costs;
        std::size_t train = 504, refit = 126;
        bool show_folds = false;

        for (int i = 2; i < argc; ++i) {
            const std::string flag = argv[i];
            if (flag == "--folds") {
                show_folds = true;
                continue;
            }
            if (i + 1 >= argc) throw std::invalid_argument("missing value for " + flag);
            const double value = to_number(argv[++i]);
            if (flag == "--buy-bps") costs.buy_bps = value;
            else if (flag == "--sell-bps") costs.sell_bps = value;
            else if (flag == "--slippage-bps") costs.slippage_bps = value;
            else if (flag == "--rf") costs.annual_rf = value;
            else if (flag == "--train") train = static_cast<std::size_t>(value);
            else if (flag == "--refit") refit = static_cast<std::size_t>(value);
            else throw std::invalid_argument("unknown option " + flag);
        }

        const std::vector<bt::Bar> bars = bt::load_csv(argv[1]);

        std::vector<bt::SmaParams> grid;
        for (int fast : {5, 10, 20, 50}) {
            for (int slow : {50, 100, 150, 200}) {
                if (fast < slow) grid.push_back({fast, slow});
            }
        }
        bt::WalkForwardSma walk(train, refit, grid, costs);
        if (bars.size() <= train) throw std::runtime_error("need more bars than --train");

        // All strategies are compared over the same bars, after the first fit window.
        bt::BuyAndHold hold;
        bt::SmaCross sma(50, 200);
        bt::Momentum momentum(126);

        std::printf("%zu bars compared, %s to %s\n", bars.size() - train,
                    bars[train].date.c_str(), bars.back().date.c_str());
        std::printf("buy %.1f bps, sell %.1f bps, slippage %.1f bps, risk-free %.1f%%\n\n",
                    costs.buy_bps, costs.sell_bps, costs.slippage_bps,
                    100 * costs.annual_rf);
        std::printf("%-18s %10s %8s %8s %7s %8s %9s %7s\n", "strategy", "return", "CAGR", "vol",
                    "Sharpe", "maxDD", "invested", "trades");
        print_row("buy-and-hold", bt::run_backtest(bars, hold, costs, train), costs.annual_rf);
        print_row("sma 50/200", bt::run_backtest(bars, sma, costs, train), costs.annual_rf);
        print_row("momentum 126", bt::run_backtest(bars, momentum, costs, train), costs.annual_rf);
        print_row("walk-forward sma", bt::run_backtest(bars, walk, costs, train), costs.annual_rf);

        if (show_folds) {
            std::printf("\nfitted on    fast  slow  in-sample Sharpe\n");
            for (const bt::Fold& fold : walk.folds()) {
                std::printf("%s %5d %5d %9.2f\n", fold.fitted_on.c_str(), fold.params.fast,
                            fold.params.slow, fold.train_sharpe);
            }
        }
    } catch (const std::exception& error) {
        std::fprintf(stderr, "error: %s\n", error.what());
        return 1;
    }
    return 0;
}
