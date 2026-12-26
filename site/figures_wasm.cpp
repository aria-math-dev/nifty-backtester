// Lets the dashboard call include/bt/figures.hpp. scripts/build_site.py compiles it.
#include "bt/figures.hpp"

namespace {

constexpr int kRoom = 20000;  // days, about 80 years; fixed so that nothing has to allocate
double value[kRoom], day[kRoom], plain[kRoom], excess[kRoom], fall[kRoom], out[7];

}  // namespace

extern "C" {

__attribute__((export_name("values"))) double* values() { return value; }

__attribute__((export_name("days"))) double* days() { return day; }

// n returns, so values and days must hold n + 1 entries
__attribute__((export_name("figures_of"))) double* figures_of(int n, double annual_rf) {
    bt::returns_of(value, day, n, annual_rf, plain, excess);
    const bt::Figures f = bt::figures(value, day, plain, excess, n);
    out[0] = f.total_return;
    out[1] = f.cagr;
    out[2] = f.volatility;
    out[3] = f.sharpe;
    out[4] = f.sortino;
    out[5] = f.calmar;
    out[6] = f.max_drawdown;
    return out;
}

__attribute__((export_name("falls_of"))) double* falls_of(int count) {
    bt::largest_fall(value, count, fall);
    return fall;
}

}  // extern "C"
