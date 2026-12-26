#include "bt/strategy.hpp"

#include <cmath>
#include <stdexcept>
#include <vector>

#include "bt/stats.hpp"

namespace bt {

SmaCross::SmaCross(int fast, int slow) {
    if (fast <= 0 || slow <= fast) throw std::invalid_argument("need 0 < fast < slow");
    fast_ = static_cast<std::size_t>(fast);
    slow_ = static_cast<std::size_t>(slow);
}

double SmaCross::on_bar(const Bar& bar) {
    closes_.push_back(bar.close);
    fast_sum_ += bar.close;
    slow_sum_ += bar.close;
    if (closes_.size() > fast_) fast_sum_ -= closes_[closes_.size() - 1 - fast_];
    if (closes_.size() > slow_) {
        slow_sum_ -= closes_.front();
        closes_.pop_front();
    }
    if (closes_.size() < slow_) return 0.0;
    if (fast_sum_ / static_cast<double>(fast_) > slow_sum_ / static_cast<double>(slow_)) return 1.0;
    return 0.0;
}

Momentum::Momentum(int lookback) {
    if (lookback <= 0) throw std::invalid_argument("lookback must be positive");
    lookback_ = static_cast<std::size_t>(lookback);
}

double Momentum::on_bar(const Bar& bar) {
    closes_.push_back(bar.close);
    if (closes_.size() > lookback_ + 1) closes_.pop_front();
    if (closes_.size() <= lookback_) return 0.0;
    if (closes_.back() > closes_.front()) return 1.0;
    return 0.0;
}

VolatilitySized::VolatilitySized(Strategy& rule, double target, std::size_t window)
    : rule_(rule), target_(target), window_(window) {
    if (!(target > 0) || window < 2) throw std::invalid_argument("bad volatility target or window");
}

double VolatilitySized::on_bar(const Bar& bar) {
    const double share = rule_.on_bar(bar);
    if (previous_close_ > 0) returns_.push_back(bar.close / previous_close_ - 1.0);
    previous_close_ = bar.close;
    if (returns_.size() > window_) returns_.pop_front();
    if (returns_.size() < window_) return 0.0;
    const std::vector<double> recent(returns_.begin(), returns_.end());
    const double volatility = standard_deviation(recent) * std::sqrt(252.0);
    if (volatility > target_) return share * target_ / volatility;
    return share;
}

}  // namespace bt
