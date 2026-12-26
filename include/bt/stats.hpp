#pragma once
#include <cstddef>
#include <vector>

namespace bt {

double standard_deviation(const std::vector<double>& values);

double sharpe_ratio(const std::vector<double>& excess, double periods_per_year);

double probabilistic_sharpe(const std::vector<double>& excess, double periods_per_year,
                            double target);

double expected_max_sharpe(const std::vector<double>& trial_sharpes);

struct Interval {
    double low = 0, high = 0;
};

Interval sharpe_difference(const std::vector<double>& a, const std::vector<double>& b,
                           double periods_per_year, std::size_t block = 20,
                           std::size_t resamples = 2000, unsigned seed = 1);

}  // namespace bt
