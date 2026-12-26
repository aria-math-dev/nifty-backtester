#include <cmath>
#include <cstdio>
#include <exception>
#include <fstream>
#include <stdexcept>
#include <string>
#include <vector>

#include "bt/stats.hpp"
#include "bt/walk_forward.hpp"

namespace {

const char* kUsage =
    "usage: backtester <data.csv> [options]\n"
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
    "  --tax             Indian capital gains tax (drops the fixed mix)\n"
    "  --sizing          hold less when the index is jumpy (10% volatility target)\n"
    "  --years           return of each strategy by calendar year\n"
    "  --capital N       starting rupees, for the tax-free allowance (default 100000)\n"
    "  --summary FILE    write each strategy's headline numbers to FILE\n"
    "  --csv FILE        write every strategy's daily value to FILE\n"
    "  --signals FILE    write what each strategy does at the next open to FILE\n";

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

struct Run {
    std::string key;
    std::string name;
    bt::Result result;
};

void write_csv(const std::string& path, const std::vector<Run>& runs) {
    std::ofstream file(path);
    file << "date";
    for (const Run& run : runs) file << ',' << run.key;
    file << '\n';
    for (std::size_t i = 0; i < runs.front().result.dates.size(); ++i) {
        file << runs.front().result.dates[i];
        for (const Run& run : runs) file << ',' << run.result.equity[i];
        file << '\n';
    }
    if (!file) throw std::runtime_error("cannot write " + path);
}

void write_signals(const std::string& path, const std::string& as_of,
                   const std::vector<Run>& runs) {
    std::ofstream file(path);
    file << "as_of,strategy,signal\n";
    for (const Run& run : runs) {
        std::string signal = "OUT";
        if (run.result.next_invested) signal = "IN";
        if (run.key == "fixed_mix") {
            const double share = bt::compute_metrics(run.result).exposure;
            signal = "HOLD " + std::to_string(std::lround(100 * share)) + "%";
        }
        file << as_of << ',' << run.key << ',' << signal << '\n';
    }
    if (!file) throw std::runtime_error("cannot write " + path);
}

void write_summary(const std::string& path, const std::vector<Run>& runs, double rf) {
    std::ofstream file(path);
    file << "strategy,cagr,sharpe,max_drawdown,trades\n";
    for (const Run& run : runs) {
        const bt::Metrics m = bt::compute_metrics(run.result, rf);
        file << run.key << ',' << m.cagr << ',' << m.sharpe << ',' << m.max_drawdown << ','
             << m.trades << '\n';
    }
    if (!file) throw std::runtime_error("cannot write " + path);
}

void report_data(const std::vector<bt::Bar>& bars) {
    std::size_t odd = 0, gaps = 0, jumps = 0;
    std::string gap_dates, jump_dates;
    for (std::size_t i = 0; i < bars.size(); ++i) {
        const bt::Bar& bar = bars[i];
        if (bar.open > bar.high || bar.open < bar.low || bar.close > bar.high ||
            bar.close < bar.low) {
            ++odd;
        }
        if (i == 0) continue;
        if (bt::day_number(bar.date) - bt::day_number(bars[i - 1].date) > 7) {
            if (++gaps <= 5) gap_dates += " " + bar.date;
        }
        if (std::fabs(bar.close / bars[i - 1].close - 1) > 0.10) {
            if (++jumps <= 5) jump_dates += " " + bar.date;
        }
    }
    if (odd) std::printf("data warning: %zu rows have an open or close outside high-low\n", odd);
    if (gaps) {
        std::printf("data warning: %zu gaps over a week, ending%s\n", gaps, gap_dates.c_str());
    }
    if (jumps) {
        std::printf("data warning: %zu closes moved over 10%%, check they are real:%s\n", jumps,
                    jump_dates.c_str());
    }
}

void print_grid(const std::vector<bt::Bar>& bars, const std::vector<bt::SmaParams>& grid,
                const bt::Costs& costs, std::size_t from) {
    std::printf("\nevery SMA pair over the scored days (hindsight, not a forecast):\n");
    std::printf("%6s %6s %8s %7s\n", "fast", "slow", "Sharpe", "maxDD");
    std::vector<double> sharpes, best_excess;
    double best = 0, periods = 0;
    bt::SmaParams winner;
    for (const bt::SmaParams& p : grid) {
        bt::SmaCross sma(p.fast, p.slow);
        const bt::Result result = bt::run_backtest(bars, sma, costs, from);
        const bt::Metrics m = bt::compute_metrics(result, costs.annual_rf);
        std::printf("%6d %6d %8.2f %6.1f%%\n", p.fast, p.slow, m.sharpe, 100 * m.max_drawdown);
        if (sharpes.empty() || m.sharpe > best) {
            best = m.sharpe;
            winner = p;
            periods = m.periods_per_year;
            best_excess = bt::excess_returns(result, costs.annual_rf);
        }
        sharpes.push_back(m.sharpe);
    }
    const double luck = bt::expected_max_sharpe(sharpes);
    std::printf("best of %zu: %d/%d with Sharpe %.2f. Luck alone would give about %.2f.\n"
                "chance the best pair really beats that: %.0f%% (deflated Sharpe, approximate)\n",
                grid.size(), winner.fast, winner.slow, best, luck,
                100 * bt::probabilistic_sharpe(best_excess, periods, luck));
}

void print_sizing(const std::vector<bt::Bar>& bars, const bt::Costs& costs, std::size_t from) {
    const std::vector<double> sized = bt::volatility_weights(bars, 0.10);
    const std::vector<double> full(bars.size() + 1, 1.0);
    std::vector<double> trend(bars.size() + 1, 0.0);
    std::vector<double> trend_sized = trend;
    bt::SmaCross sma(50, 200);
    for (std::size_t i = 0; i < bars.size(); ++i) {
        if (sma.on_bar(bars[i])) {
            trend[i + 1] = 1.0;
            trend_sized[i + 1] = sized[i + 1];
        }
    }

    std::printf("\nsizing to 10%% volatility (20 day estimate, no borrowing, no tax):\n");
    std::printf("%-18s %7s %7s %7s %7s %9s %9s  %s\n", "strategy", "CAGR", "vol", "Sharpe",
                "maxDD", "invested", "turnover", "Sharpe change from sizing, 95%");
    const char* names[] = {"buy-and-hold", "  sized", "sma 50/200", "  sized"};
    const std::vector<double>* weights[] = {&full, &sized, &trend, &trend_sized};
    std::vector<double> unsized;
    for (int k = 0; k < 4; ++k) {
        const bt::Result result = bt::run_weighted(bars, *weights[k], costs, from);
        const bt::Metrics m = bt::compute_metrics(result, costs.annual_rf);
        std::printf("%-18s %6.1f%% %6.1f%% %7.2f %6.1f%% %8.0f%% %7.1fx/y", names[k], 100 * m.cagr,
                    100 * m.volatility, m.sharpe, 100 * m.max_drawdown, 100 * m.exposure,
                    m.turnover);
        const std::vector<double> excess = bt::excess_returns(result, costs.annual_rf);
        if (k % 2 == 0) {
            unsized = excess;
        } else {
            const bt::Interval gap = bt::sharpe_difference(excess, unsized, m.periods_per_year);
            std::printf("  [%+.2f, %+.2f]", gap.low, gap.high);
        }
        std::printf("\n");
    }
}

void print_years(const std::vector<Run>& runs) {
    std::printf("\nreturn by calendar year (first and last are part years):\n%-6s", "year");
    for (const Run& run : runs) std::printf(" %17s", run.name.c_str());
    std::printf("\n");
    const std::vector<std::string>& dates = runs.front().result.dates;
    std::vector<double> start(runs.size(), 1.0);
    for (std::size_t i = 0; i < dates.size(); ++i) {
        const std::string year = dates[i].substr(0, 4);
        if (i + 1 < dates.size() && dates[i + 1].substr(0, 4) == year) continue;
        std::printf("%-6s", year.c_str());
        for (std::size_t r = 0; r < runs.size(); ++r) {
            std::printf(" %16.1f%%", 100 * (runs[r].result.equity[i] / start[r] - 1));
            start[r] = runs[r].result.equity[i];
        }
        std::printf("\n");
    }
}

}  // namespace

