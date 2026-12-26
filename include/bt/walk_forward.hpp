#pragma once
#include <cstddef>
#include <memory>
#include <string>
#include <vector>

#include "bt/engine.hpp"

namespace bt {

struct SmaParams {
    int fast = 0;
    int slow = 0;
};

struct Fold {
    std::string fitted_on;  // date of the last bar used for fitting
    SmaParams params;
    double train_sharpe = 0;
};

// Every `refit` bars, picks the SMA pair with the best Sharpe over the previous
// `train` bars, then trades it on bars it has not seen. Because it is an ordinary
// Strategy, it can only ever fit on the past.
class WalkForwardSma : public Strategy {
public:
    WalkForwardSma(std::size_t train, std::size_t refit, std::vector<SmaParams> grid,
                   const Costs& costs);
    bool on_bar(const Bar& bar) override;
    const std::vector<Fold>& folds() const { return folds_; }

private:
    bool fit_and_signal();

    std::size_t train_, refit_, warmup_ = 0, seen_ = 0;
    std::vector<SmaParams> grid_;
    Costs costs_;
    std::vector<Bar> window_;  // the last `train_` bars
    std::unique_ptr<SmaCross> model_;
    std::vector<Fold> folds_;
};

}  // namespace bt
