#pragma once
#include <cstddef>
#include <vector>

#include "bt/figures.hpp"

namespace bt {

double standard_deviation(const std::vector<double>& values);

double sharpe_ratio(const std::vector<double>& excess, double periods_per_year);

double probabilistic_sharpe(const std::vector<double>& excess, double periods_per_year,
                            double target);

double expected_max_sharpe(const std::vector<double>& trial_sharpes);

Interval sharpe_difference(const std::vector<double>& a, const std::vector<double>& b,
                           double periods_per_year, std::size_t block = kBlockDays,
                           std::size_t resamples = kResamples, unsigned seed = kSeed);

}  // namespace bt
