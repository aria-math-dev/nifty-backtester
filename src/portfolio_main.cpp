#include <string>
#include <vector>

#include "bt/portfolio.hpp"

int main(int argc, char** argv) { return bt::run_portfolio_cli({argv + 1, argv + argc}); }