int main(int argc, char** argv) {
    if (argc < 2) {
        std::fputs(kUsage, stderr);
        return 2;
    }
    try {
        bt::Costs costs;
        std::size_t train = 504, refit = 126, from = 0;
        bool show_folds = false, show_grid = false, show_sizing = false, show_years = false;
        std::string csv_path, signals_path, summary_path;

        for (int i = 2; i < argc; ++i) {
            const std::string flag = argv[i];
            if (flag == "--folds") {
                show_folds = true;
                continue;
            }
            if (flag == "--grid") {
                show_grid = true;
                continue;
            }
            if (flag == "--sizing") {
                show_sizing = true;
                continue;
            }
            if (flag == "--years") {
                show_years = true;
                continue;
            }
            if (flag == "--tax") {
                costs.tax.on = true;
                continue;
            }
            if (i + 1 >= argc) throw std::invalid_argument("missing value for " + flag);
            const std::string text = argv[++i];
            if (flag == "--buy-bps") costs.buy_bps = to_number(flag, text, 10000);
            else if (flag == "--sell-bps") costs.sell_bps = to_number(flag, text, 10000);
            else if (flag == "--slippage-bps") costs.slippage_bps = to_number(flag, text, 10000);
            else if (flag == "--rf") costs.annual_rf = to_number(flag, text, 1);
            else if (flag == "--div-yield") costs.dividend_yield = to_number(flag, text, 1);
            else if (flag == "--from") from = to_count(flag, text);
            else if (flag == "--train") train = to_count(flag, text);
            else if (flag == "--refit") refit = to_count(flag, text);
            else if (flag == "--csv") csv_path = text;
            else if (flag == "--signals") signals_path = text;
            else if (flag == "--summary") summary_path = text;
            else if (flag == "--capital") {
                costs.tax.capital = to_number(flag, text, 1e12);
                if (costs.tax.capital <= 0) throw std::invalid_argument("--capital must be above 0");
            }
            else throw std::invalid_argument("unknown option " + flag);
        }

        if (show_sizing && costs.tax.on) {
            throw std::invalid_argument("--sizing does not work with --tax yet");
        }

        const std::vector<bt::Bar> bars = bt::load_csv(argv[1]);

        std::vector<bt::SmaParams> grid;
        for (int fast : {5, 10, 20, 50}) {
            for (int slow : {50, 100, 150, 200}) {
                if (fast < slow) grid.push_back({fast, slow});
            }
        }
        bt::WalkForwardSma walk(train, refit, grid, costs);

        constexpr std::size_t kLongestFixedWarmup = 200;
        if (from == 0) from = train;
        const bool with_walk = from >= train;
        if (!with_walk && from < kLongestFixedWarmup) {
            throw std::invalid_argument("--from must be at least 200 so the averages are ready");
        }
        if (!with_walk && !csv_path.empty()) {
            throw std::invalid_argument("--csv needs --from at or after --train");
        }
        if (bars.size() <= from + 1) throw std::runtime_error("need more bars than --from");

        bt::BuyAndHold hold;
        bt::SmaCross sma(50, 200);
        bt::Momentum momentum(126);

        std::vector<Run> runs;
        runs.push_back({"buy_and_hold", "buy-and-hold", bt::run_backtest(bars, hold, costs, from)});
        runs.push_back({"sma_50_200", "sma 50/200", bt::run_backtest(bars, sma, costs, from)});
        runs.push_back({"momentum_126", "momentum 126", bt::run_backtest(bars, momentum, costs, from)});

        if (with_walk) {
            runs.push_back({"walk_forward", "walk-forward sma", bt::run_backtest(bars, walk, costs, from)});
            if (!costs.tax.on) {
                const double share = bt::compute_metrics(runs.back().result).exposure;
                const std::string mix_name =
                    "fixed mix " + std::to_string(std::lround(100 * share)) + "%";
                runs.push_back({"fixed_mix", mix_name,
                                bt::run_fixed_mix(bars, share, costs, from)});
            }
        }

        const bt::Metrics base = bt::compute_metrics(runs.front().result, costs.annual_rf);
        std::printf("data: %zu bars, %s to %s\n", bars.size(), bars.front().date.c_str(),
                    bars.back().date.c_str());
        std::printf("%zu bars compared, %s to %s (%.1f years)\n", bars.size() - from,
                    bars[from].date.c_str(), bars.back().date.c_str(), base.years);
        std::printf("buy %.1f bps, sell %.1f bps, slippage %.1f bps, risk-free %.1f%%, "
                    "dividend yield %.1f%%\n\n",
                    costs.buy_bps, costs.sell_bps, costs.slippage_bps, 100 * costs.annual_rf,
                    100 * costs.dividend_yield);
        std::printf("%-18s %9s %7s %7s %7s %6s %7s %9s %7s\n", "strategy", "return", "CAGR",
                    "vol", "Sharpe", "+/-", "maxDD", "invested", "trades");
        for (const Run& run : runs) {
            const bt::Metrics m = bt::compute_metrics(run.result, costs.annual_rf);
            std::printf("%-18s %8.1f%% %6.1f%% %6.1f%% %7.2f %6.2f %6.1f%% %8.0f%% %7zu\n",
                        run.name.c_str(), 100 * m.total_return, 100 * m.cagr, 100 * m.volatility,
                        m.sharpe, m.sharpe_error, 100 * m.max_drawdown, 100 * m.exposure,
                        m.trades);
        }

        std::printf("\n%-18s %7s %7s %10s %6s %6s %9s %5s %7s\n", "risk", "Sortino", "Calmar",
                    "underwater", "VaR95", "CVaR95", "turnover", "beta", "alpha");
        for (const Run& run : runs) {
            const bt::Metrics m = bt::compute_metrics(run.result, costs.annual_rf);
            const bt::Relative r = bt::compare(run.result, runs.front().result, costs.annual_rf);
            std::printf("%-18s %7.2f %7.2f %8d d %5.1f%% %5.1f%% %7.1fx/y %5.2f %+6.1f%%\n",
                        run.name.c_str(), m.sortino, m.calmar, m.longest_drawdown_days,
                        100 * m.var95, 100 * m.cvar95, m.turnover, r.beta, 100 * r.alpha);
        }
        if (costs.tax.on) {
            std::printf("\ncapital gains tax paid, per rupee started with (%.0f rupees):\n",
                        costs.tax.capital);
            for (const Run& run : runs) {
                std::printf("%-18s %6.2f\n", run.name.c_str(), run.result.tax_paid);
            }
        }

        std::printf("\nSharpe minus buy-and-hold, 95%% interval (block bootstrap):\n");
        const std::vector<double> base_excess =
            bt::excess_returns(runs.front().result, costs.annual_rf);
        for (std::size_t i = 1; i < runs.size(); ++i) {
            const bt::Metrics m = bt::compute_metrics(runs[i].result, costs.annual_rf);
            const bt::Interval gap = bt::sharpe_difference(
                bt::excess_returns(runs[i].result, costs.annual_rf), base_excess,
                base.periods_per_year);
            std::printf("%-18s %+6.2f   [%+.2f, %+.2f]\n", runs[i].name.c_str(),
                        m.sharpe - base.sharpe, gap.low, gap.high);
        }

        if (with_walk) {
            double fitted = 0;
            for (const bt::Fold& fold : walk.folds()) fitted += fold.train_sharpe;
            fitted /= static_cast<double>(walk.folds().size());
            std::printf("\nwalk-forward Sharpe: %.2f average on fitted data, %.2f on unseen data\n",
                        fitted, bt::compute_metrics(runs[3].result, costs.annual_rf).sharpe);
        }

        report_data(bars);
        if (show_grid) print_grid(bars, grid, costs, from);
        if (show_sizing) print_sizing(bars, costs, from);
        if (show_years) print_years(runs);

        if (show_folds && with_walk) {
            std::printf("\nfitted on    fast  slow  in-sample Sharpe\n");
            for (const bt::Fold& fold : walk.folds()) {
                std::printf("%s %5d %5d %9.2f\n", fold.fitted_on.c_str(), fold.params.fast,
                            fold.params.slow, fold.train_sharpe);
            }
        }
        if (!csv_path.empty()) write_csv(csv_path, runs);
        if (!signals_path.empty()) write_signals(signals_path, bars.back().date, runs);
        if (!summary_path.empty()) write_summary(summary_path, runs, costs.annual_rf);
    } catch (const std::exception& error) {
        std::fprintf(stderr, "error: %s\n", error.what());
        return 1;
    }
    return 0;
}
