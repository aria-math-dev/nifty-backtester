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

// The 32-bit Mersenne Twister, as std::mt19937 has it. Written out because the browser build has no
// standard library and the page has to draw the same samples as the program.
struct Mt19937 {
    unsigned state[624];
    int next = 624;

    explicit Mt19937(unsigned seed) {
        state[0] = seed;
        for (int i = 1; i < 624; ++i) {
            state[i] = 1812433253u * (state[i - 1] ^ (state[i - 1] >> 30)) + static_cast<unsigned>(i);
        }
    }

    unsigned operator()() {
        if (next == 624) {
            for (int i = 0; i < 624; ++i) {
                const unsigned y = (state[i] & 0x80000000u) | (state[(i + 1) % 624] & 0x7fffffffu);
                state[i] = state[(i + 397) % 624] ^ (y >> 1) ^ ((y & 1) ? 0x9908b0dfu : 0u);
            }
            next = 0;
        }
        unsigned y = state[next++];
        y ^= y >> 11;
        y ^= (y << 7) & 0x9d2c5680u;
        y ^= (y << 15) & 0xefc60000u;
        return y ^ (y >> 18);
    }
};

// Running totals of a series less its mean, and of their squares, so a whole block is added in one
// step. The series goes in twice, so a block that wraps past the end needs no special case, and it
// goes in less its mean, which keeps the subtraction accurate. sum and square hold 2n + 1 entries.
inline double running_totals(const double* x, int n, double* sum, double* square) {
    const double mean = mean_of(x, n);
    sum[0] = square[0] = 0;
    for (int i = 0; i < 2 * n; ++i) {
        const double v = x[i < n ? i : i - n] - mean;
        sum[i + 1] = sum[i] + v;
        square[i + 1] = square[i] + v * v;
    }
    return mean;
}

// sharpe_of worked out from such totals. tests.cpp checks that the two agree.
inline double sharpe_from(double sum, double square, double mean, int n, double per_year) {
    const double offset = sum / n;
    const double rest = square - sum * offset;
    const double deviation = __builtin_sqrt((rest > 0 ? rest : 0) / (n - 1));
    if (deviation <= 1e-12) return 0;
    return (mean + offset) / deviation * __builtin_sqrt(per_year);
}

inline void sort_ascending(double* x, int n) {
    for (int gap = n / 2; gap > 0; gap /= 2) {
        for (int i = gap; i < n; ++i) {
            const double v = x[i];
            int j = i;
            for (; j >= gap && x[j - gap] > v; j -= gap) x[j] = x[j - gap];
            x[j] = v;
        }
    }
}

struct Interval {
    double low = 0, high = 0;
};

// one setting for the program's report and the dashboard
constexpr int kBlockDays = 20, kResamples = 2000;
constexpr unsigned kSeed = 1;

// The middle 95% of a's Sharpe minus b's over rebuilt histories, made of blocks of days taken from
// random places, the same days for both series. work holds 4 * (2n + 1) entries, gaps resamples.
inline Interval sharpe_gap_range(const double* a, const double* b, int n, double per_year,
                                 double* work, double* gaps, int block = kBlockDays,
                                 int resamples = kResamples, unsigned seed = kSeed) {
    const int size = 2 * n + 1;
    double *sum_a = work, *square_a = work + size, *sum_b = work + 2 * size, *square_b = work + 3 * size;
    const double mean_a = running_totals(a, n, sum_a, square_a);
    const double mean_b = running_totals(b, n, sum_b, square_b);
    Mt19937 random(seed);
    for (int r = 0; r < resamples; ++r) {
        double x = 0, xx = 0, y = 0, yy = 0;
        for (int i = 0; i < n; i += block) {
            const int from = static_cast<int>(random() % static_cast<unsigned>(n));
            const int to = from + (block < n - i ? block : n - i);
            x += sum_a[to] - sum_a[from];
            xx += square_a[to] - square_a[from];
            y += sum_b[to] - sum_b[from];
            yy += square_b[to] - square_b[from];
        }
        gaps[r] = sharpe_from(x, xx, mean_a, n, per_year) - sharpe_from(y, yy, mean_b, n, per_year);
    }
    sort_ascending(gaps, resamples);
    const double last = resamples - 1;
    return {gaps[static_cast<int>(0.025 * last)], gaps[static_cast<int>(0.975 * last)]};
}

}  // namespace bt
