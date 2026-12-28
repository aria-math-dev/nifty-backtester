#include "bt/portfolio.hpp"

#include <algorithm>
#include <cmath>
#include <deque>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <numeric>
#include <set>
#include <stdexcept>

#include "bt/bar.hpp"

namespace bt {
namespace {

constexpr std::size_t kWindow = 20;     // days used for average volume and volatility
constexpr double kLockedMove = 0.045;   // a range-less day this far from yesterday cannot be traded

// Reads the named columns of a CSV file, in the order asked for.
template <typename Consumer>
void each_row(const std::string& path, const std::vector<std::string>& names, Consumer consume) {
    std::ifstream file(path);
    if (!file) throw std::runtime_error("cannot open " + path);
    std::string line;
    if (!std::getline(file, line)) throw std::runtime_error(path + " is empty");
    const std::vector<std::string> header = split_fields(line);
    std::vector<std::size_t> column;
    for (const std::string& name : names) {
        const auto found = std::find(header.begin(), header.end(), name);
        if (found == header.end()) {
            throw std::runtime_error(std::string(path).append(": missing column ").append(name));
        }
        column.push_back(static_cast<std::size_t>(found - header.begin()));
    }
    std::vector<std::string> row;
    row.reserve(column.size());
    while (std::getline(file, line)) {
        const std::vector<std::string> fields = split_fields(line);
        if (fields.empty()) continue;
        row.clear();
        for (const std::size_t i : column) {
            if (i >= fields.size()) {
                throw std::runtime_error(std::string(path).append(": short line: ").append(line));
            }
            row.push_back(fields[i]);
        }
        consume(row);
    }
    if (file.bad()) throw std::runtime_error("read error in " + path);
}

double number(const std::string& text, double lowest, const std::string& what) {
    std::size_t used = 0;
    double value = 0;
    try {
        value = std::stod(text, &used);
    } catch (const std::exception&) {
        used = 0;
    }
    if (used == 0 || used != text.size() || !std::isfinite(value) || value < lowest) {
        throw std::runtime_error("bad " + what + " '" + text + "'");
    }
    return value;
}

// the Indian financial year starts in April
int financial_year(const std::string& date) {
    return std::stoi(date.substr(0, 4)) - (date.substr(5, 2) < "04" ? 1 : 0);
}

struct Lot {
    int day = 0;
    double shares = 0, unit_cost = 0;
};

struct Holding {
    double shares = 0;
    std::deque<Lot> lots;
    double last_close = 0;  // restated for splits and bonuses
    int missed = 0;
    std::deque<double> volumes, returns;  // of earlier days only
};

struct Gain {
    double amount = 0, rate = 0;
};

struct TaxBook {
    std::vector<Gain> short_term, long_term;
    double short_carry = 0, long_carry = 0, dividends = 0;
};

// takes from `pool` against the gains, highest rate first
void set_off(double& pool, std::vector<Gain>& gains) {
    for (Gain& g : gains) {
        const double take = std::min(pool, g.amount);
        g.amount -= take;
        pool -= take;
    }
}

// Tax for one financial year. Losses left over are written back into the book.
double settle(TaxBook& book, const Schedule& schedule, const std::string& date) {
    double short_loss = book.short_carry, long_loss = book.long_carry;
    const auto keep_gains = [](std::vector<Gain>& gains, double& loss) {
        std::vector<Gain> positive;
        for (const Gain& g : gains) {
            if (g.amount < 0) loss -= g.amount;
            if (g.amount > 0) positive.push_back(g);
        }
        std::stable_sort(positive.begin(), positive.end(),
                         [](const Gain& a, const Gain& b) { return a.rate > b.rate; });
        gains = positive;
    };
    keep_gains(book.short_term, short_loss);
    keep_gains(book.long_term, long_loss);
    set_off(short_loss, book.short_term);  // a short-term loss offsets either kind
    set_off(short_loss, book.long_term);
    set_off(long_loss, book.long_term);  // a long-term loss only long-term gains
    double exempt = schedule.at("ltcg_exempt", date);
    set_off(exempt, book.long_term);

    double tax = 0;
    for (const Gain& g : book.short_term) tax += g.amount * g.rate;
    for (const Gain& g : book.long_term) tax += g.amount * g.rate;
    tax *= 1 + schedule.at("cess", date);
    tax += book.dividends * schedule.at("dividend_tax_rate", date);

    book = TaxBook{{}, {}, short_loss, long_loss, 0};
    return tax;
}

double mean(const std::deque<double>& values) {
    if (values.empty()) return 0;
    return std::accumulate(values.begin(), values.end(), 0.0) / static_cast<double>(values.size());
}

double spread_of(const std::deque<double>& values) {
    if (values.size() < 2) return 0;
    const double middle = mean(values);
    double sum = 0;
    for (const double v : values) sum += (v - middle) * (v - middle);
    return std::sqrt(sum / static_cast<double>(values.size() - 1));
}

class Simulator {
public:
    Simulator(const Market& market, const Targets& targets, const Schedule& schedule, const PortfolioConfig& config)
        : market_(market), targets_(targets), schedule_(schedule), config_(config),
          held_(market.symbols.size()), cash_(config.capital), equity_(config.capital), peak_(config.capital) {
        for (std::size_t s = 0; s < market.symbols.size(); ++s) index_[market.symbols[s]] = s;
        for (const auto& entry : targets) {
            for (const auto& want : entry.second) {
                if (!index_.count(want.first)) throw std::runtime_error("no prices for target " + want.first);
            }
        }
    }

