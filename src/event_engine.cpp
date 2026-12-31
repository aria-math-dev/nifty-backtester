#include "bt/event_engine.hpp"

#include <algorithm>
#include <cmath>
#include <stdexcept>

namespace bt {

EventEngine::EventEngine(Strategy& strategy, const Costs& costs, double band)
    : strategy_(strategy), costs_(costs), band_(band) {
    if (costs.tax.on || costs.annual_rf != 0 || costs.dividend_yield != 0) {
        throw std::invalid_argument("the event engine does not do tax, interest or dividends");
    }
}

void EventEngine::on_bar(const Bar& bar) {
    // first act on the order raised at the previous close, at this open
    const double want = pending_.value_or(0.0);
    const double value = cash_ + units_ * bar.open;
    const double held = units_ * bar.open / value;
    const bool from_nothing = units_ == 0 && want > 0;
    const bool to_nothing = units_ > 0 && want == 0;
    if (from_nothing || to_nothing || std::fabs(held - want) > band_) {
        double change = want * value / bar.open - units_;
        if (to_nothing) change = -units_;
        const double slip = costs_.slippage_bps / 10000.0;
        if (change > 0) {
            const double price = bar.open * (1 + slip);
            const double rate = costs_.buy_bps / 10000.0;
            const double affordable = std::max(cash_, 0.0) / (price * (1 + rate));
            const bool all_in = change >= affordable;  // no borrowing
            const double units = all_in ? affordable : change;
            if (units > 0) {
                cash_ = all_in ? 0.0 : cash_ - units * price * (1 + rate);
                units_ += units;
                fills_.push_back({ordered_on_, {bar.date, true, price, units, units * price * rate}});
            }
        } else if (change < 0) {
            const double price = bar.open * (1 - slip);
            const bool everything = -change >= units_ * (1 - 1e-12);
            const double units = everything ? units_ : -change;
            const double cost = units * price * costs_.sell_bps / 10000.0;
            cash_ += units * price - cost;
            units_ = everything ? 0.0 : units_ - units;
            fills_.push_back({ordered_on_, {bar.date, false, price, units, cost}});
        }
    }
    equity_ = cash_ + units_ * bar.close;

    // only now does the rule see this bar, so its order cannot fill before the next one
    const double next = strategy_.on_bar(bar);
    if (!(next >= 0 && next <= 1)) throw std::invalid_argument("a rule must ask for 0 to 1");
    pending_ = next;
    ordered_on_ = bar.date;
}

}  // namespace bt
