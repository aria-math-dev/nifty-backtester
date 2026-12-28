#include <cmath>
#include <cstddef>
#include <cstdio>
#include <fstream>
#include <string>
#include <vector>

#include "bt/portfolio.hpp"

namespace {

int failures = 0;

void check(bool ok, const char* what) {
    if (!ok) {
        std::printf("FAIL: %s\n", what);
        ++failures;
    }
}

bool near(double a, double b, double slack = 1e-6) { return std::fabs(a - b) < slack; }

// Consecutive January 2020 weekdays are enough here.
const std::vector<std::string> kDates = {"2020-01-01", "2020-01-02", "2020-01-03", "2020-01-06",
                                         "2020-01-07", "2020-01-08", "2020-01-09", "2020-01-10"};

// one share per list of closes; open is the previous close unless set afterwards
bt::Market market(const std::vector<std::vector<double>>& closes, std::vector<std::string> dates = kDates) {
    bt::Market m;
    m.dates = std::move(dates);
    for (std::size_t s = 0; s < closes.size(); ++s) {
        m.symbols.push_back(std::string(1, static_cast<char>('A' + s)));
        std::vector<bt::Quote> row(m.dates.size());
        for (std::size_t d = 0; d < closes[s].size() && d < m.dates.size(); ++d) {
            const double close = closes[s][d];
            const double open = d > 0 ? closes[s][d - 1] : close;
            row[d] = {close > 0, open, std::fmax(open, close) * 1.001, std::fmin(open, close) * 0.999,
                      close, 1e9, 1.0, 0.0};
        }
        m.quotes.push_back(row);
    }
    return m;
}

bt::PortfolioConfig small() {
    bt::PortfolioConfig c;
    c.capital = 100000;
    return c;
}

void schedule_picks_the_value_in_force() {
    bt::Schedule s;
    s.add("2018-04-01", "rate", 0.10);
    s.add("2024-07-23", "rate", 0.125);
    check(s.at("rate", "2018-03-31") == 0, "nothing before the first date");
    check(s.at("rate", "2024-07-22") == 0.10, "old value up to the day before");
    check(s.at("rate", "2024-07-23") == 0.125, "new value from its date");
    check(s.at("other", "2024-07-23") == 0, "unknown names are zero");
}

void fills_at_the_next_open() {
    bt::Market m = market({{100, 110, 120, 130}}, {kDates.begin(), kDates.begin() + 4});
    m.quotes[0][1].open = 105;
    const auto r = bt::run_portfolio(m, {{"2020-01-01", {{"A", 1.0}}}}, {}, small());
    check(r.fills.size() == 1 && r.fills[0].date == "2020-01-02", "filled the day after the signal");
    check(!r.fills.empty() && r.fills[0].price == 105, "at that day's open, not the signal close");
    check(!r.fills.empty() && r.fills[0].shares == 952, "sized from the signal close, cut to the cash");
    check(r.days.size() == 4 && r.days[0].equity == 100000, "nothing happens on the signal day");
}

void later_prices_never_change_earlier_days() {
    const std::vector<double> path = {100, 104, 99, 103, 108, 90, 95, 101};
    const bt::Targets t = {{"2020-01-01", {{"A", 0.5}}}, {"2020-01-03", {{"A", 1.0}}},
                           {"2020-01-07", {}}};
    const auto full = bt::run_portfolio(market({path}), t, {}, small());
    for (std::size_t cut = 2; cut < path.size(); ++cut) {
        const auto length = static_cast<std::ptrdiff_t>(cut);
        const std::vector<double> head(path.begin(), path.begin() + length);
        const std::vector<std::string> dates(kDates.begin(), kDates.begin() + length);
        const auto part = bt::run_portfolio(market({head}, dates), t, {}, small());
        for (std::size_t d = 0; d < cut; ++d) check(near(part.days[d].equity, full.days[d].equity), "prefix equal");
    }
}

void split_and_dividend_are_counted_once() {
    bt::Market m = market({{100, 100, 50, 50}}, {kDates.begin(), kDates.begin() + 4});
    m.quotes[0][2] = {true, 50, 50.1, 49.9, 50, 1e9, 2.0, 0.0};
    m.quotes[0][3].dividend = 3;
    const auto r = bt::run_portfolio(m, {{"2020-01-01", {{"A", 1.0}}}}, {}, small());
    check(near(r.days[2].equity, 100000), "a 2 for 1 split changes nothing");
    check(near(r.days[3].equity, 100000 + 2000 * 3), "the dividend arrives on the new share count");
    check(near(r.dividends, 6000), "and is counted once");
}

bt::Schedule charges() {
    bt::Schedule s;
    s.add("2000-01-01", "brokerage_bps", 3);
    s.add("2000-01-01", "brokerage_cap", 20);
    s.add("2000-01-01", "stt_buy_bps", 10);
    s.add("2000-01-01", "stt_sell_bps", 10);
    s.add("2000-01-01", "exchange_bps", 0.3);
    s.add("2000-01-01", "sebi_bps", 0.01);
    s.add("2000-01-01", "stamp_buy_bps", 1.5);
    s.add("2000-01-01", "gst_rate", 0.18);
    s.add("2000-01-01", "dp_charge", 13.5);
    s.add("2000-01-01", "spread_bps", 5);
    return s;
}

void charges_are_added_line_by_line() {
    bt::Market m = market({{100, 100, 100, 100}}, {kDates.begin(), kDates.begin() + 4});
    const bt::Targets t = {{"2020-01-01", {{"A", 0.5}}}, {"2020-01-02", {}}};
    const auto r = bt::run_portfolio(m, t, charges(), small());
    check(r.fills.size() == 2, "one buy and one sell");
    const double buy = 500 * 100.05, sell = 500 * 99.95;
    check(near(r.fills[0].price, 100.05) && near(r.fills[1].price, 99.95), "half the spread each way");
    check(near(r.costs.at("stt"), (buy + sell) * 0.001), "STT both sides");
    check(near(r.costs.at("stamp"), buy * 0.00015), "stamp duty on the buy only");
    check(near(r.costs.at("brokerage"), (buy + sell) * 0.0003), "0.03% under the 20 rupee cap");
    const double base = r.costs.at("brokerage") + r.costs.at("exchange") + r.costs.at("sebi");
    check(near(r.costs.at("gst"), 0.18 * (base + 13.5)), "GST on fees, not on STT or stamp duty");
    check(near(r.costs.at("dp"), 13.5), "depository charge per share sold per day");
    check(near(r.costs.at("spread"), 500 * 0.05 * 2), "spread cost is reported");
}

bt::Schedule taxes() {
    bt::Schedule s;
    s.add("2000-01-01", "stcg_rate", 0.15);
    s.add("2024-07-23", "stcg_rate", 0.20);
    s.add("2000-01-01", "ltcg_rate", 0.0);
    s.add("2018-04-01", "ltcg_rate", 0.10);
    s.add("2018-04-01", "ltcg_exempt", 1000);
    s.add("2000-01-01", "cess", 0.04);
    return s;
}

// buy on the second date, sell on the fourth, then walk into the next financial year
double tax_for(const std::vector<std::string>& dates, double sell_at) {
    bt::Market m = market({{100, 100, sell_at, sell_at, sell_at}}, dates);
    const bt::Targets t = {{dates[0], {{"A", 0.5}}}, {dates[2], {}}};
    bt::PortfolioConfig c = small();
    c.tax = true;
    return bt::run_portfolio(m, t, taxes(), c).tax_paid;
}

void capital_gains_follow_the_dates() {
    const double gain = 500 * 20.0;  // bought 500 at 100, sold at 120
    check(near(tax_for({"2020-01-01", "2020-01-02", "2020-01-03", "2020-01-06", "2020-04-01"}, 120),
               gain * 0.15 * 1.04), "short term before July 2024");
    check(near(tax_for({"2024-08-01", "2024-08-02", "2024-08-05", "2024-08-06", "2025-04-01"}, 120),
               gain * 0.20 * 1.04), "short term after July 2024");
    check(near(tax_for({"2019-01-01", "2019-01-02", "2020-02-03", "2020-02-04", "2020-04-01"}, 120),
               (gain - 1000) * 0.10 * 1.04), "held over a year: long term, above the exemption");
    check(near(tax_for({"2020-01-01", "2020-01-02", "2020-01-03", "2020-01-06", "2020-04-01"}, 80), 0),
          "no tax on a loss");
}

// lose 10000 in one financial year (500 shares, 100 to 80), then buy 562 at 80 the next
bt::PortfolioResult two_years(double second_sale) {
    const std::vector<std::string> dates = {"2020-01-01", "2020-01-02", "2020-01-03", "2020-01-06",
                                            "2020-05-01", "2020-05-04", "2020-05-05", "2020-05-06",
                                            "2021-04-01"};
    bt::Market m = market({{100, 100, 80, 80, 80, 80, second_sale, second_sale, second_sale}}, dates);
    const bt::Targets t = {{dates[0], {{"A", 0.5}}}, {dates[2], {}},
                           {dates[4], {{"A", 0.5}}}, {dates[6], {}}};
    bt::PortfolioConfig c = small();
    c.tax = true;
    return bt::run_portfolio(m, t, taxes(), c);
}

void losses_carry_into_later_years() {
    const auto covered = two_years(97);  // gain 562 x 17 = 9554, below the earlier loss
    check(covered.fills.size() == 4, "two round trips");
    check(near(covered.tax_paid, 0), "the earlier loss covers the later gain");
    check(near(two_years(100).tax_paid, (562 * 20 - 10000) * 0.15 * 1.04), "only the excess is taxed");
}

void tax_rules_are_those_of_the_year_being_taxed() {
    // a dividend paid before the tax on dividends began, settled after it began
    bt::Market m = market({{100, 100, 100, 100}}, {"2020-03-27", "2020-03-30", "2020-03-31", "2020-04-01"});
    m.quotes[0][2].dividend = 10;
    bt::Schedule s = taxes();
    s.add("2020-04-01", "dividend_tax_rate", 0.3);
    bt::PortfolioConfig c = small();
    c.tax = true;
    const auto r = bt::run_portfolio(m, {{"2020-03-27", {{"A", 1.0}}}}, s, c);
    check(near(r.dividends, 10000), "the dividend arrived");
    check(near(r.tax_paid, 0), "and was not taxed by a later rule");
}

void liquidity_and_locked_prices_limit_fills() {
    bt::Market m = market({{100, 100, 100, 100}}, {kDates.begin(), kDates.begin() + 4});
    for (auto& q : m.quotes[0]) q.volume = 1000;
    bt::Schedule s;
    s.add("2000-01-01", "participation", 0.1);
    auto r = bt::run_portfolio(m, {{"2020-01-01", {{"A", 1.0}}}}, s, small());
    check(r.fills.size() == 1 && r.fills[0].shares == 100, "a tenth of average volume");
    check(r.blocked == 1, "and the cut is counted");

    m = market({{100, 110, 110, 110}}, {kDates.begin(), kDates.begin() + 4});
    m.quotes[0][1] = {true, 110, 110, 110, 110, 1e9, 1, 0};  // locked at the upper limit all day
    r = bt::run_portfolio(m, {{"2020-01-01", {{"A", 1.0}}}}, {}, small());
    check(r.fills.empty() && r.blocked == 1, "cannot buy a share locked at its upper limit");
}

void impact_grows_with_the_size_of_the_order() {
    const std::vector<double> path = {100, 102, 100, 102, 100, 102, 100, 100};
    bt::Market m = market({path});
    for (auto& q : m.quotes[0]) q.volume = 100000;
    bt::Schedule s;
    s.add("2000-01-01", "impact_coef", 1.0);
    bt::PortfolioConfig big = small();
    big.capital = 1000000;
    const bt::Targets t = {{"2020-01-08", {{"A", 1.0}}}};
    const auto little = bt::run_portfolio(m, t, s, small());
    const auto large = bt::run_portfolio(m, t, s, big);
    check(!little.fills.empty() && !large.fills.empty(), "both filled");
    if (little.fills.empty() || large.fills.empty()) return;
    check(large.fills[0].price > little.fills[0].price && little.fills[0].price > 100,
          "a bigger order pays more");
}

void turnover_and_drawdown_limits() {
    bt::Market m = market({{100, 100, 100, 100}}, {kDates.begin(), kDates.begin() + 4});
    bt::PortfolioConfig c = small();
    c.turnover_limit = 0.25;
    auto r = bt::run_portfolio(m, {{"2020-01-01", {{"A", 1.0}}}}, {}, c);
    check(!r.fills.empty() && r.fills[0].shares == 500, "one-way turnover of 25% is half the order");

    m = market({{100, 100, 70, 70, 70}}, {kDates.begin(), kDates.begin() + 5});
    c = small();
    c.drawdown_limit = 0.2;
    c.drawdown_scale = 0.5;
    r = bt::run_portfolio(m, {{"2020-01-01", {{"A", 1.0}}}, {"2020-01-06", {{"A", 1.0}}}}, {}, c);
    check(!r.days.empty() && near(r.days.back().invested, 0.5, 0.01), "half invested after a 30% fall");
}

void shares_that_stop_trading_are_cashed_out() {
    std::vector<std::string> dates = kDates;
    bt::Market m = market({{100, 100, 90}, {50, 50, 50, 50, 50, 50, 50, 50}}, dates);
    bt::PortfolioConfig c = small();
    c.stale_days = 3;
    const auto r = bt::run_portfolio(m, {{"2020-01-01", {{"A", 1.0}}}}, {}, c);
    check(r.fills.size() == 2 && !r.fills.back().is_buy && r.fills.back().price == 90,
          "sold at the last close");
    check(!r.days.empty() && near(r.days.back().invested, 0), "nothing left in shares");
}

void selling_up_at_the_end_costs_something() {
    bt::Market m = market({{100, 100, 120, 120}}, {kDates.begin(), kDates.begin() + 4});
    bt::PortfolioConfig c = small();
    c.tax = true;
    bt::Schedule s = taxes();
    s.add("2000-01-01", "stt_sell_bps", 10);
    const auto r = bt::run_portfolio(m, {{"2020-01-01", {{"A", 1.0}}}}, s, c);
    check(r.tax_paid == 0, "nothing is due yet");
    check(near(r.value_if_sold, 120000 - 120.0 - 20000 * 0.15 * 1.04, 1e-3),
          "but selling would cost STT and tax");
}

void files_load_and_results_are_written() {
    const std::string folder = ".";
    std::ofstream("pf_prices.csv") << "date,symbol,open,high,low,close,volume,factor,dividend\n"
                                      "2020-01-02,B,50,51,49,50,1000,1,0\n"
                                      "2020-01-01,A,100,101,99,100,1000,1,0\n"
                                      "2020-01-02,A,100,101,99,100,1000,1,0\n";
    std::ofstream("pf_targets.csv") << "date,symbol,weight\n2020-01-01,A,0.4\n2020-01-01,B,0.1\n";
    std::ofstream("pf_costs.csv") << "from,name,value,source\n2000-01-01,stt_buy_bps,10,test\n";
    const bt::Market m = bt::Market::load("pf_prices.csv");
    check(m.dates.size() == 2 && m.symbols.size() == 2 && !m.quotes[1][0].traded, "rows in any order");
    const int code = bt::run_portfolio_cli({"--prices", "pf_prices.csv", "--targets", "pf_targets.csv",
                                            "--costs", "pf_costs.csv", "--out", folder, "--tax",
                                            "--capital", "100000"});
    check(code == 0, "command runs");
    std::ifstream summary("summary.csv"), equity("equity.csv"), trades("trades.csv");
    check(summary.good() && equity.good() && trades.good(), "three files written");
    check(bt::run_portfolio_cli({"--prices", "nowhere.csv"}) != 0, "a missing file is an error");
    check(bt::run_portfolio_cli({"--nonsense"}) != 0, "an unknown option is an error");
    for (const char* name : {"pf_prices.csv", "pf_targets.csv", "pf_costs.csv", "summary.csv",
                             "equity.csv", "trades.csv"}) {
        std::remove(name);
    }
}

void two_assets_share_one_cash_balance() {
    // 400 A and 800 B cost 80,000 plus 80. Sell both next morning for 84,000 less 84.
    const auto m = market({{100, 110, 300}, {50, 50, 400}}, {kDates.begin(), kDates.begin() + 3});
    bt::Schedule fees;
    fees.add(kDates[0], "stt_buy_bps", 10);
    fees.add(kDates[0], "stt_sell_bps", 10);
    const auto r = bt::run_portfolio(m, {{kDates[0], {{"A", 0.4}, {"B", 0.4}}}, {kDates[1], {}}}, fees, small());
    check(r.fills.size() == 4 && r.positions.empty(), "two buys and two sales");
    check(near(r.days[1].cash, 19920, 0.005) && near(r.days[1].equity, 103920, 0.005), "shared cash and marks");
    check(near(r.days[2].cash, 103836, 0.005) && near(r.days[2].equity, 103836, 0.005), "final cash after fees");
}

void invalid_input_is_rejected() {
    const auto run = []() {
        return bt::run_portfolio_cli({"--prices", "bad_prices.csv", "--targets", "bad_targets.csv",
                                      "--costs", "empty_schedule.csv", "--out", "."});
    };
    std::ofstream("empty_schedule.csv") << "from,name,value\n";
    std::ofstream("bad_prices.csv") << "date,symbol,open,high,low,close,volume,factor,dividend\n";
    std::ofstream("bad_targets.csv") << "date,symbol,weight\n2020-01-01,A,0.2\n2020-01-01,A,0.3\n";
    check(run() != 0, "empty prices");
    std::ofstream("bad_prices.csv", std::ios::app) << "2020-01-01,A,10,10,10,10,100,1,0\n";
    check(run() != 0, "duplicate weights");
    std::ofstream("bad_targets.csv") << "date,symbol,weight\n";
    check(run() == 0, "cash only with no targets");
    std::ofstream("bad_prices.csv", std::ios::app) << "2020-01-01,A,10,10,10,10,100,1,0\n";
    check(run() != 0, "duplicate prices");
    for (const char* path : {"bad_targets.csv", "bad_prices.csv", "empty_schedule.csv", "holdings.csv",
                             "summary.csv", "equity.csv", "trades.csv"}) {
        std::remove(path);
    }
}

void reports_what_is_still_held() {
    const auto r = bt::run_portfolio(market({{100, 110, 120}, {50, 50, 50}}, {kDates.begin(), kDates.begin() + 3}),
                                     {{"2020-01-01", {{"A", 0.5}}}}, {}, small());
    check(r.positions.size() == 1 && r.positions[0].symbol == "A", "only what is held");
    check(!r.positions.empty() && r.positions[0].shares == 500 && r.positions[0].price == 120 &&
              near(r.positions[0].value, 60000),
          "shares at the last close");
    check(near(r.days.back().equity, r.days.back().cash + 60000), "cash plus holdings is the equity");
}

}  // namespace

int main() {
    schedule_picks_the_value_in_force();
    fills_at_the_next_open();
    later_prices_never_change_earlier_days();
    split_and_dividend_are_counted_once();
    charges_are_added_line_by_line();
    capital_gains_follow_the_dates();
    losses_carry_into_later_years();
    tax_rules_are_those_of_the_year_being_taxed();
    liquidity_and_locked_prices_limit_fills();
    impact_grows_with_the_size_of_the_order();
    turnover_and_drawdown_limits();
    shares_that_stop_trading_are_cashed_out();
    selling_up_at_the_end_costs_something();
    reports_what_is_still_held();
    two_assets_share_one_cash_balance();
    invalid_input_is_rejected();
    files_load_and_results_are_written();
    if (failures) {
        std::printf("%d checks failed\n", failures);
        return 1;
    }
    std::printf("all portfolio tests passed\n");
    return 0;
}
