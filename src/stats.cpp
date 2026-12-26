#include "bt/stats.hpp"

#include <algorithm>
#include <cmath>
#include <random>
#include <stdexcept>

namespace bt {

double standard_deviation(const std::vector<double>& values) {
    if (values.size() < 2) return 0;
    const double count = static_cast<double>(values.size());
    double mean = 0;
    for (double v : values) mean += v;
    mean /= count;
    double squares = 0;
    for (double v : values) squares += (v - mean) * (v - mean);
    return std::sqrt(squares / (count - 1));
}

double sharpe_ratio(const std::vector<double>& excess, double periods_per_year) {
    const double deviation = standard_deviation(excess);
    if (deviation <= 1e-12) return 0;
    double mean = 0;
    for (double v : excess) mean += v;
    mean /= static_cast<double>(excess.size());
    return mean / deviation * std::sqrt(periods_per_year);
}

namespace {

double normal_cdf(double x) { return 0.5 * std::erfc(-x / std::sqrt(2.0)); }

double normal_quantile(double p) {
    double low = -10, high = 10;
    for (int i = 0; i < 80; ++i) {
        const double mid = (low + high) / 2;
        if (normal_cdf(mid) < p) {
            low = mid;
        } else {
            high = mid;
        }
    }
    return (low + high) / 2;
}

}  // namespace

// deflated Sharpe ratio, Bailey and Lopez de Prado (2014)
double probabilistic_sharpe(const std::vector<double>& excess, double periods_per_year,
                            double target) {
    if (excess.size() < 2 || periods_per_year <= 0) return 0;
    const double n = static_cast<double>(excess.size());
    double mean = 0, m2 = 0, m3 = 0, m4 = 0;
    for (double v : excess) mean += v / n;
    for (double v : excess) {
        const double d = v - mean;
        m2 += d * d / n;
        m3 += d * d * d / n;
        m4 += d * d * d * d / n;
    }
    if (m2 <= 1e-24) return 0;
    const double sr = mean / std::sqrt(m2);
    const double skew = m3 / std::pow(m2, 1.5);
    const double kurtosis = m4 / (m2 * m2);
    const double spread = 1 - skew * sr + (kurtosis - 1) / 4 * sr * sr;
    return normal_cdf((sr - target / std::sqrt(periods_per_year)) * std::sqrt(n - 1) /
                      std::sqrt(spread));
}

double expected_max_sharpe(const std::vector<double>& trial_sharpes) {
    if (trial_sharpes.size() < 2) return 0;
    const double n = static_cast<double>(trial_sharpes.size());
    const double euler = 0.5772156649015329;
    return standard_deviation(trial_sharpes) *
           ((1 - euler) * normal_quantile(1 - 1 / n) +
            euler * normal_quantile(1 - 1 / (n * std::exp(1.0))));
}

Interval sharpe_difference(const std::vector<double>& a, const std::vector<double>& b,
                           double periods_per_year, std::size_t block, std::size_t resamples,
                           unsigned seed) {
    const std::size_t n = a.size();
    if (n != b.size() || n < 2 || block == 0 || resamples == 0) {
        throw std::invalid_argument("bootstrap needs two series of equal length");
    }
    // block bootstrap: both series are resampled on the same days
    std::mt19937 rng(seed);
    std::vector<double> x(n), y(n), differences(resamples);
    for (double& difference : differences) {
        for (std::size_t i = 0; i < n;) {
            const std::size_t start = rng() % n;
            for (std::size_t k = 0; k < block && i < n; ++k, ++i) {
                x[i] = a[(start + k) % n];
                y[i] = b[(start + k) % n];
            }
        }
        difference = sharpe_ratio(x, periods_per_year) - sharpe_ratio(y, periods_per_year);
    }
    std::sort(differences.begin(), differences.end());
    const double last = static_cast<double>(resamples - 1);
    return {differences[static_cast<std::size_t>(0.025 * last)],
            differences[static_cast<std::size_t>(0.975 * last)]};
}

}  // namespace bt
