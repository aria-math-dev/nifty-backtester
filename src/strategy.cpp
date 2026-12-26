#include "bt/strategy.hpp"

#include <stdexcept>

namespace bt {

SmaCross::SmaCross(int fast, int slow) {
    if (fast <= 0 || slow <= fast) throw std::invalid_argument("need 0 < fast < slow");
    fast_ = static_cast<std::size_t>(fast);
    slow_ = static_cast<std::size_t>(slow);
}

bool SmaCross::on_bar(const Bar& bar) {
    // Running sums: each bar costs O(1) instead of re-adding the whole window.
    closes_.push_back(bar.close);
    fast_sum_ += bar.close;
    slow_sum_ += bar.close;
    if (closes_.size() > fast_) fast_sum_ -= closes_[closes_.size() - 1 - fast_];
    if (closes_.size() > slow_) {
        slow_sum_ -= closes_.front();
        closes_.pop_front();
    }
    if (closes_.size() < slow_) return false;  // not enough history yet
    return fast_sum_ / static_cast<double>(fast_) > slow_sum_ / static_cast<double>(slow_);
}

Momentum::Momentum(int lookback) {
    if (lookback <= 0) throw std::invalid_argument("lookback must be positive");
    lookback_ = static_cast<std::size_t>(lookback);
}

bool Momentum::on_bar(const Bar& bar) {
    closes_.push_back(bar.close);
    if (closes_.size() > lookback_ + 1) closes_.pop_front();
    if (closes_.size() <= lookback_) return false;
    return closes_.back() > closes_.front();
}

}  // namespace bt