    PortfolioResult run() {
        auto next_signal = targets_.begin();
        const std::vector<std::pair<std::string, double>>* pending = nullptr;
        int year = 0;
        for (std::size_t d = 0; d < market_.dates.size(); ++d) {
            const std::string& date = market_.dates[d];
            if (!config_.start.empty() && date < config_.start) {
                remember(d);  // warm up volume, volatility and last prices
                continue;
            }
            if (!config_.end.empty() && date > config_.end) break;
            if (year != 0 && financial_year(date) != year && config_.tax) {
                // date_ is still the last day of the year being taxed, so its rules apply
                const double due = settle(book_, schedule_, date_);
                cash_ -= due;
                result_.tax_paid += due;
            }
            year = financial_year(date);
            date_ = date;
            day_ = day_number(date);
            corporate_actions(d);
            cash_out_stale(d);
            if (pending != nullptr) {
                trade(d, *pending);
                pending = nullptr;
            }
            remember(d);
            value_day();
            // the latest signal dated up to today is acted on tomorrow
            while (next_signal != targets_.end() && next_signal->first <= date) {
                pending = &next_signal->second;
                ++next_signal;
            }
        }
        result_.value_if_sold = value_if_sold();
        for (std::size_t s = 0; s < held_.size(); ++s) {
            const Holding& h = held_[s];
            if (h.shares > 0) {
                result_.positions.push_back({market_.symbols[s], h.shares, h.last_close, h.shares * h.last_close});
            }
        }
        return result_;
    }

private:
    const Quote& quote(std::size_t s, std::size_t d) const { return market_.quotes[s][d]; }

    void remember(std::size_t d) {
        for (std::size_t s = 0; s < held_.size(); ++s) {
            const Quote& q = quote(s, d);
            if (!q.traded) continue;
            Holding& h = held_[s];
            if (h.last_close > 0) {
                h.returns.push_back((q.close + q.dividend / q.factor) / h.last_close - 1);
                if (h.returns.size() > kWindow) h.returns.pop_front();
            }
            h.volumes.push_back(q.volume);
            if (h.volumes.size() > kWindow) h.volumes.pop_front();
            h.last_close = q.close;
        }
    }

    void corporate_actions(std::size_t d) {
        for (std::size_t s = 0; s < held_.size(); ++s) {
            const Quote& q = quote(s, d);
            if (!q.traded || (q.factor == 1 && q.dividend == 0)) continue;
            Holding& h = held_[s];
            const double paid = h.shares * q.dividend;
            cash_ += paid;
            result_.dividends += paid;
            book_.dividends += paid;
            h.shares *= q.factor;
            for (Lot& lot : h.lots) {
                lot.shares *= q.factor;
                lot.unit_cost /= q.factor;
            }
            h.last_close /= q.factor;
            for (double& v : h.volumes) v *= q.factor;
        }
    }

