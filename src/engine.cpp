#include "bt/engine.hpp"

#include <algorithm>
#include <cmath>
#include <stdexcept>

#include "bt/stats.hpp"

namespace bt {
namespace {

constexpr double kDaysPerYear = 365.25;

// What 1 rupee, or 1 unit, grows to between two dates at an annual rate.
double growth(double annual_rate, const std::string& from, const std::string& to) {
    if (annual_rate == 0) return 1.0;
    return std::pow(1 + annual_rate, (day_number(to) - day_number(from)) / kDaysPerYear);
}

std::string start_date(const std::vector<Bar>& bars, std::size_t trade_from) {
    if (bars.empty()) return "";
    if (trade_from == 0) return bars.front().date;
    return bars[std::min(trade_from, bars.size()) - 1].date;
}

}  // namespace

Result run_backtest(const std::vector<Bar>& bars, Strategy& strategy, const Costs& costs,
                    std::size_t trade_from) {
    const double buy_rate = costs.buy_bps / 10000.0;
    const double sell_rate = costs.sell_bps / 10000.0;
    const double slip = costs.slippage_bps / 10000.0;

    Result result;
    result.start_date = start_date(bars, trade_from);
    double cash = 1.0;
    double units = 0.0;  // fractional units are allowed
    bool want_invested = false;

    for (std::size_t i = 0; i < bars.size(); ++i) {
        const Bar& bar = bars[i];
        if (i >= trade_from) {
            // 1. Since the previous close, cash earns interest and held units earn dividends.
            if (i > 0) {
                cash *= growth(costs.annual_rf, bars[i - 1].date, bar.date);
                units *= growth(costs.dividend_yield, bars[i - 1].date, bar.date);
            }
            // 2. Fill yesterday's decision at today's open.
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
            // 3. Value the account at today's close.
            result.dates.push_back(bar.date);
            result.equity.push_back(cash + units * bar.close);
            if (units > 0.0) result.invested_sum += 1;
        }
        // 4. Only now does the strategy see today's bar and decide for tomorrow.
        want_invested = strategy.on_bar(bar);
    }
    result.next_invested = want_invested;
    return result;
}

Result run_fixed_mix(const std::vector<Bar>& bars, double weight, const Costs& costs,
                     std::size_t trade_from, double band) {
    if (!(weight >= 0 && weight <= 1)) throw std::invalid_argument("weight must be 0 to 1");
    const double buy_rate = costs.buy_bps / 10000.0;
    const double sell_rate = costs.sell_bps / 10000.0;
    const double slip = costs.slippage_bps / 10000.0;

    Result result;
    result.start_date = start_date(bars, trade_from);
    result.next_invested = weight > 0;
    double cash = 1.0;
    double units = 0.0;

    for (std::size_t i = trade_from; i < bars.size(); ++i) {
        const Bar& bar = bars[i];
        if (i > 0) {
            cash *= growth(costs.annual_rf, bars[i - 1].date, bar.date);
            units *= growth(costs.dividend_yield, bars[i - 1].date, bar.date);
        }
        const double value = cash + units * bar.open;
        if (units == 0.0 || std::fabs(units * bar.open / value - weight) > band) {
            const double change = weight * value / bar.open - units;  // + buys, - sells
            if (change != 0.0) {
                const bool is_buy = change > 0;
                const double price = bar.open * (is_buy ? 1 + slip : 1 - slip);
                const double cost = std::fabs(change) * price * (is_buy ? buy_rate : sell_rate);
                cash -= change * price + cost;
                units += change;
                result.trades.push_back({bar.date, is_buy, price, std::fabs(change), cost});
            }
        }
        const double equity = cash + units * bar.close;
        result.dates.push_back(bar.date);
        result.equity.push_back(equity);
        result.invested_sum += units * bar.close / equity;
    }
    return result;
}

std::vector<double> daily_returns(const Result& result) {
    std::vector<double> returns;
    returns.reserve(result.equity.size());
    double previous = 1.0;
    for (double value : result.equity) {
        returns.push_back(value / previous - 1.0);
        previous = value;
    }
    return returns;
}

std::vector<double> excess_returns(const Result& result, double annual_rf) {
    std::vector<double> returns = daily_returns(result);
    if (annual_rf == 0) return returns;
    for (std::size_t i = 0; i < returns.size(); ++i) {
        const std::string& before = i == 0 ? result.start_date : result.dates[i - 1];
        returns[i] -= growth(annual_rf, before, result.dates[i]) - 1.0;
    }
    return returns;
}

Metrics compute_metrics(const Result& result, double annual_rf) {
    Metrics metrics;
    metrics.trades = result.trades.size();
    const std::size_t n = result.equity.size();
    if (n == 0) return metrics;

    double peak = 1.0;
    for (double value : result.equity) {
        peak = std::max(peak, value);
        metrics.max_drawdown = std::max(metrics.max_drawdown, 1.0 - value / peak);
    }
    metrics.total_return = result.equity.back() - 1.0;
    metrics.exposure = result.invested_sum / static_cast<double>(n);

    const int span = day_number(result.dates.back()) - day_number(result.start_date);
    if (span <= 0 || n < 2) return metrics;
    metrics.years = span / kDaysPerYear;
    metrics.periods_per_year = static_cast<double>(n) / metrics.years;
    metrics.cagr = std::pow(result.equity.back(), 1.0 / metrics.years) - 1.0;
    metrics.volatility =
        standard_deviation(daily_returns(result)) * std::sqrt(metrics.periods_per_year);
    metrics.sharpe =
        sharpe_ratio(excess_returns(result, annual_rf), metrics.periods_per_year);
    metrics.sharpe_error = std::sqrt((1 + metrics.sharpe * metrics.sharpe / 2) / metrics.years);
    return metrics;
}

}  // namespace bt
