#pragma once
#include <cstddef>
#include <deque>

#include "bt/bar.hpp"

namespace bt {

// A strategy is shown one bar at a time, after that bar has closed. It returns
// true to be invested from the NEXT bar's open, false to be in cash. It is never
// handed future bars, so it cannot look ahead.
class Strategy {
public:
    virtual ~Strategy() = default;
    virtual bool on_bar(const Bar& bar) = 0;
};

class BuyAndHold : public Strategy {
public:
    bool on_bar(const Bar&) override { return true; }
};

// Invested while the fast moving average of closes is above the slow one.
class SmaCross : public Strategy {
public:
    SmaCross(int fast, int slow);
    bool on_bar(const Bar& bar) override;

private:
    std::size_t fast_, slow_;
    std::deque<double> closes_;  // the last `slow_` closes
    double fast_sum_ = 0, slow_sum_ = 0;
};

// Invested while the close is above the close `lookback` bars earlier.
class Momentum : public Strategy {
public:
    explicit Momentum(int lookback);
    bool on_bar(const Bar& bar) override;

private:
    std::size_t lookback_;
    std::deque<double> closes_;
};

}  // namespace bt
