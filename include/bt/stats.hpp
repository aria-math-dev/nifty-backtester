#pragma once
#include <cstddef>
#include <vector>

namespace bt {

double standard_deviation(const std::vector<double>& values);

// Annualised Sharpe ratio of per-bar excess returns; 0 if they never vary.
double sharpe_ratio(const std::vector<double>& excess, double periods_per_year);

struct Interval {
    double low = 0, high = 0;
};

// 95% interval for Sharpe(a) - Sharpe(b) by circular block bootstrap. Both series are
// resampled on the same days, in blocks, so their correlation and short-run
// autocorrelation are kept.
Interval sharpe_difference(const std::vector<double>& a, const std::vector<double>& b,
                           double periods_per_year, std::size_t block = 20,
                           std::size_t resamples = 2000, unsigned seed = 1);

}  // namespace bt
