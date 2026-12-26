#include "bt/engine.hpp"

#include <algorithm>
#include <cmath>

namespace bt {

Result run_backtest(const std::vector<Bar>& bars, Strategy& strategy, const Costs& costs,
                    std::size_t trade_from) {
    const double buy_rate = costs.buy_bps / 10000.0;
    const double sell_rate = costs.sell_bps / 10000.0;
    const double slip = costs.slippage_bps / 10000.0;

    Result result;
    double cash = 1.0;
    double units = 0.0;  // fractional units are allowed
    bool want_invested = false;

    for (std::size_t i = 0; i < bars.size(); ++i) {
        const Bar& bar = bars[i];
        if (i >= trade_from) {
            // 1. Fill yesterday's decision at today's open.
            if (want_invested && units == 0.0) {
                const double price = bar.open * (1 + slip);
                units = cash / (price * (1 + buy_rate));
                result.trades.push_back({bar.date, true, price, units, units * price * buy_rate});
                cash = 0.0;
            } else if (!want_invested && units > 0.0) {
                const double price = bar.open * (1 - slip);
                const double cost = units * price * sell_rate;
                cash = units * price - cost;
                result.trades.push_back({bar.date, false, price, units, cost});
                units = 0.0;
            }
            // 2. Idle cash earns interest; value the account at today's close.
            cash *= 1 + costs.annual_rf / 252.0;
            result.equity.push_back(cash + units * bar.close);
            if (units > 0.0) ++result.bars_invested;
        }
        // 3. Only now does the strategy see today's bar and decide for tomorrow.
        want_invested = strategy.on_bar(bar);
    }
    return result;
}

Metrics compute_metrics(const Result& result, double annual_rf) {
    constexpr double kDaysPerYear = 252.0;
    Metrics metrics;
    metrics.trades = result.trades.size();
    const std::size_t n = result.equity.size();
    if (n == 0) return metrics;

    std::vector<double> returns;
    returns.reserve(n);
    double previous = 1.0;
    double peak = 1.0;
    for (double value : result.equity) {
        returns.push_back(value / previous - 1.0);
        previous = value;
        peak = std::max(peak, value);
        metrics.max_drawdown = std::max(metrics.max_drawdown, 1.0 - value / peak);
    }

    const double count = static_cast<double>(n);
    metrics.total_return = result.equity.back() - 1.0;
    metrics.cagr = std::pow(result.equity.back(), kDaysPerYear / count) - 1.0;
    metrics.exposure = static_cast<double>(result.bars_invested) / count;

    if (n < 2) return metrics;
    double mean = 0;
    for (double r : returns) mean += r;
    mean /= count;
    double squares = 0;
    for (double r : returns) squares += (r - mean) * (r - mean);
    const double deviation = std::sqrt(squares / (count - 1));

    metrics.volatility = deviation * std::sqrt(kDaysPerYear);
    if (deviation > 1e-12) {
        metrics.sharpe = (mean - annual_rf / kDaysPerYear) / deviation * std::sqrt(kDaysPerYear);
    }
    return metrics;
}

}  // namespace bt
