#include "bt/engine.hpp"

#include <algorithm>
#include <cmath>
#include <stdexcept>

#include "bt/stats.hpp"

namespace bt {
namespace {

constexpr double kDaysPerYear = 365.25;

double growth(double annual_rate, const std::string& from, const std::string& to) {
    if (annual_rate == 0) return 1.0;
    return std::pow(1 + annual_rate, (day_number(to) - day_number(from)) / kDaysPerYear);
}

int financial_year(const std::string& date) {
    const int year = std::stoi(date.substr(0, 4));
    const int month = std::stoi(date.substr(5, 2));
    if (month >= 4) return year;
    return year - 1;
}

// losses carry forward forever here, the real limit is 8 years
struct TaxBook {
    Tax tax;
    double short_gain = 0, long_gain = 0, short_loss = 0, long_loss = 0;

    void add(double gain, bool long_term) {
        if (long_term) {
            long_gain += gain;
        } else {
            short_gain += gain;
        }
    }

    double close_year() {
        double s = short_gain - short_loss;
        double l = long_gain - long_loss;
        // short term loss can cancel long term gain, not the other way
        if (s < 0 && l > 0) {
            const double used = std::min(-s, l);
            s += used;
            l -= used;
        }
        short_loss = std::max(0.0, -s);
        long_loss = std::max(0.0, -l);
        short_gain = long_gain = 0;
        return tax.short_rate * std::max(0.0, s) +
               tax.long_rate * std::max(0.0, l - tax.long_exempt / tax.capital);
    }
};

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
    double units = 0.0;
    bool want_invested = false;
    TaxBook book{costs.tax};
    double basis = 0;
    int bought_on = 0, year = 0;

