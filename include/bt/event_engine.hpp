#pragma once
#include <optional>
#include <string>
#include <vector>

#include "bt/engine.hpp"

namespace bt {

struct FillEvent {
    std::string ordered_on;  // the close that raised the order
    Trade trade;             // done at a later bar's open
};

// The same trading rule as run_backtest, fed one bar at a time, so a live feed can drive it.
// Tax, interest and dividends are not handled here; asking for them throws.
class EventEngine {
public:
    EventEngine(Strategy& strategy, const Costs& costs, double band = 0.05);

    void on_bar(const Bar& bar);

    double equity() const { return equity_; }
    std::optional<double> pending() const { return pending_; }  // share asked for, not yet acted on
    const std::vector<FillEvent>& fills() const { return fills_; }

private:
    Strategy& strategy_;
    Costs costs_;
    double band_;
    double cash_ = 1.0, units_ = 0.0, equity_ = 1.0;
    std::optional<double> pending_;
    std::string ordered_on_;
    std::vector<FillEvent> fills_;
};

}  // namespace bt
