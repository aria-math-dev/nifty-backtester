#include <cmath>
#include <cstdio>
#include <fstream>
#include <random>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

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
        const std::string date = "d" + std::to_string(100000 + i);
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
    check(near(r.equity[2], 1.0001 * 1.0001 * 1.0001), "three days of interest on cash");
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
    r.equity = {1.2, 0.9, 1.5, 0.75};
    check(near(bt::compute_metrics(r).max_drawdown, 0.5), "max drawdown from the peak");
    check(near(bt::compute_metrics(r).total_return, -0.25), "total return");
    r.equity = {1, 1, 1};
    check(bt::compute_metrics(r).sharpe == 0, "flat equity has zero Sharpe");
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
}

}  // namespace

int main() {
    fills_at_next_open();
    charges_costs_and_slippage();
    idle_cash_earns_the_risk_free_rate();
    never_looks_ahead();
    sma_matches_brute_force();
    metrics_by_hand();
    reads_csv();
    if (failures == 0) std::puts("all tests passed");
    return failures == 0 ? 0 : 1;
}
