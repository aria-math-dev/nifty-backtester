#include "bt/walk_forward.hpp"

#include <algorithm>
#include <stdexcept>
#include <utility>

namespace bt {

WalkForwardSma::WalkForwardSma(std::size_t train, std::size_t refit, std::vector<SmaParams> grid,
                               const Costs& costs)
    : train_(train), refit_(refit), grid_(std::move(grid)), costs_(costs) {
    if (grid_.empty() || refit_ == 0) throw std::invalid_argument("empty grid or refit = 0");
    for (const SmaParams& p : grid_) {
        warmup_ = std::max(warmup_, static_cast<std::size_t>(std::max(p.slow, 0)));
    }
    if (train_ <= warmup_) {
        throw std::invalid_argument("train window must be longer than the slowest average");
    }
}

bool WalkForwardSma::on_bar(const Bar& bar) {
    window_.push_back(bar);
    if (window_.size() > train_) window_.erase(window_.begin());
    ++seen_;

    if (seen_ >= train_ && (seen_ - train_) % refit_ == 0) return fit_and_signal();
    if (model_) return model_->on_bar(bar);
    return false;  // nothing fitted yet
}

bool WalkForwardSma::fit_and_signal() {
    Fold best;
    bool found = false;
    for (const SmaParams& p : grid_) {
        SmaCross candidate(p.fast, p.slow);
        // Every candidate is scored over the same bars: those after `warmup_`.
        const Result result = run_backtest(window_, candidate, costs_, warmup_);
        const double sharpe = compute_metrics(result, costs_.annual_rf).sharpe;
        if (!found || sharpe > best.train_sharpe) {
            best = {window_.back().date, p, sharpe};
            found = true;
        }
    }
    folds_.push_back(best);

    model_ = std::make_unique<SmaCross>(best.params.fast, best.params.slow);
    bool signal = false;
    for (const Bar& past : window_) signal = model_->on_bar(past);
    return signal;
}

}  // namespace bt