    void cash_out_stale(std::size_t d) {
        for (std::size_t s = 0; s < held_.size(); ++s) {
            Holding& h = held_[s];
            h.missed = quote(s, d).traded ? 0 : h.missed + 1;
            if (h.shares > 0 && h.missed >= config_.stale_days) execute(s, -h.shares, h.last_close);
        }
    }

    // Fills one order at `reference` moved against us by the spread and the market impact.
    void execute(std::size_t s, double change, double reference) {
        Holding& h = held_[s];
        const bool buy = change > 0;
        double shares = std::fabs(change);
        const double side = buy ? 1.0 : -1.0;
        const double half_spread = schedule_.at("spread_bps", date_) / 1e4;
        const double average = mean(h.volumes);
        const double coefficient = schedule_.at("impact_coef", date_) * spread_of(h.returns);

        double price = 0, value = 0, total = 0, impact = 0;
        std::map<std::string, double> charge;
        const auto price_order = [&](double count) {
            impact = average > 0 ? coefficient * std::sqrt(count / average) : 0.0;
            price = reference * (1 + side * (half_spread + impact) * config_.cost_multiplier);
            value = count * price;
            charge = charges(value, buy);
            total = 0;
            for (const auto& c : charge) total += c.second;
        };
        price_order(shares);
        if (buy && cash_ <= 0) return;
        if (buy && value + total > cash_) {
            shares = std::floor(shares * cash_ / (value + total));
            for (price_order(shares); shares > 0 && value + total > cash_; price_order(shares)) --shares;
        }
        if (shares <= 0) return;

        const double deductible = total - charge["stt"];  // STT cannot be set against a gain
        if (buy) {
            cash_ -= value + total;
            h.lots.push_back({day_, shares, (value + deductible) / shares});
            h.shares += shares;
        } else {
            cash_ += value - total;
            take_lots(h, shares, (value - deductible) / shares, book_);
            h.shares -= shares;
            if (h.shares < 1e-9) {
                h.shares = 0;
                h.lots.clear();
            }
        }
        for (const auto& c : charge) result_.costs[c.first] += c.second;
        result_.costs["spread"] += shares * reference * half_spread * config_.cost_multiplier;
        result_.costs["impact"] += shares * reference * impact * config_.cost_multiplier;
        result_.traded += value;
        result_.fills.push_back({date_, market_.symbols[s], buy, shares, price, value, total});
    }

    std::map<std::string, double> charges(double value, bool buy) const {
        const auto bps = [&](const char* name) { return value * schedule_.at(name, date_) / 1e4; };
        double brokerage = bps("brokerage_bps");
        const double cap = schedule_.at("brokerage_cap", date_);
        if (cap > 0) brokerage = std::min(brokerage, cap);
        const double exchange = bps("exchange_bps"), sebi = bps("sebi_bps");
        const double dp = buy ? 0.0 : schedule_.at("dp_charge", date_);
        const double gst = schedule_.at("gst_rate", date_) * (brokerage + exchange + sebi + dp);
        std::map<std::string, double> out = {
            {"brokerage", brokerage}, {"stt", bps(buy ? "stt_buy_bps" : "stt_sell_bps")},
            {"exchange", exchange},   {"sebi", sebi},
            {"stamp", buy ? bps("stamp_buy_bps") : 0.0},
            {"gst", gst},             {"dp", dp}};
        for (auto& entry : out) entry.second *= config_.cost_multiplier;
        return out;
    }

    // first bought, first sold
    void take_lots(Holding& h, double shares, double unit_proceeds, TaxBook& book) const {
        while (shares > 1e-9 && !h.lots.empty()) {
            Lot& lot = h.lots.front();
            const double taken = std::min(shares, lot.shares);
            const bool long_term = day_ - lot.day > 365;
            const double rate = schedule_.at(long_term ? "ltcg_rate" : "stcg_rate", date_);
            (long_term ? book.long_term : book.short_term).push_back({taken * (unit_proceeds - lot.unit_cost), rate});
            lot.shares -= taken;
            shares -= taken;
            if (lot.shares <= 1e-9) h.lots.pop_front();
        }
    }

