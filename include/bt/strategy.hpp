#pragma once
#include <cstddef>
#include <deque>

#include "bt/bar.hpp"

namespace bt {

class Strategy {
public:
    virtual ~Strategy() = default;
    virtual bool on_bar(const Bar& bar) = 0;
};

class BuyAndHold : public Strategy {
public:
    bool on_bar(const Bar&) override { return true; }
};

class SmaCross : public Strategy {
public:
    SmaCross(int fast, int slow);
    bool on_bar(const Bar& bar) override;

private:
    std::size_t fast_, slow_;
    std::deque<double> closes_;
    double fast_sum_ = 0, slow_sum_ = 0;
};

class Momentum : public Strategy {
public:
    explicit Momentum(int lookback);
    bool on_bar(const Bar& bar) override;

private:
    std::size_t lookback_;
    std::deque<double> closes_;
};

}  // namespace bt
