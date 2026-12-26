// The dashboard works out its figures again in the browser, for whatever range is on screen.
// This fails if those formulas stop matching the program's.
import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("..", import.meta.url));
const binary = resolve(process.argv[2] ?? join(root, "build/backtester"));
const data = join(root, "data/sample.csv");
const rf = 0.065;

function table(path) {
  const [head, ...rows] = readFileSync(path, "utf8").trim().split("\n").map(l => l.split(","));
  return rows.map(row => Object.fromEntries(head.map((name, i) => [name, row[i]])));
}

const temp = mkdtempSync(join(tmpdir(), "page-"));
execFileSync(binary, [data, "--rf", String(rf), "--div-yield", "0.013",
  "--csv", join(temp, "equity.csv"), "--summary", join(temp, "summary.csv")], { stdio: "ignore" });
const equity = table(join(temp, "equity.csv")), summary = table(join(temp, "summary.csv"));
rmSync(temp, { recursive: true });

// like the page, each curve starts at 1 on the close before the first scored day
const priceDates = table(data).map(row => row.Date.slice(0, 10));
const dates = [priceDates[priceDates.indexOf(equity[0].date) - 1], ...equity.map(row => row.date)];
const day = dates.map(d => Date.parse(d + "T00:00:00Z") / 864e5);

const page = readFileSync(join(root, "site/template.html"), "utf8");
const source = page.match(/^function metrics\([\s\S]*?^}$/m)[0];
const metrics = new Function("day", "DATA", `${source}\nreturn metrics;`)(day, { rf });

const columns = { total: "total_return", cagr: "cagr", vol: "volatility", sharpe: "sharpe",
  sortino: "sortino", calmar: "calmar", maxdd: "max_drawdown" };
let failures = 0;
for (const rule of summary) {
  const values = [1, ...equity.map(row => Number(row[rule.strategy]))];
  const onPage = metrics(values, 0, values.length - 1);
  for (const [mine, theirs] of Object.entries(columns)) {
    if (onPage[mine] === null || !(Math.abs(onPage[mine] - Number(rule[theirs])) < 1e-6)) {
      console.error(`${rule.strategy} ${theirs}: page ${onPage[mine]}, program ${rule[theirs]}`);
      failures++;
    }
  }
}
if (summary.length !== 5) { console.error("expected five rules"); failures++; }
if (failures) process.exit(1);
console.log("page formulas match the program");
