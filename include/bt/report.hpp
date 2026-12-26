#pragma once
#include <vector>

#include "bt/app.hpp"

namespace bt {

void print_report(const std::vector<Bar>& bars, const Options& options,
                  const std::vector<Run>& runs, const WalkForwardSma& walk);

// the --csv, --signals and --summary files
void write_files(const std::vector<Bar>& bars, const Options& options,
                 const std::vector<Run>& runs);

}  // namespace bt
