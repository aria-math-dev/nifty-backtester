#include "bt/stats.hpp"

#include <algorithm>
#include <cmath>
#include <random>
#include <stdexcept>

#include "bt/figures.hpp"

namespace bt {

double standard_deviation(const std::vector<double>& values) {
    return sample_deviation(values.data(), static_cast<int>(values.size()));
}

double sharpe_ratio(const std::vector<double>& excess, double periods_per_year) {
    const double sharpe =
        sharpe_of(excess.data(), static_cast<int>(excess.size()), periods_per_year);
    if (std::isnan(sharpe)) return 0;
    return sharpe;
}

namespace {

// Running totals of a series and of its squares, so a whole block is added in one step. The series
// goes in twice, so a block that wraps past the end needs no special case, and it goes in less its
// mean, which keeps the subtraction below accurate.
struct Totals {
    double mean = 0;
    std::vector<double> sum{0}, square{0};

    explicit Totals(const std::vector<double>& values) {
        const std::size_t n = values.size();
        for (double v : values) mean += v / static_cast<double>(n);
        for (std::size_t i = 0; i < 2 * n; ++i) {
            const double v = values[i % n] - mean;
            sum.push_back(sum.back() + v);
            square.push_back(square.back() + v * v);
        }
    }
};

// The Sharpe ratio of figures.hpp, worked out from totals. tests.cpp checks that the two agree.
double sharpe_from(double sum, double square, double mean, std::size_t n, double periods_per_year) {
    const double count = static_cast<double>(n);
    const double offset = sum / count;
    const double deviation = std::sqrt(std::max(0.0, square - sum * offset) / (count - 1));
    if (deviation <= 1e-12) return 0;
    return (mean + offset) / deviation * std::sqrt(periods_per_year);
}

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
    const Totals first(a), second(b);
    std::vector<double> differences(resamples);
    for (double& difference : differences) {
        double x = 0, xx = 0, y = 0, yy = 0;
        for (std::size_t i = 0; i < n; i += block) {
            const std::size_t from = rng() % n;
            const std::size_t to = from + std::min(block, n - i);
            x += first.sum[to] - first.sum[from];
            xx += first.square[to] - first.square[from];
            y += second.sum[to] - second.sum[from];
            yy += second.square[to] - second.square[from];
        }
        difference = sharpe_from(x, xx, first.mean, n, periods_per_year) -
                     sharpe_from(y, yy, second.mean, n, periods_per_year);
    }
    std::sort(differences.begin(), differences.end());
    const double last = static_cast<double>(resamples - 1);
    return {differences[static_cast<std::size_t>(0.025 * last)],
            differences[static_cast<std::size_t>(0.975 * last)]};
}

}  // namespace bt
