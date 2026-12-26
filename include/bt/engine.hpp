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
};

struct Trade {
    std::string date;
    bool is_buy = false;
    double price = 0;  // fill price, including slippage
    double units = 0;
    double cost = 0;
};

struct Result {
    std::vector<double> equity;  // value at each traded bar's close, starting capital = 1
    std::vector<Trade> trades;
    std::size_t bars_invested = 0;
};

// Long-or-cash backtest. Bars before `trade_from` only warm up the strategy.
// A signal made at one bar's close is filled at the next bar's open.
// An open position at the end is valued at the last close, not sold.
Result run_backtest(const std::vector<Bar>& bars, Strategy& strategy, const Costs& costs,
                    std::size_t trade_from = 0);

struct Metrics {
    double total_return = 0, cagr = 0, volatility = 0, sharpe = 0;
    double max_drawdown = 0, exposure = 0;
    std::size_t trades = 0;
};

// Annualises with 252 trading days. `annual_rf` is the risk-free rate, e.g. 0.065.
Metrics compute_metrics(const Result& result, double annual_rf = 0.0);

}  // namespace bt
