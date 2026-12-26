#include "bt/report.hpp"

#include <cmath>
#include <cstdio>
#include <fstream>
#include <stdexcept>
#include <string>

#include "bt/figures.hpp"
#include "bt/stats.hpp"

namespace bt {
namespace {

void print_header(const std::vector<Bar>& bars, const Options& options, const Run& benchmark) {
    const Costs& costs = options.costs;
    const std::size_t from = options.from;
    std::printf("data: %zu bars, %s to %s\n", bars.size(), bars.front().date.c_str(),
                bars.back().date.c_str());
    std::printf("%zu bars compared, %s to %s (%.1f years)\n", bars.size() - from,
                bars[from].date.c_str(), bars.back().date.c_str(),
                compute_metrics(benchmark.result, costs.annual_rf).years);
    std::printf("buy %.1f bps, sell %.1f bps, slippage %.1f bps, risk-free %.1f%%, "
                "dividend yield %.1f%%\n\n",
                costs.buy_bps, costs.sell_bps, costs.slippage_bps, 100 * costs.annual_rf,
                100 * costs.dividend_yield);
}

void print_returns(const std::vector<Run>& runs, double rf) {
    std::printf("%-18s %9s %7s %7s %7s %6s %7s %9s %7s\n", "strategy", "return", "CAGR", "vol",
                "Sharpe", "+/-", "maxDD", "invested", "trades");
    for (const Run& run : runs) {
        const Metrics m = compute_metrics(run.result, rf);
        std::printf("%-18s %8.1f%% %6.1f%% %6.1f%% %7.2f %6.2f %6.1f%% %8.0f%% %7zu\n",
                    run.name.c_str(), 100 * m.total_return, 100 * m.cagr, 100 * m.volatility,
                    m.sharpe, m.sharpe_error, 100 * m.max_drawdown, 100 * m.exposure, m.trades);
    }
}

void print_risk(const std::vector<Run>& runs, double rf) {
    std::printf("\n%-18s %7s %7s %10s %9s %6s %6s %6s %8s %9s\n", "risk", "Sortino", "Calmar",
                "underwater", "worst day", "VaR95", "CVaR95", "skew", "kurtosis", "turnover");
    for (const Run& run : runs) {
        const Metrics m = compute_metrics(run.result, rf);
        std::printf("%-18s %7.2f %7.2f %8d d %8.1f%% %5.1f%% %5.1f%% %6.2f %8.1f %7.1fx/y\n",
                    run.name.c_str(), m.sortino, m.calmar, m.longest_drawdown_days,
                    100 * m.worst_day, 100 * m.var95, 100 * m.cvar95, m.skew, m.excess_kurtosis,
                    m.turnover);
    }
    std::printf("\n%-18s %5s %7s %14s %11s\n", "against holding", "beta", "alpha",
                "tracking error", "info ratio");
    for (const Run& run : runs) {
        const Relative r = compare(run.result, runs.front().result, rf);
        std::printf("%-18s %5.2f %+6.1f%% %13.1f%% %11.2f\n", run.name.c_str(), r.beta,
                    100 * r.alpha, 100 * r.tracking_error, r.information_ratio);
    }
}

void print_tax(const std::vector<Run>& runs, double capital) {
    std::printf("\ncapital gains tax paid, per rupee started with (%.0f rupees):\n", capital);
    for (const Run& run : runs) {
        std::printf("%-18s %6.2f\n", run.name.c_str(), run.result.tax_paid);
    }
}

void print_sharpe_gaps(const std::vector<Run>& runs, double rf) {
    std::printf("\nSharpe minus buy-and-hold, 95%% interval (block bootstrap):\n");
    const Metrics base = compute_metrics(runs.front().result, rf);
    const std::vector<double> base_excess = excess_returns(runs.front().result, rf);
    for (std::size_t i = 1; i < runs.size(); ++i) {
        const Metrics m = compute_metrics(runs[i].result, rf);
        const Interval gap = sharpe_difference(excess_returns(runs[i].result, rf), base_excess,
                                               base.periods_per_year);
        std::printf("%-18s %+6.2f   [%+.2f, %+.2f]\n", runs[i].name.c_str(), m.sharpe - base.sharpe,
                    gap.low, gap.high);
    }
}

void print_fit_gap(const std::vector<Run>& runs, const WalkForwardSma& walk, double rf) {
    for (const Run& run : runs) {
        if (run.key != "walk_forward") continue;
        double fitted = 0;
        for (const Fold& fold : walk.folds()) fitted += fold.train_sharpe;
        fitted /= static_cast<double>(walk.folds().size());
        std::printf("\nwalk-forward Sharpe: %.2f average on fitted data, %.2f on unseen data\n",
                    fitted, compute_metrics(run.result, rf).sharpe);
    }
}

void print_folds(const WalkForwardSma& walk) {
    std::printf("\nfitted on    fast  slow  in-sample Sharpe\n");
    for (const Fold& fold : walk.folds()) {
        std::printf("%s %5d %5d %9.2f\n", fold.fitted_on.c_str(), fold.params.fast,
                    fold.params.slow, fold.train_sharpe);
    }
}

void print_data_warnings(const std::vector<Bar>& bars) {
    std::size_t odd = 0, gaps = 0, jumps = 0;
    std::string gap_dates, jump_dates;
    for (std::size_t i = 0; i < bars.size(); ++i) {
        const Bar& bar = bars[i];
        if (bar.open > bar.high || bar.open < bar.low || bar.close > bar.high ||
            bar.close < bar.low) {
            ++odd;
        }
        if (i == 0) continue;
        if (bar.day - bars[i - 1].day > 7) {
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

void print_grid(const std::vector<Bar>& bars, const std::vector<SmaParams>& grid,
                const Costs& costs, std::size_t from) {
    std::printf("\nevery SMA pair over the scored days (hindsight, not a forecast):\n");
    std::printf("%6s %6s %8s %7s\n", "fast", "slow", "Sharpe", "maxDD");
    std::vector<double> sharpes, best_excess;
    double best = 0, periods = 0;
    SmaParams winner;
    for (const SmaParams& p : grid) {
        SmaCross sma(p.fast, p.slow);
        const Result result = run_backtest(bars, sma, costs, from);
        const Metrics m = compute_metrics(result, costs.annual_rf);
        std::printf("%6d %6d %8.2f %6.1f%%\n", p.fast, p.slow, m.sharpe, 100 * m.max_drawdown);
        if (sharpes.empty() || m.sharpe > best) {
            best = m.sharpe;
            winner = p;
            periods = m.periods_per_year;
            best_excess = excess_returns(result, costs.annual_rf);
        }
        sharpes.push_back(m.sharpe);
    }
    const double luck = expected_max_sharpe(sharpes);
    std::printf("best of %zu: %d/%d with Sharpe %.2f. Luck alone would give about %.2f.\n"
                "chance the best pair really beats that: %.0f%% (deflated Sharpe, approximate)\n",
                grid.size(), winner.fast, winner.slow, best, luck,
                100 * probabilistic_sharpe(best_excess, periods, luck));
}

void print_sizing(const std::vector<Bar>& bars, const Costs& costs, std::size_t from) {
    BuyAndHold hold, hold_inner;
    SmaCross sma(50, 200), sma_inner(50, 200);
    VolatilitySized hold_sized(hold_inner, 0.10), sma_sized(sma_inner, 0.10);
    Strategy* rules[] = {&hold, &hold_sized, &sma, &sma_sized};
    const char* names[] = {"Buy and hold", "  sized", "SMA 50/200", "  sized"};

    std::printf("\nsizing to 10%% volatility (20 day estimate, no borrowing):\n");
    std::printf("%-18s %7s %7s %7s %7s %9s %9s  %s\n", "strategy", "CAGR", "vol", "Sharpe",
                "maxDD", "invested", "turnover", "Sharpe change from sizing, 95%");
    std::vector<double> unsized;
    for (int k = 0; k < 4; ++k) {
        const Result result = run_backtest(bars, *rules[k], costs, from);
        const Metrics m = compute_metrics(result, costs.annual_rf);
        std::printf("%-18s %6.1f%% %6.1f%% %7.2f %6.1f%% %8.0f%% %7.1fx/y", names[k], 100 * m.cagr,
                    100 * m.volatility, m.sharpe, 100 * m.max_drawdown, 100 * m.exposure,
                    m.turnover);
        const std::vector<double> excess = excess_returns(result, costs.annual_rf);
        if (k % 2 == 0) {
            unsized = excess;
        } else {
            const Interval gap = sharpe_difference(excess, unsized, m.periods_per_year);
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

// one row per scored day, one column per strategy
void write_daily(const std::string& path, const std::vector<std::string>& dates,
                 const std::vector<Run>& runs, const std::vector<std::vector<double>>& columns) {
    std::ofstream file(path);
    file.precision(10);  // the dashboard check compares figures computed from these
    file << "date";
    for (const Run& run : runs) file << ',' << run.key;
    file << '\n';
    for (std::size_t i = 0; i < dates.size(); ++i) {
        file << dates[i];
        for (const std::vector<double>& column : columns) file << ',' << column[i];
        file << '\n';
    }
    if (!file) throw std::runtime_error("cannot write " + path);
}

std::vector<std::vector<double>> values_of(const std::vector<Run>& runs) {
    std::vector<std::vector<double>> columns;
    columns.reserve(runs.size());
    for (const Run& run : runs) columns.push_back(run.result.equity);
    return columns;
}

std::vector<std::vector<double>> falls_of(const std::vector<Run>& runs) {
    std::vector<std::vector<double>> columns;
    for (const Run& run : runs) {
        std::vector<double> value = {1.0};
        value.insert(value.end(), run.result.equity.begin(), run.result.equity.end());
        std::vector<double> fall(value.size());
        largest_fall(value.data(), static_cast<int>(value.size()), fall.data());
        columns.emplace_back(fall.begin() + 1, fall.end());
    }
    return columns;
}

void write_signals(const std::string& path, const std::string& as_of,
                   const std::vector<Run>& runs) {
    std::ofstream file(path);
    file << "as_of,strategy,signal\n";
    for (const Run& run : runs) {
        const double share = run.result.next_share;
        std::string signal = "HOLD " + std::to_string(std::lround(100 * share)) + "%";
        if (share == 0) signal = "OUT";
        if (share == 1) signal = "IN";
        file << as_of << ',' << run.key << ',' << signal << '\n';
    }
    if (!file) throw std::runtime_error("cannot write " + path);
}

void write_summary(const std::string& path, const std::vector<Run>& runs, double rf) {
    std::ofstream file(path);
    file.precision(10);
    file << "strategy,name,kind,shown,total_return,cagr,volatility,sharpe,sortino,calmar,"
            "max_drawdown,trades\n";
    for (const Run& run : runs) {
        const Metrics m = compute_metrics(run.result, rf);
        file << run.key << ',' << run.name << ',' << run.kind << ',' << run.shown << ','
             << m.total_return << ',' << m.cagr << ',' << m.volatility << ',' << m.sharpe << ','
             << m.sortino << ',' << m.calmar << ',' << m.max_drawdown << ',' << m.trades << '\n';
    }
    if (!file) throw std::runtime_error("cannot write " + path);
}

void write_trades(const std::string& path, const std::vector<Run>& runs) {
    std::ofstream file(path);
    file.precision(10);
    file << "strategy,date,side,price\n";
    for (const Run& run : runs) {
        for (const Trade& trade : run.result.trades) {
            file << run.key << ',' << trade.date << ',' << (trade.is_buy ? "buy" : "sell") << ','
                 << trade.price << '\n';
        }
    }
    if (!file) throw std::runtime_error("cannot write " + path);
}

}  // namespace

void print_report(const std::vector<Bar>& bars, const Options& options,
                  const std::vector<Run>& runs, const WalkForwardSma& walk) {
    const double rf = options.costs.annual_rf;
    print_header(bars, options, runs.front());
    print_returns(runs, rf);
    print_risk(runs, rf);
    if (options.costs.tax.on) print_tax(runs, options.costs.tax.capital);
    print_sharpe_gaps(runs, rf);
    print_fit_gap(runs, walk, rf);
    print_data_warnings(bars);
    if (options.grid) print_grid(bars, default_grid(), options.costs, options.from);
    if (options.sizing) print_sizing(bars, options.costs, options.from);
    if (options.years) print_years(runs);
    if (options.folds && !walk.folds().empty()) print_folds(walk);
}

void write_files(const std::vector<Bar>& bars, const Options& options,
                 const std::vector<Run>& runs) {
    const std::vector<std::string>& dates = runs.front().result.dates;
    if (!options.csv.empty()) write_daily(options.csv, dates, runs, values_of(runs));
    if (!options.falls.empty()) write_daily(options.falls, dates, runs, falls_of(runs));
    if (!options.signals.empty()) write_signals(options.signals, bars.back().date, runs);
    if (!options.summary.empty()) write_summary(options.summary, runs, options.costs.annual_rf);
    if (!options.trades.empty()) write_trades(options.trades, runs);
}

}  // namespace bt
