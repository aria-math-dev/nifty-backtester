#pragma once
#include <cstddef>
#include <deque>

#include "bt/bar.hpp"

namespace bt {

// A rule sees one closed day and says what share of the money to hold, from 0 to 1.
class Strategy {
public:
    virtual ~Strategy() = default;
    virtual double on_bar(const Bar& bar) = 0;
};

class FixedShare : public Strategy {
public:
    explicit FixedShare(double share) : share_(share) {}
    double on_bar(const Bar&) override { return share_; }

private:
    double share_;
};

class BuyAndHold : public FixedShare {
public:
    BuyAndHold() : FixedShare(1.0) {}
};

class SmaCross : public Strategy {
public:
    SmaCross(int fast, int slow);
    double on_bar(const Bar& bar) override;

private:
    std::size_t fast_, slow_;
    std::deque<double> closes_;
    double fast_sum_ = 0, slow_sum_ = 0;
};

class Momentum : public Strategy {
public:
    explicit Momentum(int lookback);
    double on_bar(const Bar& bar) override;

private:
    std::size_t lookback_;
    std::deque<double> closes_;
};

// Another rule's share, cut down when the index has been jumpy.
class VolatilitySized : public Strategy {
public:
    VolatilitySized(Strategy& rule, double target, std::size_t window = 20);
    double on_bar(const Bar& bar) override;

private:
    Strategy& rule_;
    double target_;
    std::size_t window_;
    std::deque<double> returns_;
    double previous_close_ = 0;
};

}  // namespace bt
