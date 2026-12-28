#pragma once
#include <map>
#include <string>
#include <utility>
#include <vector>

namespace bt {

// A multi-share simulator. Orders decided after one day's close are filled at the next open,
// in whole shares, with Indian charges, capital gains tax and liquidity limits.

// Values that changed over the years: the one in force on a date is the last dated on or before it.
class Schedule {
public:
    void add(const std::string& from, const std::string& name, double value);
    double at(const std::string& name, const std::string& date) const;  // 0 if nothing is dated yet
    static Schedule load(const std::string& path);                      // from,name,value[,source]

private:
    std::map<std::string, std::map<std::string, double>> values_;
};

struct Quote {
    bool traded = false;
    double open = 0, high = 0, low = 0, close = 0, volume = 0;
    double factor = 1;    // shares held after this morning's split or bonus, per share held
    double dividend = 0;  // rupees per share held before it
};

struct Market {
    std::vector<std::string> dates;
    std::vector<std::string> symbols;
    std::vector<std::vector<Quote>> quotes;  // quotes[symbol][date]
    // columns: date,symbol,open,high,low,close,volume,factor,dividend
    static Market load(const std::string& path);
};

// signal date -> shares wanted and the fraction of equity for each
using Targets = std::map<std::string, std::vector<std::pair<std::string, double>>>;
Targets load_targets(const std::string& path);  // date,symbol,weight ("CASH" holds nothing)

struct PortfolioConfig {
    double capital = 1000000;
    bool tax = false;
    double turnover_limit = 1.0;  // largest one-way turnover at one rebalance, as a share of equity
    double min_trade = 0.0;       // skip changes smaller than this share of equity
    double drawdown_limit = 0.0;  // cut targets while the fall from the peak is deeper than this; 0 = off
    double drawdown_scale = 0.5;
    double cost_multiplier = 1.0;  // for stress tests
    double cash_rate = 0.0;        // annual interest on idle cash
    int stale_days = 10;           // a share unquoted this long is cashed out at its last close
    std::string start, end;        // optional date limits
};

struct Fill {
    std::string date, symbol;
    bool is_buy = false;
    double shares = 0, price = 0, value = 0, charges = 0;
};

struct PortfolioDay {
    std::string date;
    double equity = 0, cash = 0, invested = 0;  // invested: share of equity held in shares
};

struct Position {
    std::string symbol;
    double shares = 0, price = 0, value = 0;  // price is the last close
};

struct PortfolioResult {
    std::vector<PortfolioDay> days;
    std::vector<Fill> fills;
    std::map<std::string, double> costs;  // rupees by kind, spread and impact included
    double tax_paid = 0, dividends = 0, traded = 0;
    double value_if_sold = 0;  // final equity after selling everything and paying what is due
    int blocked = 0;           // orders cut by a limit, a halt or a locked price
    std::vector<Position> positions;  // held after the last day
};

PortfolioResult run_portfolio(const Market& market, const Targets& targets, const Schedule& schedule,
                              const PortfolioConfig& config);

// writes equity.csv, trades.csv, holdings.csv and summary.csv into an existing folder
void write_portfolio(const PortfolioResult& result, const std::string& folder);

int run_portfolio_cli(const std::vector<std::string>& args);

}  // namespace bt
