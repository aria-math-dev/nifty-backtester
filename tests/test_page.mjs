// Builds the dashboard and checks that the figures it works out in the browser are the
// program's. Needs clang and wasm-ld.
import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("..", import.meta.url));
const binary = resolve(process.argv[2] ?? join(root, "build/backtester"));
const data = join(root, "data/sample.csv");

function table(path) {
  const [head, ...rows] = readFileSync(path, "utf8").trim().split("\n").map(l => l.split(","));
  return rows.map(row => Object.fromEntries(head.map((name, i) => [name, row[i]])));
}

const temp = mkdtempSync(join(tmpdir(), "page-"));
execFileSync("python3", [join(root, "scripts/build_site.py"), data, "--binary", binary,
  "--out", temp], { stdio: ["ignore", "ignore", "inherit"] });
const page = readFileSync(join(temp, "index.html"), "utf8");
const DATA = JSON.parse(page.match(/^const DATA = (.*);$/m)[1]);
execFileSync(binary, [data, "--rf", String(DATA.rf), "--div-yield", String(DATA.div),
  "--csv", join(temp, "equity.csv"), "--summary", join(temp, "summary.csv")], { stdio: "ignore" });
const equity = table(join(temp, "equity.csv")), summary = table(join(temp, "summary.csv"));
rmSync(temp, { recursive: true });

const day = DATA.dates.map(d => Date.parse(d + "T00:00:00Z") / 864e5);
const source = page.slice(page.indexOf("// the arithmetic is"), page.indexOf("function ticks("));
const { metrics, fallsOf } =
  new Function("DATA", "day", `${source}\nreturn { metrics, fallsOf };`)(DATA, day);

const columns = { total: "total_return", cagr: "cagr", vol: "volatility", sharpe: "sharpe",
  sortino: "sortino", calmar: "calmar", maxdd: "max_drawdown" };
let failures = 0;
function expect(ok, what) {
  if (!ok) { console.error(what); failures++; }
}
for (const rule of summary) {
  const values = [1, ...equity.map(row => Number(row[rule.strategy]))];
  const onPage = metrics(values, 0, values.length - 1);
  for (const [mine, theirs] of Object.entries(columns)) {
    expect(onPage[mine] !== null && Math.abs(onPage[mine] - Number(rule[theirs])) < 1e-6,
      `${rule.strategy} ${theirs}: page ${onPage[mine]}, program ${rule[theirs]}`);
  }
  expect(Math.abs(Math.min(...fallsOf(values)) + 100 * Number(rule.max_drawdown)) < 1e-4,
    `${rule.strategy}: the lower chart's deepest point is not the largest fall`);
}
const base = DATA.presets.find(p => p.id === "base");
for (const rule of summary) {
  expect(base.trades[rule.strategy].length === Number(rule.trades),
    `${rule.strategy}: the page marks ${base.trades[rule.strategy].length} trades, the program made ${rule.trades}`);
}
expect(summary.length === 5, "expected five rules");
expect(metrics([1, 1.1, 1.2], 0, 2).sharpe === null, "a few days are not turned into a yearly figure");
if (failures) process.exit(1);
console.log("page figures match the program");