    void trade(std::size_t d, const std::vector<std::pair<std::string, double>>& wanted) {
        // sizes come from yesterday's closes, which is all that was known when the order was made
        double scale = 1;
        if (config_.drawdown_limit > 0 && 1 - equity_ / peak_ > config_.drawdown_limit) {
            scale = config_.drawdown_scale;
        }
        std::vector<double> goal(held_.size(), 0.0), change(held_.size(), 0.0);
        for (const auto& want : wanted) {
            const std::size_t s = index_.at(want.first);
            if (held_[s].last_close > 0) {
                goal[s] = std::floor(want.second * scale * equity_ / held_[s].last_close);
            } else if (want.second > 0) {
                ++result_.blocked;  // never quoted so far
            }
        }
        double planned = 0;
        for (std::size_t s = 0; s < held_.size(); ++s) {
            const Holding& h = held_[s];
            change[s] = goal[s] == 0 ? -h.shares : std::trunc(goal[s] - h.shares);
            if (goal[s] > 0 && h.shares > 0 && std::fabs(change[s]) * h.last_close < config_.min_trade * equity_) {
                change[s] = 0;
            }
            planned += std::fabs(change[s]) * h.last_close;
        }
        const double turnover = planned / 2 / equity_;
        const double allowed = turnover > config_.turnover_limit ? config_.turnover_limit / turnover : 1.0;
        const double participation = schedule_.at("participation", date_);

        for (std::size_t s = 0; s < held_.size(); ++s) {
            if (change[s] == 0) continue;
            const Holding& h = held_[s];
            const Quote& q = quote(s, d);
            bool cut = allowed < 1;
            if (cut) change[s] = std::trunc(change[s] * allowed);
            if (participation > 0) {
                const double most = std::floor(participation * mean(h.volumes));
                if (std::fabs(change[s]) > most) {
                    change[s] = std::copysign(most, change[s]);
                    cut = true;
                }
            }
            const double move = h.last_close > 0 ? q.open / h.last_close - 1 : 0.0;
            const bool locked = q.high == q.low && (change[s] > 0 ? move >= kLockedMove : move <= -kLockedMove);
            if (!q.traded || locked) {
                change[s] = 0;
                cut = true;
            }
            if (cut) ++result_.blocked;
        }
        for (const bool buying : {false, true}) {  // sells first, so their cash can be spent
            for (std::size_t s = 0; s < held_.size(); ++s) {
                if (change[s] != 0 && (change[s] > 0) == buying) execute(s, change[s], quote(s, d).open);
            }
        }
    }

    void value_day() {
        double shares = 0;
        for (const Holding& h : held_) shares += h.shares * h.last_close;
        equity_ = cash_ + shares;
        cash_ *= 1 + config_.cash_rate / 252;
        peak_ = std::max(peak_, equity_);
        result_.days.push_back({date_, equity_, equity_ - shares, equity_ > 0 ? shares / equity_ : 0.0});
    }

    double value_if_sold() {
        TaxBook book = book_;
        double proceeds = cash_;
        for (const Holding& original : held_) {
            if (original.shares <= 0) continue;
            Holding h = original;
            const double value = h.shares * h.last_close *
                                 (1 - schedule_.at("spread_bps", date_) / 1e4 * config_.cost_multiplier);
            std::map<std::string, double> charge = charges(value, false);
            double total = 0;
            for (const auto& c : charge) total += c.second;
            proceeds += value - total;
            take_lots(h, h.shares, (value - total + charge["stt"]) / h.shares, book);
        }
        if (config_.tax) proceeds -= settle(book, schedule_, date_);
        return proceeds;
    }

