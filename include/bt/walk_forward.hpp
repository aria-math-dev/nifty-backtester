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
    std::string fitted_on;
    SmaParams params;
    double train_sharpe = 0;
};

class WalkForwardSma : public Strategy {
public:
    WalkForwardSma(std::size_t train, std::size_t refit, std::vector<SmaParams> grid,
                   const Costs& costs);
    double on_bar(const Bar& bar) override;
    const std::vector<Fold>& folds() const { return folds_; }

private:
    double fit_and_signal();

    std::size_t train_, refit_, warmup_ = 0, seen_ = 0;
    std::vector<SmaParams> grid_;
    Costs costs_;
    std::vector<Bar> window_;
    std::unique_ptr<SmaCross> model_;
    std::vector<Fold> folds_;
};

}  // namespace bt
