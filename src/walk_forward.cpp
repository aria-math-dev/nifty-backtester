#include "bt/walk_forward.hpp"

#include <algorithm>
#include <stdexcept>
#include <utility>

namespace bt {

WalkForwardSma::WalkForwardSma(std::size_t train, std::size_t refit, std::vector<SmaParams> grid,
                               const Costs& costs)
    : train_(train), refit_(refit), grid_(std::move(grid)), costs_(costs) {
    costs_.tax.on = false;  // so a taxed run makes the same trades
    if (grid_.empty() || refit_ == 0) throw std::invalid_argument("empty grid or refit = 0");
    for (const SmaParams& p : grid_) {
        warmup_ = std::max(warmup_, static_cast<std::size_t>(std::max(p.slow, 0)));
    }
    if (train_ <= warmup_) {
        throw std::invalid_argument("train window must be longer than the slowest average");
    }
}

double WalkForwardSma::on_bar(const Bar& bar) {
    window_.push_back(bar);
    ++seen_;

    if (seen_ >= train_ && (seen_ - train_) % refit_ == 0) {
        // trimmed only here: dropping the oldest bar every day moved the whole window each time
        window_.erase(window_.begin(), window_.end() - static_cast<std::ptrdiff_t>(train_));
        return fit_and_signal();
    }
    if (model_) return model_->on_bar(bar);
    return 0.0;
}

double WalkForwardSma::fit_and_signal() {
    Fold best;
    bool found = false;
    for (const SmaParams& p : grid_) {
        SmaCross candidate(p.fast, p.slow);
        const Result result = run_backtest(window_, candidate, costs_, warmup_);
        const double sharpe = compute_metrics(result, costs_.annual_rf).sharpe;
        if (!found || sharpe > best.train_sharpe) {
            best = {window_.back().date, p, sharpe};
            found = true;
        }
    }
    folds_.push_back(best);

    model_ = std::make_unique<SmaCross>(best.params.fast, best.params.slow);
    double signal = 0;
    for (const Bar& past : window_) signal = model_->on_bar(past);
    return signal;
}

}  // namespace bt
