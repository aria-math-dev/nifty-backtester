#pragma once
// The one definition of the performance figures. The program and the dashboard are both built
// from this file (the dashboard through site/figures_wasm.cpp), so it includes nothing.
//
// value[0..n] is the money at the start and after each of n days; day[0..n] are their day numbers.
// A figure that cannot be worked out is NaN.

namespace bt {

constexpr double kDaysPerYear = 365.25;

inline double growth_over(double annual_rate, double days) {
    return __builtin_pow(1 + annual_rate, days / kDaysPerYear);
}

// A power is slow and two prices are nearly always a few days apart, so those few are kept.
struct KeptGrowth {
    double annual_rate;
    double kept[8] = {};

    double over(double days) {
        const int gap = static_cast<int>(days);
        if (gap != days || gap < 0 || gap >= 8) return growth_over(annual_rate, days);
        if (kept[gap] == 0) kept[gap] = growth_over(annual_rate, days);
        return kept[gap];
    }
};

// plain and excess each get n returns, excess being what was earned above the risk-free rate
inline void returns_of(const double* value, const double* day, int n, double annual_rf,
                       double* plain, double* excess) {
    KeptGrowth risk_free{annual_rf};
    for (int i = 0; i < n; ++i) {
        plain[i] = value[i + 1] / value[i] - 1.0;
        excess[i] = plain[i];
        if (annual_rf != 0) excess[i] -= risk_free.over(day[i + 1] - day[i]) - 1.0;
    }
}

inline double mean_of(const double* x, int n) {
    double sum = 0;
    for (int i = 0; i < n; ++i) sum += x[i];
    return sum / n;
}

// for callers that have the mean already
inline double deviation_around(const double* x, int n, double mean) {
    if (n < 2) return 0;
    double squares = 0;
    for (int i = 0; i < n; ++i) squares += (x[i] - mean) * (x[i] - mean);
    return __builtin_sqrt(squares / (n - 1));
}

inline double sample_deviation(const double* x, int n) {
    return n < 2 ? 0 : deviation_around(x, n, mean_of(x, n));
}

inline double sharpe_of(const double* excess, int n, double per_year) {
    const double mean = n < 2 ? 0 : mean_of(excess, n);
    const double deviation = deviation_around(excess, n, mean);
    if (deviation <= 1e-12) return __builtin_nan("");
    return mean / deviation * __builtin_sqrt(per_year);
}

// Returns the largest fall from a peak. If fall is given, it gets each day's distance below
// the highest value so far (zero or negative).
inline double largest_fall(const double* value, int count, double* fall) {
    double peak = value[0], worst = 0;
    for (int i = 0; i < count; ++i) {
        if (value[i] > peak) peak = value[i];
        const double below = value[i] / peak - 1.0;
        if (fall) fall[i] = below;
        if (-below > worst) worst = -below;
    }
    return worst;
}

struct Figures {
    double total_return, cagr, volatility, sharpe, sortino, calmar, max_drawdown;
};

inline Figures figures(const double* value, const double* day, const double* plain,
                       const double* excess, int n) {
    const double unknown = __builtin_nan("");
    Figures f{0, unknown, unknown, unknown, unknown, unknown, 0};
    if (n < 1) return f;
    f.total_return = value[n] / value[0] - 1.0;
    f.max_drawdown = largest_fall(value, n + 1, nullptr);
    const double years = (day[n] - day[0]) / kDaysPerYear;
    if (years <= 0 || n < 2) return f;

    const double per_year = n / years;
    f.cagr = __builtin_pow(value[n] / value[0], 1 / years) - 1.0;
    f.volatility = sample_deviation(plain, n) * __builtin_sqrt(per_year);
    f.sharpe = sharpe_of(excess, n, per_year);

    double downside = 0;
    for (int i = 0; i < n; ++i) {
        if (excess[i] < 0) downside += excess[i] * excess[i];
    }
    downside = __builtin_sqrt(downside / n);
    if (downside > 1e-12) f.sortino = mean_of(excess, n) / downside * __builtin_sqrt(per_year);
    if (f.max_drawdown > 1e-12) f.calmar = f.cagr / f.max_drawdown;
    return f;
}

}  // namespace bt
