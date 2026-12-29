#include <algorithm>
#include <cmath>
#include <cstdio>
#include <fstream>
#include <random>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

#include "bt/app.hpp"
#include "bt/figures.hpp"
#include "bt/stats.hpp"

namespace {

int failures = 0;

void check(bool ok, const char* what) {
    if (!ok) {
        std::printf("FAIL: %s\n", what);
        ++failures;
    }
}

bool near(double a, double b) { return std::fabs(a - b) < 1e-9; }

class Scripted : public bt::Strategy {
public:
    explicit Scripted(std::vector<double> plan) : plan_(std::move(plan)) {}
    double on_bar(const bt::Bar&) override {
        if (next_ >= plan_.size()) return 0;
        return plan_[next_++];
    }

private:
    std::vector<double> plan_;
    std::size_t next_ = 0;
};

std::vector<bt::Bar> random_bars(std::size_t count) {
    std::mt19937 rng(7);
    std::uniform_real_distribution<double> move(-0.02, 0.0205);
    std::vector<bt::Bar> bars;
    double price = 100;
    for (std::size_t i = 0; i < count; ++i) {
        const double open = price * (1 + move(rng) / 4);
        price = open * (1 + move(rng));
        char date[32];
        std::snprintf(date, sizeof date, "%04d-%02d-%02d", static_cast<int>(2000 + i / 336),
                      static_cast<int>(1 + i / 28 % 12), static_cast<int>(1 + i % 28));
        bars.push_back({date, open, std::fmax(open, price), std::fmin(open, price), price});
    }
    return bars;
}

const std::vector<bt::Bar> kThree = {
    {"2020-01-01", 100, 106, 99, 105},
    {"2020-01-02", 110, 116, 108, 115},
    {"2020-01-03", 120, 131, 119, 130},
};
const bt::Costs kFree{0, 0, 0};

void fills_at_next_open() {
    bt::BuyAndHold hold;
    const bt::Result r = bt::run_backtest(kThree, hold, kFree);
    check(r.trades.size() == 1 && near(r.trades[0].price, 110), "buys at the second bar's open");
    check(near(r.equity[0], 1) && near(r.equity[1], 115.0 / 110) && near(r.equity[2], 130.0 / 110),
          "marks at each close");
}

void charges_costs_and_slippage() {
    Scripted in_then_out({true, false, false});
    const bt::Result r = bt::run_backtest(kThree, in_then_out, {100, 200, 50});
    const double buy = 110 * 1.005;
    const double units = 1 / (buy * 1.01);
    const double sell = 120 * 0.995;
    check(r.trades.size() == 2 && !r.trades[1].is_buy, "one round trip");
    check(near(r.equity[2], units * sell * 0.98), "round trip pays both sides");
}

void idle_cash_earns_the_risk_free_rate() {
    Scripted never({});
    bt::Costs costs;
    costs.annual_rf = 0.0252;
    const bt::Result r = bt::run_backtest(kThree, never, costs);
    check(near(r.equity[2], std::pow(1.0252, 2 / 365.25)), "two calendar days of interest");
    check(bt::compute_metrics(r, costs.annual_rf).sharpe == 0, "cash alone has zero Sharpe");
}

void held_units_earn_dividends() {
    const bt::Costs paying{0, 0, 0, 0, 0.013};
    const double one_day = std::pow(1.013, 1 / 365.25);
    bt::BuyAndHold hold;
    check(near(bt::run_backtest(kThree, hold, paying).equity.back(), 130 / 110.0 * one_day),
          "units held overnight earn the yield");
    Scripted out({false, false, false});
    check(near(bt::run_backtest(kThree, out, paying).equity.back(), 1), "cash earns no dividends");
}

void reports_the_next_signal() {
    Scripted leaving({true, true, false});
    check(bt::run_backtest(kThree, leaving, kFree).next_share == 0, "says OUT after the last close");
    Scripted entering({false, false, true});
    const bt::Result result = bt::run_backtest(kThree, entering, kFree);
    check(result.next_share == 1 && result.trades.empty(), "says IN before any trade happens");
}

void walk_forward_refits_on_schedule() {
    const std::vector<bt::Bar> bars = random_bars(600);
    bt::WalkForwardSma walk(200, 50, {{5, 20}, {10, 50}, {20, 100}}, {});
    bt::run_backtest(bars, walk, {}, 200);
    check(walk.folds().size() == 9 && walk.folds()[0].fitted_on == bars[199].date,
          "refits on schedule, first fit uses only the first window");
    bool refused = false;
    try {
        bt::WalkForwardSma(100, 50, {{5, 100}}, {});
    } catch (const std::invalid_argument&) {
        refused = true;
    }
    check(refused, "the fit window must be longer than the slowest average");
}

void sma_matches_brute_force() {
    const std::vector<bt::Bar> bars = random_bars(300);
    bt::SmaCross sma(5, 20);
    bool same = true;
    for (std::size_t i = 0; i < bars.size(); ++i) {
        double expected = 0;
        if (i >= 19) {
            double fast = 0, slow = 0;
            for (std::size_t j = i - 4; j <= i; ++j) fast += bars[j].close;
            for (std::size_t j = i - 19; j <= i; ++j) slow += bars[j].close;
            if (fast / 5 > slow / 20) expected = 1;
        }
        same = same && sma.on_bar(bars[i]) == expected;
    }
    check(same, "running sums agree with a direct average");
}

// results written out by hand still need their day numbers
bt::Result with_days(bt::Result r) {
    for (const std::string& date : r.dates) r.days.push_back(bt::day_number(date));
    return r;
}

void metrics_by_hand() {
    bt::Result r;
    r.start_date = "2020-01-01";
    r.dates = {"2020-07-01", "2021-01-01", "2021-07-01", "2021-12-31"};
    r.equity = {1.2, 0.9, 1.5, 0.75};
    const bt::Metrics m = bt::compute_metrics(with_days(r));
    check(near(m.max_drawdown, 0.5), "max drawdown from the peak");
    check(near(m.total_return, -0.25), "total return");
    check(near(m.cagr, std::pow(0.75, 365.25 / 730) - 1), "CAGR uses calendar time, not bars");
    r.equity = {1, 1, 1, 1};
    check(bt::compute_metrics(with_days(r)).sharpe == 0, "flat equity has zero Sharpe");
}

void dates_are_counted() {
    check(bt::day_number("1970-01-01") == 0, "epoch");
    check(bt::day_number("2000-03-01") == 11017, "after a leap day");
}

void a_fixed_share_is_rebalanced() {
    bt::FixedShare loose(0.5), tight(0.5);
    const bt::Result r = bt::run_backtest(kThree, loose, kFree, 1);
    check(r.trades.size() == 1 && near(r.equity[1], 0.5 + 0.5 * 130 / 110),
          "half invested, no trade while inside the band");
    const bt::Result t = bt::run_backtest(kThree, tight, kFree, 1, 0.01);
    check(t.trades.size() == 2 && !t.trades[1].is_buy, "sells back down to the share");
}

// The band only stops small changes to a position that exists. Going from all cash, or to all cash,
// always trades, however small the change is. This pins that rule in both directions.
void the_band_does_not_stop_leaving_or_entering_cash() {
    const std::vector<bt::Bar> four = {
        {"2020-01-01", 100, 106, 99, 105},
        {"2020-01-02", 110, 116, 108, 115},
        {"2020-01-03", 120, 126, 118, 125},
        {"2020-01-04", 130, 136, 128, 135},
    };
    const double band = 0.05;
    const double small = 0.03;  // inside the band on both sides

    // all cash to 3%: bought at the second open although 3% is less than the band
    Scripted enter({small, small, small, small});
    const bt::Result in = bt::run_backtest(four, enter, kFree, 0, band);
    check(!in.trades.empty() && in.trades[0].is_buy && near(in.trades[0].price, 110) &&
              near(in.trades[0].units, small / 110),
          "buys from all cash even when the change is inside the band");
    check(in.trades.size() == 1, "and then holds, since drifting 3% is inside the band");

    // 3% held, rule says 0%: sold out at the last open although 3% is less than the band
    Scripted leave({small, small, 0.0, 0.0});
    const bt::Result out = bt::run_backtest(four, leave, kFree, 0, band);
    check(out.trades.size() == 2 && out.trades[0].is_buy && !out.trades[1].is_buy,
          "sells out to all cash even when the change is inside the band");
    check(out.trades.size() == 2 && near(out.trades[1].units, out.trades[0].units) &&
              near(out.trades[1].price, 130),
          "the whole position goes, at the open after the rule said zero");
    check(near(out.equity.back(), 1 - small + small * 130 / 110), "and the rest is cash");

    // control: the same 3% move between two held positions is left alone
    Scripted nudge({0.5, 0.5, 0.53, 0.53});
    check(bt::run_backtest(four, nudge, kFree, 0, band).trades.size() == 1,
          "a change inside the band does not trade while a position is held");
}

// There is no minimum trade size: a tiny entry from cash still pays the full cost rate on its value.
void a_tiny_entry_still_pays_full_costs() {
    Scripted tiny({0.001, 0.001, 0.001});
    const bt::Result r = bt::run_backtest(kThree, tiny, {100, 100, 0}, 0, 0.05);
    check(r.trades.size() == 1 && r.trades[0].is_buy, "a tiny entry is still made");
    check(r.trades.size() == 1 && r.trades[0].cost > 0 &&
              near(r.trades[0].cost, r.trades[0].units * r.trades[0].price * 0.01),
          "and pays the cost rate on its value");
}

// A tax bill with no cash to meet it is paid by selling units, and the sale is recorded.
void a_tax_bill_without_cash_sells_units() {
    const std::vector<bt::Bar> bars = {
        {"2020-03-02", 100, 100, 100, 100}, {"2020-03-03", 100, 100, 100, 100},
        {"2020-03-04", 200, 200, 200, 200}, {"2020-03-05", 200, 200, 200, 200},
        {"2020-04-01", 200, 200, 200, 200},
    };
    bt::Costs costs{0, 0, 0};
    costs.tax.on = true;
    // all in at 100; half out at 200 (a gain of 0.5, tax 0.104 due at the new financial year);
    // all back in at 200, so there is no cash when the bill arrives on 1 April
    Scripted plan({1, 0.5, 1, 1, 1});
    const bt::Result r = bt::run_backtest(bars, plan, costs, 0, 0.01);
    check(r.trades.size() == 4 && r.trades[0].is_buy && !r.trades[1].is_buy && r.trades[2].is_buy &&
              !r.trades[3].is_buy,
          "buy, part sale, buy back, then a sale to pay the tax");
    check(r.trades.size() == 4 && r.trades[3].date == "2020-04-01" &&
              near(r.trades[3].units, 0.208 * 0.5 / 200),
          "the sale on 1 April raises exactly the bill");
    check(r.tax_paid >= 0.208 * 0.5 - 1e-12, "and the bill counts as paid");
}

void tax_uses_the_oldest_units_first() {
    const std::vector<bt::Bar> bars = {
        {"2020-05-01", 100, 100, 100, 100}, {"2020-05-04", 100, 100, 100, 100},
        {"2020-05-05", 200, 200, 200, 200}, {"2020-05-06", 200, 200, 200, 200},
    };
    bt::Costs costs{0, 0, 0};
    costs.tax.on = true;
    // half in at 100, fill up at 200, then sell two thirds at 200: the sale is the units from 100
    Scripted plan({0.5, 1, 1.0 / 3, 1.0 / 3});
    const bt::Result r = bt::run_backtest(bars, plan, costs, 0, 0);
    check(r.trades.size() == 3 && near(r.tax_paid, 0.208 * 0.5) &&
              near(r.equity.back(), 1.5 - 0.208 * 0.5),
          "first in, first out");
}

void sizes_by_volatility() {
    bt::BuyAndHold hold;
    bt::VolatilitySized sized(hold, 0.10);
    std::vector<double> shares;
    double price = 100;
    for (int i = 0; i < 25; ++i) {
        if (i > 0 && i % 2 == 1) price *= 1.01;
        if (i > 0 && i % 2 == 0) price *= 0.99;
        shares.push_back(sized.on_bar({"2020-01-10", price, price, price, price}));
    }
    // 20 returns of +1% and -1%: standard deviation is 0.01 * sqrt(20 / 19)
    const double expected = 0.10 / (0.01 * std::sqrt(20.0 / 19.0) * std::sqrt(252.0));
    check(shares[19] == 0 && near(shares[20], expected), "share is target over volatility");
    bt::BuyAndHold inner;
    bt::VolatilitySized roomy(inner, 5.0, 2);
    for (const double close : {100.0, 101.0}) roomy.on_bar({"2020-01-10", close, close, close, close});
    check(roomy.on_bar({"2020-01-10", 100, 100, 100, 100}) == 1, "a calm index is held in full");
}

bool rejects(const std::vector<std::string>& args) {
    try {
        bt::parse_options(args);
    } catch (const std::invalid_argument&) {
        return true;
    }
    return false;
}

void falls_are_measured_from_the_highest_value_so_far() {
    const double value[] = {1, 2, 1, 3};
    double fall[4];
    check(bt::largest_fall(value, 4, fall) == 0.5, "largest fall");
    check(fall[0] == 0 && fall[1] == 0 && fall[2] == -0.5 && fall[3] == 0, "fall on each day");
}

void rules_are_listed_once() {
    const std::vector<bt::Bar> bars = random_bars(600);
    bt::Options options = bt::parse_options({"unused.csv"});
    bt::WalkForwardSma walk(options.train, options.refit, bt::default_grid(), options.costs);
    const std::vector<bt::Run> runs = bt::run_rules(bars, options, walk);
    check(runs.size() == 5 && runs[0].kind == "benchmark" && runs[4].key == "fixed_mix",
          "five rules once the walk-forward can be scored");
    check(runs[4].result.next_share == bt::compute_metrics(runs[3].result).exposure,
          "the fixed mix holds what walk-forward held on average");
    options.from = 200;
    check(bt::run_rules(bars, options, walk).size() == 3, "three fixed rules before that");
}

void options_are_checked() {
    const bt::Options o = bt::parse_options({"a.csv", "--rf", "0.065", "--tax"});
    check(o.data == "a.csv" && o.costs.annual_rf == 0.065 && o.costs.tax.on && o.from == 504,
          "options are read");
    check(rejects({"a.csv", "--rf", "6.5"}), "a percentage is not a fraction");
    check(rejects({"a.csv", "--from", "100"}), "too little history for the averages");
    check(rejects({"a.csv", "--wat", "1"}), "unknown option");
    check(rejects({"a.csv", "--refit"}), "missing value");
    check(rejects({"a.csv", "--buy-bps", "ten"}), "text is not a number");
    check(rejects({"a.csv", "--from", "600.5"}), "a count must be whole");
    check(rejects({"a.csv", "--tax", "--capital", "0"}), "tax needs some starting money");
    check(rejects({"a.csv", "--from", "200", "--csv", "x.csv"}), "no file before walk-forward can run");
    check(rejects({}), "no data file");
}

void kept_growth_is_the_computed_one() {
    bt::KeptGrowth kept{0.065};
    for (int pass = 0; pass < 2; ++pass) {
        for (double days : {0.0, 1.0, 1.5, 3.0, 7.0, 8.0, 40.0}) {
            check(kept.over(days) == bt::growth_over(0.065, days), "a kept growth is the computed one");
        }
    }
}

// the page is built without a standard library, so it needs this copy of the generator
void own_random_numbers_are_the_standard_ones() {
    bt::Mt19937 ours(1);
    std::mt19937 standard(1);
    bool same = true;
    for (int i = 0; i < 2000; ++i) same = same && ours() == standard();
    check(same, "the generator gives std::mt19937's numbers");
}

void bootstrap_behaves() {
    std::mt19937 rng(3);
    std::normal_distribution<double> noise(0, 0.01);
    std::vector<double> a(500), better(500);
    for (std::size_t i = 0; i < a.size(); ++i) {
        a[i] = noise(rng);
        better[i] = a[i] + 0.001;
    }
    const bt::Interval same = bt::sharpe_difference(a, a, 252, 20, 200);
    check(same.low == 0 && same.high == 0, "a series never differs from itself");
    check(bt::sharpe_difference(better, a, 252, 20, 200).low > 0, "a clear edge is detected");
}

void risk_metrics_by_hand() {
    bt::Result r;
    r.start_date = "2020-01-01";
    r.dates = {"2020-07-01", "2021-01-01", "2021-07-01", "2021-12-31"};
    r.equity = {1.2, 0.9, 1.5, 0.75};
    r.traded_sum = 4;
    const bt::Metrics m = bt::compute_metrics(with_days(r));
    const double mean = (0.2 - 0.25 + 2.0 / 3 - 0.5) / 4;
    const double downside = std::sqrt((0.25 * 0.25 + 0.5 * 0.5) / 4);
    check(near(m.sortino, mean / downside * std::sqrt(4 / (730 / 365.25))), "Sortino");
    check(near(m.calmar, m.cagr / 0.5), "Calmar");
    check(near(m.var95, 0.5) && near(m.cvar95, 0.5), "worst bar is the tail of four");
    check(m.longest_drawdown_days == 365, "longest time below a high");
    check(near(m.turnover, 4 / (730 / 365.25)), "turnover per year");
    check(near(m.worst_day, 0.5), "worst day");
    // one large loss among nine small gains, so skew and kurtosis can be worked out by hand
    bt::Result crash;
    crash.start_date = "2020-01-01";
    double value = 1;
    for (int day = 2; day <= 11; ++day) {
        value *= day == 11 ? 0.91 : 1.01;
        crash.dates.push_back("2020-01-" + std::string(day < 10 ? "0" : "") + std::to_string(day));
        crash.equity.push_back(value);
    }
    const bt::Metrics c = bt::compute_metrics(with_days(crash));
    // nine values of +0.01 and one of -0.09: mean 0, m2 = 9e-4, m3 = -7.2e-5, m4 = 6.57e-6
    check(near(c.skew, -7.2e-5 / std::pow(9e-4, 1.5)), "one large loss skews left");
    check(near(c.excess_kurtosis, 6.57e-6 / (9e-4 * 9e-4) - 3), "and fattens the tails");
}

void beta_and_alpha() {
    bt::Result market, half;
    market.start_date = half.start_date = "2020-01-01";
    market.dates = half.dates = {"2020-01-02", "2020-01-03", "2020-01-06"};
    market.equity = {1.1, 0.99, 1.0395};
    half.equity = {1.05, 0.9975, 0.9975 * 1.025};
    market = with_days(market);
    half = with_days(half);
    check(near(bt::compare(market, market).beta, 1) && near(bt::compare(market, market).alpha, 0),
          "a benchmark against itself");
    check(near(bt::compare(half, market).beta, 0.5) && near(bt::compare(half, market).alpha, 0),
          "half the moves is beta one half, no alpha");
    // returns differ by -5%, +5% and -2.5% a day
    const double mean = -0.025 / 3;
    const double spread = std::sqrt((std::pow(-0.05 - mean, 2) + std::pow(0.05 - mean, 2) +
                                     std::pow(-0.025 - mean, 2)) / 2);
    const double per_year = 3 / (5 / 365.25);
    const bt::Relative r = bt::compare(half, market);
    check(near(r.tracking_error, spread * std::sqrt(per_year)), "tracking error");
    check(near(r.information_ratio, mean / spread * std::sqrt(per_year)), "information ratio");
    check(bt::compare(market, market).tracking_error == 0 &&
              bt::compare(market, market).information_ratio == 0,
          "nothing to track against itself");
}

bool same_start(const bt::Result& full, const bt::Result& cut) {
    if (cut.trades.empty()) return false;
    for (std::size_t i = 0; i < cut.equity.size(); ++i) {
        if (full.equity[i] != cut.equity[i]) return false;
    }
    return true;
}

// cutting the data anywhere leaves everything before the cut exactly as it was
void every_rule_ignores_the_future() {
    const std::vector<bt::Bar> all = random_bars(600);
    const std::vector<bt::SmaParams> grid = {{5, 20}, {10, 50}, {20, 100}};
    // every day after the walk-forward starts trading, so every refit is cut on, before and after
    for (std::ptrdiff_t cut = 201; cut < 600; ++cut) {
        const std::vector<bt::Bar> part(all.begin(), all.begin() + cut);
        bt::BuyAndHold h1, h2;
        check(same_start(bt::run_backtest(all, h1, {}), bt::run_backtest(part, h2, {})),
              "buy-and-hold ignores the future");
        bt::SmaCross s1(5, 20), s2(5, 20);
        check(same_start(bt::run_backtest(all, s1, {}), bt::run_backtest(part, s2, {})),
              "SMA ignores the future");
        bt::Momentum m1(10), m2(10);
        check(same_start(bt::run_backtest(all, m1, {}), bt::run_backtest(part, m2, {})),
              "momentum ignores the future");
        bt::SmaCross r1(5, 20), r2(5, 20);
        bt::VolatilitySized v1(r1, 0.10), v2(r2, 0.10);
        check(same_start(bt::run_backtest(all, v1, {}), bt::run_backtest(part, v2, {})),
              "sizing ignores the future");
        bt::WalkForwardSma w1(200, 50, grid, {}), w2(200, 50, grid, {});
        check(same_start(bt::run_backtest(all, w1, {}, 200), bt::run_backtest(part, w2, {}, 200)),
              "walk-forward ignores the future");
    }
}

// the resampling in sharpe_difference written out day by day, to check its shortcut
bt::Interval day_by_day(const std::vector<double>& a, const std::vector<double>& b,
                        std::size_t block, std::size_t resamples) {
    const std::size_t n = a.size();
    std::mt19937 rng(1);
    std::vector<double> x(n), y(n), differences(resamples);
    for (double& difference : differences) {
        for (std::size_t i = 0; i < n;) {
            const std::size_t from = rng() % n;
            for (std::size_t k = 0; k < block && i < n; ++k, ++i) {
                x[i] = a[(from + k) % n];
                y[i] = b[(from + k) % n];
            }
        }
        difference = bt::sharpe_ratio(x, 252) - bt::sharpe_ratio(y, 252);
    }
    std::sort(differences.begin(), differences.end());
    const double last = static_cast<double>(resamples - 1);
    return {differences[static_cast<std::size_t>(0.025 * last)],
            differences[static_cast<std::size_t>(0.975 * last)]};
}

void bootstrap_shortcut_agrees() {
    std::mt19937 rng(5);
    std::normal_distribution<double> noise(0.0003, 0.012);
    // a partial last block, and a series shorter than one block
    for (const std::size_t n : {503u, 7u}) {
        std::vector<double> a(n), b(n);
        const std::vector<double> flat(n, 0.0);
        for (std::size_t i = 0; i < n; ++i) {
            a[i] = noise(rng);
            b[i] = noise(rng);
        }
        for (const std::vector<double>& other : {b, flat}) {
            const bt::Interval quick = bt::sharpe_difference(a, other, 252, 20, 300);
            const bt::Interval slow = day_by_day(a, other, 20, 300);
            check(near(quick.low, slow.low) && near(quick.high, slow.high),
                  "block totals give the same interval as going day by day");
        }
    }
}

bt::Result round_trip(const std::vector<bt::Bar>& bars, double capital) {
    bt::Costs costs{0, 0, 0};
    costs.tax.on = true;
    costs.tax.capital = capital;
    Scripted plan({true, false, false});
    return bt::run_backtest(bars, plan, costs);
}

void taxes_gains() {
    const double gain = 120.0 / 110 - 1;
    const bt::Result quick = round_trip(kThree, 100000);
    check(near(quick.tax_paid, 0.208 * gain) && near(quick.equity[2], 1 + gain * (1 - 0.208)),
          "short-term gain is taxed at 20% plus cess");

    std::vector<bt::Bar> slow = kThree;
    slow[2] = {"2021-06-01", 120, 131, 119, 130};
    check(round_trip(slow, 100000).tax_paid == 0, "small long-term gain is inside the allowance");
    check(near(round_trip(slow, 1e7).tax_paid, 0.13 * (gain - 0.0125)),
          "long-term gain above the allowance is taxed at 12.5% plus cess");

    bt::Costs taxed{0, 0, 0};
    taxed.tax.on = true;
    bt::BuyAndHold hold;
    check(near(bt::run_backtest(kThree, hold, taxed).equity.back(),
               1 + (130.0 / 110 - 1) * (1 - 0.208)),
          "an open position is taxed as if sold on the last day");

    const std::vector<bt::Bar> lose_then_win = {
        {"2020-05-01", 100, 100, 100, 100}, {"2020-05-04", 100, 100, 100, 100},
        {"2020-05-05", 80, 80, 80, 80},     {"2020-05-06", 80, 80, 80, 80},
        {"2021-05-03", 90, 90, 90, 90},
    };
    bt::Costs free_taxed{0, 0, 0};
    free_taxed.tax.on = true;
    Scripted twice({true, false, true, true, false});
    const bt::Result carried = bt::run_backtest(lose_then_win, twice, free_taxed);
    check(carried.tax_paid == 0 && near(carried.equity.back(), 0.9),
          "a loss carried into the next year cancels a smaller gain");
}

void luck_is_priced() {
    std::mt19937 rng(11);
    std::normal_distribution<double> noise(0.0004, 0.01);
    std::vector<double> x(1000);
    for (double& v : x) v = noise(rng);
    const double sharpe = bt::sharpe_ratio(x, 252);
    check(std::fabs(bt::probabilistic_sharpe(x, 252, sharpe) - 0.5) < 0.02,
          "even odds of beating its own Sharpe");
    check(bt::probabilistic_sharpe(x, 252, sharpe + 1) < 0.1, "unlikely to beat a far higher one");
    const std::vector<double> few = {-0.5, 0.0, 0.5};
    std::vector<double> many;
    for (int i = 0; i < 20; ++i) many.insert(many.end(), few.begin(), few.end());
    check(bt::expected_max_sharpe(many) > bt::expected_max_sharpe(few), "more tries, more luck");
    check(bt::expected_max_sharpe({1.0, 1.0}) == 0, "identical tries leave no room for luck");
}

bool rejects(const std::string& text) {
    std::ofstream("test_input.csv") << text;
    try {
        bt::load_csv("test_input.csv");
    } catch (const std::runtime_error&) {
        return true;
    }
    return false;
}

void reads_csv() {
    std::ofstream("test_input.csv") << "Date,Open,High,Low,Close,Volume\r\n"
                                       "2020-01-01,1,2,0.5,1.5,10\r\n"
                                       "2020-01-02,null,null,null,null,null\r\n"
                                       "2020-01-03 00:00:00+05:30,2,3,1,2.5,10\r\n";
    const std::vector<bt::Bar> bars = bt::load_csv("test_input.csv");
    check(bars.size() == 2 && bars[1].date == "2020-01-03" && near(bars[1].close, 2.5),
          "skips null rows and trims timestamps");
    const std::string head = "Date,Open,High,Low,Close\n";
    check(rejects(head + "2020-01-02,1,1,1,1\n2020-01-01,1,1,1,1\n"), "rejects unsorted dates");
    check(rejects(head + "2020-01-01,1,1,1,-4\n"), "rejects negative prices");
    check(rejects(head + "2020-01-01,1,1,1,abc\n"), "rejects text prices");
    check(rejects("Date,Open\n"), "rejects missing columns");
    check(rejects(head + "banana,1,1,1,1\n"), "rejects a junk date");
    check(rejects(head + "2021-02-29,1,1,1,1\n"), "rejects a day that does not exist");
    check(rejects(head + "2020-01-01,10,1,20,10\n"), "rejects high below low");
}

}  // namespace

int main() {
    fills_at_next_open();
    charges_costs_and_slippage();
    idle_cash_earns_the_risk_free_rate();
    held_units_earn_dividends();
    reports_the_next_signal();
    walk_forward_refits_on_schedule();
    sma_matches_brute_force();
    metrics_by_hand();
    dates_are_counted();
    a_fixed_share_is_rebalanced();
    the_band_does_not_stop_leaving_or_entering_cash();
    a_tiny_entry_still_pays_full_costs();
    a_tax_bill_without_cash_sells_units();
    tax_uses_the_oldest_units_first();
    sizes_by_volatility();
    options_are_checked();
    rules_are_listed_once();
    falls_are_measured_from_the_highest_value_so_far();
    kept_growth_is_the_computed_one();
    own_random_numbers_are_the_standard_ones();
    bootstrap_behaves();
    bootstrap_shortcut_agrees();
    reads_csv();
    risk_metrics_by_hand();
    beta_and_alpha();
    every_rule_ignores_the_future();
    taxes_gains();
    luck_is_priced();
    if (failures == 0) std::puts("all tests passed");
    if (failures > 0) return 1;
    return 0;
}