    const Market& market_;
    const Targets& targets_;
    const Schedule& schedule_;
    const PortfolioConfig& config_;
    std::map<std::string, std::size_t> index_;
    std::vector<Holding> held_;
    double cash_, equity_, peak_;
    TaxBook book_;
    PortfolioResult result_;
    std::string date_;
    int day_ = 0;
};

}  // namespace

void Schedule::add(const std::string& from, const std::string& name, double value) { values_[name][from] = value; }

double Schedule::at(const std::string& name, const std::string& date) const {
    const auto entry = values_.find(name);
    if (entry == values_.end()) return 0;
    const auto after = entry->second.upper_bound(date);
    return after == entry->second.begin() ? 0 : std::prev(after)->second;
}

Schedule Schedule::load(const std::string& path) {
    Schedule out;
    each_row(path, {"from", "name", "value"}, [&](const auto& row) {
        day_number(row[0]);  // turns down a bad date
        out.add(row[0], row[1], number(row[2], 0, "value for " + row[1]));
    });
    return out;
}

Market Market::load(const std::string& path) {
    // Intern dates and symbols once. Map iterators remain valid during insertion, so
    // arbitrary input order needs neither a CSV string matrix nor a second parse.
    using Index = std::map<std::string, std::size_t>;
    struct Parsed {
        Index::iterator date;
        Index::iterator symbol;
        Quote quote;
    };
    Index dates, symbols;
    std::deque<Parsed> parsed;
    each_row(path, {"date", "symbol", "open", "high", "low", "close", "volume", "factor", "dividend"},
             [&](const auto& row) {
        if (row[1].empty()) throw std::runtime_error("empty symbol in " + path);
        const std::string where = row[1] + " " + row[0];
        Quote q;
        q.traded = true;
        q.open = number(row[2], 1e-9, "open for " + where);
        q.high = number(row[3], 1e-9, "high for " + where);
        q.low = number(row[4], 1e-9, "low for " + where);
        q.close = number(row[5], 1e-9, "close for " + where);
        q.volume = number(row[6], 0, "volume for " + where);
        q.factor = number(row[7], 1e-9, "factor for " + where);
        q.dividend = number(row[8], 0, "dividend for " + where);
        parsed.push_back({dates.try_emplace(row[0], 0).first, symbols.try_emplace(row[1], 0).first, q});
    });
    if (parsed.empty()) throw std::runtime_error("no price rows in " + path);
    Market market;
    for (auto& date : dates) {
        day_number(date.first);
        date.second = market.dates.size();
        market.dates.push_back(date.first);
    }
    for (auto& symbol : symbols) {
        symbol.second = market.symbols.size();
        market.symbols.push_back(symbol.first);
    }
    market.quotes.assign(symbols.size(), std::vector<Quote>(dates.size()));
    for (const auto& row : parsed) {
        Quote& q = market.quotes[row.symbol->second][row.date->second];
        if (q.traded) throw std::runtime_error("two rows for " + row.symbol->first + " " + row.date->first);
        q = row.quote;
    }
    return market;
}

Targets load_targets(const std::string& path) {
    Targets out;
    std::map<std::string, double> total;
    std::set<std::pair<std::string, std::string>> seen;
    each_row(path, {"date", "symbol", "weight"}, [&](const auto& row) {
        if (row[1].empty() || !seen.emplace(row[0], row[1]).second) {
            throw std::runtime_error("empty or duplicate target on " + row[0] + " for " + row[1]);
        }
        day_number(row[0]);
        const double weight = number(row[2], 0, "weight for " + row[1]);
        total[row[0]] += weight;
        if (total[row[0]] > 1 + 1e-6) throw std::runtime_error("weights above 1 on " + row[0]);
        auto& list = out[row[0]];
        if (row[1] != "CASH") list.emplace_back(row[1], weight);
    });
    return out;
}

PortfolioResult run_portfolio(const Market& market, const Targets& targets, const Schedule& schedule,
                              const PortfolioConfig& config) {
    return Simulator(market, targets, schedule, config).run();
}

void write_portfolio(const PortfolioResult& result, const std::string& folder) {
    const auto open = [&folder](const char* name) {
        std::ofstream file(folder + "/" + name);
        if (!file) throw std::runtime_error("cannot write " + folder + "/" + name);
        file << std::setprecision(12);
        return file;
    };
    std::ofstream equity = open("equity.csv");
    equity << "date,equity,cash,invested\n";
    for (const PortfolioDay& d : result.days) {
        equity << d.date << ',' << d.equity << ',' << d.cash << ',' << d.invested << '\n';
    }
    std::ofstream trades = open("trades.csv");
    trades << "date,symbol,side,shares,price,value,charges\n";
    for (const Fill& f : result.fills) {
        trades << f.date << ',' << f.symbol << ',' << (f.is_buy ? "buy" : "sell") << ',' << f.shares << ','
               << f.price << ',' << f.value << ',' << f.charges << '\n';
    }
    std::ofstream holdings = open("holdings.csv");
    holdings << "symbol,shares,price,value\n";
    for (const Position& p : result.positions) {
        holdings << p.symbol << ',' << p.shares << ',' << p.price << ',' << p.value << '\n';
    }
    std::ofstream summary = open("summary.csv");
    summary << "name,value\n"
            << "final_equity," << (result.days.empty() ? 0.0 : result.days.back().equity) << '\n'
            << "value_if_sold," << result.value_if_sold << '\n'
            << "tax_paid," << result.tax_paid << '\n'
            << "dividends," << result.dividends << '\n'
            << "traded," << result.traded << '\n'
            << "fills," << result.fills.size() << '\n'
            << "orders_cut," << result.blocked << '\n';
    for (const auto& c : result.costs) summary << "cost_" << c.first << ',' << c.second << '\n';
}

int run_portfolio_cli(const std::vector<std::string>& args) {
    const char* usage =
        "usage: portfolio --prices FILE --targets FILE --costs FILE --out FOLDER\n"
        "       [--capital N] [--tax] [--turnover SHARE] [--min-trade SHARE] [--dd-limit SHARE]\n"
        "       [--dd-scale SHARE] [--cost-mult X] [--cash-rate R] [--from DATE] [--to DATE]\n";
    try {
        PortfolioConfig config;
        std::map<std::string, std::string> files;
        const std::map<std::string, double*> numbers = {
            {"--capital", &config.capital},        {"--turnover", &config.turnover_limit},
            {"--min-trade", &config.min_trade},    {"--dd-limit", &config.drawdown_limit},
            {"--dd-scale", &config.drawdown_scale}, {"--cost-mult", &config.cost_multiplier},
            {"--cash-rate", &config.cash_rate}};
        for (std::size_t i = 0; i < args.size(); ++i) {
            const std::string& key = args[i];
            if (key == "--tax") {
                config.tax = true;
                continue;
            }
            const bool file = key == "--prices" || key == "--targets" || key == "--costs" || key == "--out";
            const bool date = key == "--from" || key == "--to";
            if ((!file && !date && !numbers.count(key)) || i + 1 >= args.size()) {
                std::cerr << "unknown or incomplete option " << key << '\n' << usage;
                return 2;
            }
            const std::string& value = args[++i];
            if (file) files[key] = value;
            else if (date) (key == "--from" ? config.start : config.end) = value;
            else *numbers.at(key) = number(value, 0, key);
        }
        if (files.size() != 4) {
            std::cerr << usage;
            return 2;
        }
        if (!config.start.empty()) day_number(config.start);
        if (!config.end.empty()) day_number(config.end);
        if (!config.end.empty() && config.start > config.end) throw std::runtime_error("reversed date range");
        if (config.capital <= 0 || config.turnover_limit > 1 || config.drawdown_limit > 1 ||
            config.drawdown_scale > 1 || config.min_trade > 1) {
            throw std::runtime_error("capital must be positive and shares must be in [0,1]");
        }
        const Market market = Market::load(files["--prices"]);
        const PortfolioResult result =
            run_portfolio(market, load_targets(files["--targets"]), Schedule::load(files["--costs"]), config);
        if (result.days.empty()) throw std::runtime_error("no trading sessions in the requested period");
        write_portfolio(result, files["--out"]);
        return 0;
    } catch (const std::exception& error) {
        std::cerr << "error: " << error.what() << '\n';
        return 1;
    }
}

}  // namespace bt
