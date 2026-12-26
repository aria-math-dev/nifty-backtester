#include <cmath>
#include <cstdio>
#include <fstream>
#include <random>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

#include "bt/stats.hpp"
#include "bt/walk_forward.hpp"

namespace {

int failures = 0;

void check(bool ok, const char* what) {
    if (!ok) {
        std::printf("FAIL: %s\n", what);
        ++failures;
    }
}

bool near(double a, double b) { return std::fabs(a - b) < 1e-9; }

// Returns a fixed list of decisions, one per bar.
class Scripted : public bt::Strategy {
public:
    explicit Scripted(std::vector<bool> plan) : plan_(std::move(plan)) {}
    bool on_bar(const bt::Bar&) override { return next_ < plan_.size() && plan_[next_++]; }

private:
    std::vector<bool> plan_;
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
        char date[32];  // 28-day months keep every date real and increasing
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
    // Bought at bar 1's open (110), so one night is held, into bar 2.
    bt::BuyAndHold hold;
    check(near(bt::run_backtest(kThree, hold, paying).equity.back(), 130 / 110.0 * one_day),
          "units held overnight earn the yield");
    Scripted out({false, false, false});
    check(near(bt::run_backtest(kThree, out, paying).equity.back(), 1), "cash earns no dividends");
    check(near(bt::run_fixed_mix(kThree, 1, paying).equity.back(), 130 / 100.0 * one_day * one_day),
          "the fixed mix earns the yield too");
}

void reports_the_next_signal() {
    Scripted leaving({true, true, false});
    check(!bt::run_backtest(kThree, leaving, kFree).next_invested, "says OUT after the last close");
    Scripted entering({false, false, true});
    const bt::Result result = bt::run_backtest(kThree, entering, kFree);
    check(result.next_invested && result.trades.empty(), "says IN before any trade happens");
}

void never_looks_ahead() {
    const std::vector<bt::Bar> all = random_bars(600);
    const std::vector<bt::Bar> part(all.begin(), all.begin() + 450);
    const std::vector<bt::SmaParams> grid = {{5, 20}, {10, 50}, {20, 100}};
    bt::WalkForwardSma full(200, 50, grid, {}), cut(200, 50, grid, {});
    const bt::Result a = bt::run_backtest(all, full, {}, 200);
    const bt::Result b = bt::run_backtest(part, cut, {}, 200);
    bool same = b.equity.size() == 250;
    for (std::size_t i = 0; same && i < b.equity.size(); ++i) same = a.equity[i] == b.equity[i];
    check(same, "removing future bars does not change past results");
    check(!b.trades.empty(), "the lookahead test actually traded");
    check(full.folds().size() == 9 && full.folds()[0].fitted_on == all[199].date,
          "refits on schedule, first fit uses only the first window");
}

void sma_matches_brute_force() {
    const std::vector<bt::Bar> bars = random_bars(300);
    bt::SmaCross sma(5, 20);
    bool same = true;
    for (std::size_t i = 0; i < bars.size(); ++i) {
        bool expected = false;
        if (i >= 19) {
            double fast = 0, slow = 0;
            for (std::size_t j = i - 4; j <= i; ++j) fast += bars[j].close;
            for (std::size_t j = i - 19; j <= i; ++j) slow += bars[j].close;
            expected = fast / 5 > slow / 20;
        }
        same = same && sma.on_bar(bars[i]) == expected;
    }
    check(same, "running sums agree with a direct average");
}

void metrics_by_hand() {
    bt::Result r;
    r.start_date = "2020-01-01";
    r.dates = {"2020-07-01", "2021-01-01", "2021-07-01", "2021-12-31"};
    r.equity = {1.2, 0.9, 1.5, 0.75};
    const bt::Metrics m = bt::compute_metrics(r);
    check(near(m.max_drawdown, 0.5), "max drawdown from the peak");
    check(near(m.total_return, -0.25), "total return");
    check(near(m.cagr, std::pow(0.75, 365.25 / 730) - 1), "CAGR uses calendar time, not bars");
    r.equity = {1, 1, 1, 1};
    check(bt::compute_metrics(r).sharpe == 0, "flat equity has zero Sharpe");
}

void dates_are_counted() {
    check(bt::day_number("1970-01-01") == 0, "epoch");
    check(bt::day_number("2000-03-01") == 11017, "after a leap day");
}

void fixed_mix_holds_its_share() {
    const bt::Result r = bt::run_fixed_mix(kThree, 0.5, kFree);
    check(r.trades.size() == 1 && near(r.equity[0], 1.025) && near(r.equity[2], 1.15),
          "half invested, no trade while inside the band");
    const bt::Result tight = bt::run_fixed_mix(kThree, 0.5, kFree, 0, 0.01);
    check(tight.trades.size() == 3 && !tight.trades[1].is_buy, "sells back down to the share");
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
    never_looks_ahead();
    sma_matches_brute_force();
    metrics_by_hand();
    dates_are_counted();
    fixed_mix_holds_its_share();
    bootstrap_behaves();
    reads_csv();
    if (failures == 0) std::puts("all tests passed");
    return failures == 0 ? 0 : 1;
}
