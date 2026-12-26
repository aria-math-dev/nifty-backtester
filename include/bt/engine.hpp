#pragma once
#include <cstddef>
#include <string>
#include <vector>

#include "bt/strategy.hpp"

namespace bt {

// today's tax rates, used for all years
struct Tax {
    bool on = false;
    double short_rate = 0.208;
    double long_rate = 0.13;
    double long_exempt = 125000;
    double capital = 100000;
};

struct Costs {
    double buy_bps = 10;  // 1 bps = 0.01%, placeholder values
    double sell_bps = 10;
    double slippage_bps = 5;
    double annual_rf = 0;
    double dividend_yield = 0;
    Tax tax{};
};

struct Trade {
    std::string date;
    bool is_buy = false;
    double price = 0;
    double units = 0;
    double cost = 0;
};

struct Result {
    std::string start_date;
    std::vector<std::string> dates;
    std::vector<double> equity;
    std::vector<Trade> trades;
    double invested_sum = 0;
    double traded_sum = 0;
    double tax_paid = 0;
    bool next_invested = false;
};

// trade_from: earlier bars only warm up the rule
Result run_backtest(const std::vector<Bar>& bars, Strategy& strategy, const Costs& costs,
                    std::size_t trade_from = 0);

// weights[i]: share of money to hold during bar i, decided at the close before it
Result run_weighted(const std::vector<Bar>& bars, const std::vector<double>& weights,
                    const Costs& costs, std::size_t trade_from = 0, double band = 0.05);

// target / recent yearly volatility, never above 1. One extra entry for the next session.
std::vector<double> volatility_weights(const std::vector<Bar>& bars, double target,
                                       std::size_t window = 20);

Result run_fixed_mix(const std::vector<Bar>& bars, double weight, const Costs& costs,
                     std::size_t trade_from = 0, double band = 0.05);

std::vector<double> daily_returns(const Result& result);

std::vector<double> excess_returns(const Result& result, double annual_rf);

struct Metrics {
    double total_return = 0, cagr = 0, volatility = 0, sharpe = 0;
    double sharpe_error = 0;
    double max_drawdown = 0, exposure = 0;
    double years = 0, periods_per_year = 0;
    std::size_t trades = 0;
    double sortino = 0, calmar = 0;
    double var95 = 0, cvar95 = 0;
    double turnover = 0;
    int longest_drawdown_days = 0;
};

Metrics compute_metrics(const Result& result, double annual_rf = 0.0);

struct Relative {
    double beta = 0;
    double alpha = 0;
};

Relative compare(const Result& result, const Result& benchmark, double annual_rf = 0.0);

}  // namespace bt
