#include "bt/engine.hpp"

#include <algorithm>
#include <cmath>
#include <deque>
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

// What is left of one purchase. Sales use up the oldest first, as Indian tax rules do.
struct Lot {
    double units;
    double paid;
    int day;
};

// The only place cash and units change hands.
struct Account {
    const Costs& costs;
    TaxBook book;
    double cash = 1.0;
    double units = 0.0;
    std::deque<Lot> lots{};

    double sell_price(const Bar& bar) const {
        return bar.open * (1 - costs.slippage_bps / 10000.0);
    }

    Trade buy(double wanted, const Bar& bar) {
        const double price = bar.open * (1 + costs.slippage_bps / 10000.0);
        const double rate = costs.buy_bps / 10000.0;
        const double affordable = std::max(cash, 0.0) / (price * (1 + rate));
        double bought = wanted;
        double paid = wanted * price * (1 + rate);
        if (wanted >= affordable) {  // no borrowing
            bought = affordable;
            paid = cash;
        }
        if (bought <= 0) return {};
        cash -= paid;
        units += bought;
        lots.push_back({bought, paid, day_number(bar.date)});
        return {bar.date, true, price, bought, bought * price * rate};
    }

    Trade sell(double wanted, const Bar& bar) {
        const double price = sell_price(bar);
        const double rate = costs.sell_bps / 10000.0;
        const bool everything = wanted >= units * (1 - 1e-12);
        double sold = wanted;
        if (everything) sold = units;
        const double cost = sold * price * rate;
        cash += sold * price - cost;
        book_sale(sold, price * (1 - rate), day_number(bar.date));
        units -= sold;
        if (everything) {
            units = 0;
            lots.clear();
        }
        return {bar.date, false, price, sold, cost};
    }

    void book_sale(double sold, double net_price, int day) {
        while (sold > 0 && !lots.empty()) {
            Lot& lot = lots.front();
            const double taken = std::min(sold, lot.units);
            const double paid = lot.paid * (taken / lot.units);
            book.add(taken * net_price - paid, day - lot.day > 365);
            lot.units -= taken;
            lot.paid -= paid;
            sold -= taken;
            if (lot.units <= 0) lots.pop_front();
        }
    }

    // reinvested dividends add units to every lot
    void grow(double factor) {
        units *= factor;
        for (Lot& lot : lots) lot.units *= factor;
    }

    // the tax bill comes out of cash first, then out of a sale
    Trade pay(double due, const Bar& bar) {
        Trade trade;
        const double shortfall = due - cash;
        if (shortfall > 0 && units > 0) {
            trade = sell(shortfall / (sell_price(bar) * (1 - costs.sell_bps / 10000.0)), bar);
        }
        cash -= due;
        return trade;
    }

    // at the end, what is still held is taxed as if sold at the last close
    double final_tax(const Bar& last) {
        for (const Lot& lot : lots) {
            book.add(lot.units * last.close - lot.paid, day_number(last.date) - lot.day > 365);
        }
        return book.close_year();
    }
};

void record(Result& result, const Trade& trade, double value_before) {
    if (trade.units <= 0) return;
    result.traded_sum += trade.units * trade.price / value_before;
    result.trades.push_back(trade);
}

}  // namespace

Result run_backtest(const std::vector<Bar>& bars, Strategy& strategy, const Costs& costs,
                    std::size_t trade_from, double band) {
    Result result;
    result.start_date = start_date(bars, trade_from);
    Account account{costs, TaxBook{costs.tax}};
    double want = 0;
    int year = 0;

    for (std::size_t i = 0; i < bars.size(); ++i) {
        const Bar& bar = bars[i];
        if (i >= trade_from) {
            if (i > 0) {
                account.cash *= growth(costs.annual_rf, bars[i - 1].date, bar.date);
                account.grow(growth(costs.dividend_yield, bars[i - 1].date, bar.date));
            }
            if (costs.tax.on) {
                const int now = financial_year(bar.date);
                if (year != 0 && now != year) {
                    const double due = account.book.close_year();
                    const double cash = account.cash, units = account.units;
                    const Trade trade = account.pay(due, bar);
                    record(result, trade, cash + units * trade.price);
                    result.tax_paid += due;
                }
                year = now;
            }

            const double value = account.cash + account.units * bar.open;
            const double held = account.units * bar.open / value;
            const bool from_nothing = account.units == 0 && want > 0;
            const bool to_nothing = account.units > 0 && want == 0;
            if (from_nothing || to_nothing || std::fabs(held - want) > band) {
                double change = want * value / bar.open - account.units;
                if (to_nothing) change = -account.units;
                const double cash = account.cash, units = account.units;
                Trade trade;
                if (change > 0) trade = account.buy(change, bar);
                if (change < 0) trade = account.sell(-change, bar);
                record(result, trade, cash + units * trade.price);
            }

            const double equity = account.cash + account.units * bar.close;
            result.dates.push_back(bar.date);
            result.equity.push_back(equity);
            result.invested_sum += account.units * bar.close / equity;
        }
        // decide at today's close, trade at tomorrow's open
        want = strategy.on_bar(bar);
        if (!(want >= 0 && want <= 1)) throw std::invalid_argument("a rule must ask for 0 to 1");
    }
    result.next_share = want;
    if (costs.tax.on && !result.equity.empty()) {
        const double due = account.final_tax(bars.back());
        result.equity.back() -= due;
        result.tax_paid += due;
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
