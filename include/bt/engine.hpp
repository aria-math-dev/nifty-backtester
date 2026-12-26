#pragma once
#include <cstddef>
#include <string>
#include <vector>

#include "bt/strategy.hpp"

namespace bt {

// Charges in basis points (1 bps = 0.01%). The defaults are placeholder
// assumptions, not any broker's actual rate card. Set your own.
struct Costs {
    double buy_bps = 10;
    double sell_bps = 10;
    double slippage_bps = 5;  // fill price moves against you by this much
    double annual_rf = 0;     // idle cash earns this; Sharpe is measured above it
    // Units held grow at this annual rate, as if dividends were reinvested.
    // For price-only data such as an index; it is an assumption, not real payouts.
    double dividend_yield = 0;
};

struct Trade {
    std::string date;
    bool is_buy = false;
    double price = 0;  // fill price, including slippage
    double units = 0;
    double cost = 0;
};

struct Result {
    std::string start_date;          // capital is 1 at this day's close
    std::vector<std::string> dates;  // one per equity value
    std::vector<double> equity;      // value at each traded bar's close
    std::vector<Trade> trades;
    double invested_sum = 0;  // sum over bars of the fraction held in the index
    bool next_invested = false;  // decided at the last close, for the next open
};

// Long-or-cash backtest. Bars before `trade_from` only warm up the strategy.
// A signal made at one bar's close is filled at the next bar's open.
// An open position at the end is valued at the last close, not sold.
Result run_backtest(const std::vector<Bar>& bars, Strategy& strategy, const Costs& costs,
                    std::size_t trade_from = 0);

// Benchmark that keeps `weight` of the account in the index and the rest in cash,
// trading back to `weight` at the open whenever it drifts more than `band` away.
Result run_fixed_mix(const std::vector<Bar>& bars, double weight, const Costs& costs,
                     std::size_t trade_from = 0, double band = 0.05);

// Return of each bar over the one before.
std::vector<double> daily_returns(const Result& result);

// The same returns minus what cash earned over the same calendar days.
std::vector<double> excess_returns(const Result& result, double annual_rf);

struct Metrics {
    double total_return = 0, cagr = 0, volatility = 0, sharpe = 0;
    double sharpe_error = 0;  // approximate standard error of the Sharpe ratio
    double max_drawdown = 0, exposure = 0;
    double years = 0, periods_per_year = 0;
    std::size_t trades = 0;
};

// Annualises by calendar time: years are counted from the dates, not from the
// number of bars. `annual_rf` is the risk-free rate, e.g. 0.065.
Metrics compute_metrics(const Result& result, double annual_rf = 0.0);

}  // namespace bt
