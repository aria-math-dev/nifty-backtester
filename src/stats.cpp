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

Interval sharpe_difference(const std::vector<double>& a, const std::vector<double>& b,
                           double periods_per_year, std::size_t block, std::size_t resamples,
                           unsigned seed) {
    const std::size_t n = a.size();
    if (n != b.size() || n < 2 || block == 0 || resamples == 0) {
        throw std::invalid_argument("bootstrap needs two series of equal length");
    }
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
