#include <cmath>
#include <cstdio>
#include <random>
#include <stdexcept>
#include <utility>
#include <vector>

#include "bt/event_engine.hpp"

namespace {

int failures = 0;

void check(bool ok, const char* what) {
    if (!ok) {
        std::printf("FAIL: %s\n", what);
        ++failures;
    }
}

class Always : public bt::Strategy {
public:
    explicit Always(double share) : share_(share) {}
    double on_bar(const bt::Bar&) override { return share_; }

private:
    double share_;
};

std::vector<bt::Bar> random_bars(int count) {
    std::mt19937 rng(7);
    std::uniform_real_distribution<double> move(-0.02, 0.0205);
    std::vector<bt::Bar> bars;
    double price = 100;
    for (int i = 0; i < count; ++i) {
        const double open = price * (1 + move(rng) / 4);
        price = open * (1 + move(rng));
        char date[32];
        std::snprintf(date, sizeof date, "%04d-%02d-%02d", 2000 + i / 336, 1 + i / 28 % 12,
                      1 + i % 28);
        bars.emplace_back(date, open, std::fmax(open, price), std::fmin(open, price), price);
    }
    return bars;
}

void an_order_waits_for_the_next_open() {
    const std::vector<bt::Bar> bars = random_bars(2);
    Always rule(1.0);
    bt::EventEngine engine(rule, {});
    engine.on_bar(bars[0]);
    check(engine.fills().empty(), "nothing fills on the bar that raised the order");
    check(engine.pending() == 1.0, "the order is waiting");
    engine.on_bar(bars[1]);
    check(engine.fills().size() == 1, "it fills on the next bar");
    if (engine.fills().size() != 1) return;
    const bt::FillEvent& fill = engine.fills()[0];
    check(fill.ordered_on == bars[0].date, "the fill remembers when it was ordered");
    check(fill.trade.date == bars[1].date, "the fill is dated the next bar");
    check(std::fabs(fill.trade.price - bars[1].open * 1.0005) < 1e-9, "at the open plus slippage");
}

// fed bar by bar, the money must be what the whole-history loop says it is
void matches_the_batch_engine(bt::Strategy& batch_rule, bt::Strategy& live_rule) {
    const std::vector<bt::Bar> bars = random_bars(600);
    const bt::Result batch = bt::run_backtest(bars, batch_rule, {});
    bt::EventEngine engine(live_rule, {});
    bool same = true;
    for (std::size_t i = 0; i < bars.size(); ++i) {
        engine.on_bar(bars[i]);
        if (std::fabs(engine.equity() - batch.equity[i]) > 1e-12) same = false;
    }
    check(same, "equity matches run_backtest on every bar");
    check(engine.fills().size() == batch.trades.size(), "same number of trades");
    check(batch.trades.size() > 2, "the comparison actually traded");
}

void refuses_what_it_cannot_do() {
    Always rule(1.0);
    bt::Costs costs;
    costs.tax.on = true;
    bool threw = false;
    try {
        bt::EventEngine engine(rule, costs);
    } catch (const std::invalid_argument&) {
        threw = true;
    }
    check(threw, "tax is refused, not silently ignored");

    Always greedy(2.0);
    bt::EventEngine engine(greedy, {});
    threw = false;
    try {
        engine.on_bar(random_bars(1)[0]);
    } catch (const std::invalid_argument&) {
        threw = true;
    }
    check(threw, "a rule must ask for 0 to 1");
}

}  // namespace

int main() {
    an_order_waits_for_the_next_open();
    bt::SmaCross s1(5, 20), s2(5, 20);
    matches_the_batch_engine(s1, s2);
    bt::Momentum m1(10), m2(10);
    matches_the_batch_engine(m1, m2);
    bt::SmaCross r1(5, 20), r2(5, 20);
    bt::VolatilitySized v1(r1, 0.10), v2(r2, 0.10);
    matches_the_batch_engine(v1, v2);
    refuses_what_it_cannot_do();
    if (failures == 0) std::printf("all event engine tests passed\n");
    return failures == 0 ? 0 : 1;
}