    for (std::size_t i = 0; i < bars.size(); ++i) {
        const Bar& bar = bars[i];
        if (i >= trade_from) {
            if (i > 0) {
                cash *= growth(costs.annual_rf, bars[i - 1].date, bar.date);
                units *= growth(costs.dividend_yield, bars[i - 1].date, bar.date);
            }
            if (costs.tax.on) {
                const int now = financial_year(bar.date);
                if (year != 0 && now != year) {
                    const double due = book.close_year();
                    if (units > 0.0) {
                        const double sold = due / bar.open;
                        basis *= 1 - sold / units;
                        units -= sold;
                    } else {
                        cash -= due;
                    }
                    result.tax_paid += due;
                }
                year = now;
            }
            if (want_invested && units == 0.0) {
                const double price = bar.open * (1 + slip);
                units = cash / (price * (1 + buy_rate));
                basis = cash;
                bought_on = day_number(bar.date);
                result.traded_sum += units * price / cash;
                result.trades.push_back({bar.date, true, price, units, units * price * buy_rate});
                cash = 0.0;
            } else if (!want_invested && units > 0.0) {
                const double price = bar.open * (1 - slip);
                const double cost = units * price * sell_rate;
                result.traded_sum += units * price / (cash + units * price);
                cash += units * price - cost;
                book.add(units * price - cost - basis, day_number(bar.date) - bought_on > 365);
                result.trades.push_back({bar.date, false, price, units, cost});
                units = 0.0;
            }
            result.dates.push_back(bar.date);
            result.equity.push_back(cash + units * bar.close);
            if (units > 0.0) result.invested_sum += 1;
        }
        // decide at today's close, trade at tomorrow's open
        want_invested = strategy.on_bar(bar);
    }
    result.next_invested = want_invested;
    if (costs.tax.on && !result.equity.empty()) {
        if (units > 0.0) {
            const Bar& last = bars.back();
            book.add(units * last.close - basis, day_number(last.date) - bought_on > 365);
        }
        const double due = book.close_year();
        result.equity.back() -= due;
        result.tax_paid += due;
    }
    return result;
}

std::vector<double> volatility_weights(const std::vector<Bar>& bars, double target,
                                       std::size_t window) {
    if (!(target > 0) || window < 2) throw std::invalid_argument("bad volatility target or window");
    std::vector<double> weights(bars.size() + 1, 0.0);
    std::vector<double> returns;
    for (std::size_t i = 1; i < bars.size(); ++i) {
        returns.push_back(bars[i].close / bars[i - 1].close - 1.0);
        if (returns.size() < window) continue;
        const std::vector<double> recent(returns.end() - window, returns.end());
        const double volatility = standard_deviation(recent) * std::sqrt(252.0);
        weights[i + 1] = 1.0;
        if (volatility > target) weights[i + 1] = target / volatility;
    }
    return weights;
}

Result run_fixed_mix(const std::vector<Bar>& bars, double weight, const Costs& costs,
                     std::size_t trade_from, double band) {
    const std::vector<double> weights(bars.size() + 1, weight);
    return run_weighted(bars, weights, costs, trade_from, band);
}

Result run_weighted(const std::vector<Bar>& bars, const std::vector<double>& weights,
                    const Costs& costs, std::size_t trade_from, double band) {
    if (weights.size() < bars.size()) throw std::invalid_argument("need a weight for every bar");
    for (double weight : weights) {
        if (!(weight >= 0 && weight <= 1)) throw std::invalid_argument("weight must be 0 to 1");
    }
    const double buy_rate = costs.buy_bps / 10000.0;
    const double sell_rate = costs.sell_bps / 10000.0;
    const double slip = costs.slippage_bps / 10000.0;

    Result result;
    result.start_date = start_date(bars, trade_from);
    result.next_invested = weights.back() > 0;
    double cash = 1.0;
    double units = 0.0;

    for (std::size_t i = trade_from; i < bars.size(); ++i) {
        const Bar& bar = bars[i];
        if (i > 0) {
            cash *= growth(costs.annual_rf, bars[i - 1].date, bar.date);
            units *= growth(costs.dividend_yield, bars[i - 1].date, bar.date);
        }
        const double weight = weights[i];
        const double value = cash + units * bar.open;
        if (units == 0.0 || weight == 0.0 || std::fabs(units * bar.open / value - weight) > band) {
            double change = weight * value / bar.open - units;
            const bool is_buy = change > 0;
            double price = bar.open * (1 - slip);
            double rate = sell_rate;
            if (is_buy) {
                price = bar.open * (1 + slip);
                rate = buy_rate;
                change = std::min(change, std::max(cash, 0.0) / (price * (1 + rate)));  // no borrowing
            }
            if (change != 0.0) {
                const double cost = std::fabs(change) * price * rate;
                result.traded_sum += std::fabs(change) * price / value;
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
        std::string before = result.start_date;
        if (i > 0) before = result.dates[i - 1];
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

    double mean = 0, downside = 0;
    for (double x : excess_returns(result, annual_rf)) {
        mean += x;
        if (x < 0) downside += x * x;
    }
    mean /= static_cast<double>(n);
    downside = std::sqrt(downside / static_cast<double>(n));
    if (downside > 1e-12) {
        metrics.sortino = mean / downside * std::sqrt(metrics.periods_per_year);
    }
    if (metrics.max_drawdown > 1e-12) metrics.calmar = metrics.cagr / metrics.max_drawdown;

    std::vector<double> sorted = daily_returns(result);
    std::sort(sorted.begin(), sorted.end());
    const std::size_t tail = std::max<std::size_t>(1, n * 5 / 100);
    metrics.var95 = -sorted[tail - 1];
    for (std::size_t i = 0; i < tail; ++i) metrics.cvar95 -= sorted[i] / static_cast<double>(tail);

    metrics.turnover = result.traded_sum / metrics.years;

    double high = 1.0;
    int high_day = day_number(result.start_date);
    bool under = false;
    for (std::size_t i = 0; i < n; ++i) {
        const int day = day_number(result.dates[i]);
        const bool recovered = result.equity[i] >= high;
        if (!recovered || under) {
            metrics.longest_drawdown_days =
                std::max(metrics.longest_drawdown_days, day - high_day);
        }
        under = !recovered;
        if (recovered) {
            high = result.equity[i];
            high_day = day;
        }
    }
    return metrics;
}

Relative compare(const Result& result, const Result& benchmark, double annual_rf) {
    const std::vector<double> x = excess_returns(result, annual_rf);
    const std::vector<double> b = excess_returns(benchmark, annual_rf);
    if (x.size() != b.size()) throw std::invalid_argument("compare needs the same bars");
    Relative relative;
    if (x.size() < 2) return relative;
    const double n = static_cast<double>(x.size());
    double mean_x = 0, mean_b = 0, covariance = 0, variance = 0;
    for (std::size_t i = 0; i < x.size(); ++i) {
        mean_x += x[i] / n;
        mean_b += b[i] / n;
    }
    for (std::size_t i = 0; i < x.size(); ++i) {
        covariance += (x[i] - mean_x) * (b[i] - mean_b);
        variance += (b[i] - mean_b) * (b[i] - mean_b);
    }
    if (variance <= 1e-18) return relative;
    relative.beta = covariance / variance;
    relative.alpha = (mean_x - relative.beta * mean_b) *
                     compute_metrics(result, annual_rf).periods_per_year;
    return relative;
}

}  // namespace bt
