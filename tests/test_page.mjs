// Builds the dashboard and checks that the figures it works out in the browser are the
// program's. Needs clang and wasm-ld.
import { execFileSync } from "node:child_process";
import { existsSync, mkdtempSync, readFileSync, rmSync } from "node:fs";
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
const picture = page.match(/<meta property="og:image" content="https:\/\/[^"]*\/([^"/]+)">/)?.[1];
const pictureBuilt = Boolean(picture) && existsSync(join(temp, picture));
execFileSync(binary, [data, "--rf", String(DATA.rf), "--div-yield", String(DATA.div),
  "--csv", join(temp, "equity.csv"), "--summary", join(temp, "summary.csv")], { stdio: "ignore" });
const equity = table(join(temp, "equity.csv")), summary = table(join(temp, "summary.csv"));
const report = execFileSync(binary, [data, "--rf", String(DATA.rf), "--div-yield", String(DATA.div), "--years"])
  .toString().split("\n");
// the program prints one line per year: the year, then each rule's return
const years = report.filter(l => /^\d{4}\s+-?[\d.]+%/.test(l)).map(l => l.trim().split(/\s+/));
// and one line per rule: its Sharpe minus holding's, then the range luck allows
const ranges = report.map(l => l.match(/^(.+?)\s+[-+][\d.]+\s+\[([-+][\d.]+), ([-+][\d.]+)\]$/)).filter(Boolean);
rmSync(temp, { recursive: true });

const day = DATA.dates.map(d => Date.parse(d + "T00:00:00Z") / 864e5);
const source = page.slice(page.indexOf("// the arithmetic is"), page.indexOf("function ticks("));
const { metrics, fallsOf, byYear, luckRange } =
  new Function("DATA", "day", `${source}\nreturn { metrics, fallsOf, byYear, luckRange };`)(DATA, day);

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
summary.forEach((rule, column) => {
  const values = [1, ...equity.map(row => Number(row[rule.strategy]))];
  const onPage = byYear(values, 0, values.length - 1);
  expect(onPage.length === years.length && years.length > 1 && onPage.every((y, k) =>
    y.year === years[k][0] && Math.abs(100 * y.total - parseFloat(years[k][column + 1])) < 0.0501),
    `${rule.strategy}: the page's yearly returns are not the program's`);
});
const column = key => [1, ...equity.map(row => Number(row[key]))];
const held = column("buy_and_hold");
expect(ranges.length === summary.length - 1, "the program printed a luck range for every rule but holding");
for (const [, name, low, high] of ranges) {
  const rule = summary.find(r => r.name === name);
  const onPage = luckRange(column(rule.strategy), held, 0, held.length - 1);
  expect(onPage !== null && Math.abs(onPage[0] - low) < 0.0051 && Math.abs(onPage[1] - high) < 0.0051,
    `${rule.strategy}: the page's luck range is ${onPage}, the program's ${low} to ${high}`);
}
expect(luckRange(held, held, 0, 2) === null, "a few days give no luck range");
// the 1Y button has to reach back a full year, or every yearly figure in that view is blank
const last = day.length - 1;
const rangeStart = new Function("day", "last", "liveStart",
  `${page.match(/^function rangeStart[\s\S]*?^}$/m)[0]}\nreturn rangeStart;`)(day, last, -1);
expect(day[last] - day[rangeStart("1Y")] >= 365.25 && day[last] - day[rangeStart("1Y")] < 380,
  "the 1Y view is not a full year");
const base = DATA.presets.find(p => p.id === "base");
for (const rule of summary) {
  expect(base.trades[rule.strategy].length === Number(rule.trades),
    `${rule.strategy}: the page marks ${base.trades[rule.strategy].length} trades, the program made ${rule.trades}`);
}
expect(/<div class="group" id="ranges" role="group"/.test(page), "the date range buttons are not announced as a group");
// a screen reader passes the arrow keys on only to a control such as a slider, then reads its value text
for (const id of ["value", "draw"]) {
  expect(page.includes(`<svg id="${id}" role="slider" tabindex="0"`), `the ${id} chart is not a slider`);
}
const said = {};
const node = id => ({ parentElement: { getBoundingClientRect: () => ({}) },
  setAttribute: (name, value) => { (said[id] ??= {})[name] = String(value); } });
const keys = page.slice(page.indexOf("// what a screen reader says"), page.indexOf("function key("));
const stubs = { $: node, DATA, view: { a: 0, b: last, shown: last }, niceDate: d => d, frame: 0,
  point: () => {}, SERIES: [{ key: "buy_and_hold", label: "Buy and hold", on: true }],
  curves: () => ({ buy_and_hold: held }),
  geometry: [{ x: () => 0, node: { getBoundingClientRect: () => ({}) } }] };
const load = () => new Function(...Object.keys(stubs), `${keys}\nreturn { readByKey, tellDay };`)(
  ...Object.values(stubs));
if (keys) load().readByKey(0, { key: "ArrowLeft", preventDefault() {} });
expect(said.value?.["aria-valuenow"] === String(last - 1) &&
  said.value["aria-valuetext"].startsWith(`${DATA.dates[last - 1]}. Buy and hold: \u20b9`),
  "an arrow key does not tell a screen reader the day it moved to");
// or the other chart's day changes as the keyboard reaches it, and is read out twice
expect(said.draw === undefined, "reading one chart changes what the other says");
stubs.view.shown = 100;  // as in the middle of a replay
if (keys) load().tellDay("value", "draw");
expect(said.value?.["aria-valuenow"] === String(last), "a screen reader is told the replay's half-drawn day");
// the signals are today's, so a table that ends earlier in the history must not show them
const nextSession = new Function("DATA", "last", ["inWords", "nextSession"]
  .map(name => page.match(new RegExp(`^function ${name}[\\s\\S]*?^}$`, "m"))[0])
  .join("\n") + "\nreturn nextSession;")(DATA, last);
expect(nextSession("buy_and_hold", last) === "In" && nextSession("buy_and_hold", last - 1) === "\u2014",
  "a table that ends in the past shows today's signal");
expect(pictureBuilt, "a shared link has no preview picture in the built site");
// if the page cannot be drawn it has to say so, rather than sit half empty
const startup = page.match(/<script id="startup">([\s\S]*?)<\/script>/)?.[1] ?? "";
const on = {}, note = { hidden: true, textContent: "" }, root_ = { className: "" };
new Function("document", "addEventListener", startup)({ documentElement: root_, getElementById: () => note },
  (type, run) => { on[type] = run; });
expect(root_.className === "wait", "the page does not hold back its empty parts while loading");
on.error?.();
expect(root_.className === "failed" && !note.hidden && note.textContent.includes("could not be drawn"),
  "a page that cannot be drawn does not say so");
root_.className = ""; note.hidden = true;  // as after a successful draw
on.error?.();
expect(root_.className === "" && note.hidden, "a later error hides a page that was drawn");
expect(/^render\(\);\ndocument\.documentElement\.className = "";/m.test(page), "a drawn page is never shown");
const legend = { textContent: "", replaceChildren() { this.textContent = ""; } };
new Function("$", `${page.match(/^let namesFor[\s\S]*?^}$/m)[0]}\nreturn listNames;`)(() => legend)([]);
expect(legend.textContent.includes("hidden"), "with every line hidden, nothing says why the chart is empty");
expect(summary.length >= 5, "rules are missing");
expect(metrics([1, 1.1, 1.2], 0, 2).sharpe === null, "a few days are not turned into a yearly figure");
if (failures) process.exit(1);
console.log("page figures match the program");
