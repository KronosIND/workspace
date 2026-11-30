// Unit tests for web/state.js (share links, pay periods, CSV). Run with: node --test "web/tests/*.test.mjs"
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import path from "node:path";

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(here, "..", "..");
const require = createRequire(import.meta.url);
const S = require(path.join(root, "web", "state.js"));
const Engine = require(path.join(root, "web", "engine.js"));
const data = JSON.parse(readFileSync(path.join(root, "data", "tax_2026.json"), "utf8"));
const codes = Object.keys(data.states);
const names = Object.fromEntries(codes.map((c) => [c, data.states[c].name]));

test("default state round-trips through an empty hash", () => {
  assert.equal(S.toHash(S.defaults()), "");
  assert.deepEqual(S.fromHash("", codes), S.defaults());
});

test("share link round-trips every field", () => {
  const s = S.defaults();
  Object.assign(s, { tab: "states", pay: "hourly", wage: 41.5, hours: 36, ot: 6, state: "WA", status: "mfj",
    k401: 12000, hsa: 4000, cover: "family", health: 2400, freq: "monthly" });
  Object.assign(s.b, { pay: "hourly", wage: 50, hours: 40, ot: 4, state: "NY" });
  assert.deepEqual(S.fromHash("#" + S.toHash(s), codes), s);
});

test("hostile or broken hashes fall back to safe defaults", () => {
  const d = S.defaults();
  const bad = S.fromHash("#t=__proto__&p=%E0%A4%A&s=abc&w=-5&h=9999&st=ZZ&f=widow&k=Infinity&fq=daily&bst=<script>", codes);
  assert.equal(bad.tab, d.tab);
  assert.equal(bad.pay, d.pay);
  assert.equal(bad.salary, d.salary);
  assert.equal(bad.wage, 0); // negative clamps to 0
  assert.equal(bad.hours, 168); // capped at hours in a week
  assert.equal(bad.state, d.state);
  assert.equal(bad.status, d.status);
  assert.equal(bad.k401, d.k401);
  assert.equal(bad.freq, d.freq);
  assert.equal(bad.b.state, d.b.state);
});

test("state codes are case-insensitive", () => {
  assert.equal(S.fromHash("st=ca", codes).state, "CA");
});

test("annual gross: salary, hourly and overtime at 1.5x", () => {
  assert.equal(S.annualGross({ pay: "salary", salary: 52000 }), 52000);
  assert.equal(S.annualGross({ pay: "hourly", wage: 25, hours: 40, ot: 10 }), (25 * 40 + 10 * 25 * 1.5) * 52); // 71,500
});

test("pay periods", () => {
  assert.equal(S.perPeriod(52000, "weekly"), 1000);
  assert.equal(S.perPeriod(52000, "biweekly"), 2000);
  assert.equal(S.perPeriod(52000, "semimonthly"), 52000 / 24);
  assert.equal(S.perPeriod(52000, "annual"), 52000);
});

test("csv escaping and formula-injection guard", () => {
  assert.equal(S.csvEscape('a,"b"'), '"a,""b"""');
  assert.equal(S.csvEscape("=HYPERLINK(1)"), "'=HYPERLINK(1)");
  assert.equal(S.csvEscape("-5"), "-5"); // real negative numbers stay numeric
  assert.equal(S.csvEscape(null), "");
});

test("paycheck CSV reconciles with the engine", () => {
  const r = Engine.computePaycheck(data, { wages: 100000, state: "NY", filing_status: "single" });
  const csv = S.paycheckCsv(r, "New York", "biweekly");
  assert.match(csv, /Take-home pay,/);
  const takeHome = csv.split("\r\n").find((l) => l.startsWith("Take-home pay"));
  assert.equal(Number(takeHome.split(",")[1]), Math.round(r.net * 100) / 100);
  assert.match(csv, /Federal income tax,13170,/);
});

test("states CSV has one row per state plus a header", () => {
  const list = Engine.compareStates(data, { wages: 90000, state: "TX", filing_status: "single" });
  const lines = S.statesCsv(list, names, "annual").trim().split("\r\n");
  assert.equal(lines.length, 52);
  assert.match(lines[0], /^Rank,State,Code/);
});

test("compare CSV shows the difference column", () => {
  const a = Engine.computePaycheck(data, { wages: 90000, state: "TX" });
  const b = Engine.computePaycheck(data, { wages: 90000, state: "CA" });
  const csv = S.compareCsv(a, b, names, "annual");
  const row = csv.split("\r\n").find((l) => l.startsWith("Take-home (annual)"));
  assert.equal(Number(row.split(",")[3]), Math.round((b.net - a.net) * 100) / 100);
});

test("solveGrossForNet inverts the engine: salary needed in CA to match $90k in TX", () => {
  const base = { state: "TX", filing_status: "single", k401: 6000 };
  const target = Engine.computePaycheck(data, { ...base, wages: 90000 }).net;
  const gross = S.solveGrossForNet((w) => Engine.computePaycheck(data, { ...base, state: "CA", wages: w }).net, target);
  assert.ok(gross > 90000 && gross < 110000, `gross ${gross}`);
  const back = Engine.computePaycheck(data, { ...base, state: "CA", wages: gross }).net;
  assert.ok(Math.abs(back - target) < 0.01, `net ${back} vs ${target}`);
});

test("solveGrossForNet edge cases", () => {
  assert.equal(S.solveGrossForNet((w) => w, 0), 0);
  assert.equal(S.solveGrossForNet((w) => 0, 100), null);
  assert.ok(Math.abs(S.solveGrossForNet((w) => w * 0.5, 1000) - 2000) < 1e-6);
});

test("clampNumber is strict and tolerant of $ and commas", () => {
  assert.equal(S.clampNumber("$85,000", 0, 1e9, -1), 85000);
  assert.equal(S.clampNumber("12abc", 0, 1e9, -1), -1);
  assert.equal(S.clampNumber("", 0, 1e9, -1), -1);
  assert.equal(S.clampNumber("  ", 0, 1e9, -1), -1);
  assert.equal(S.clampNumber("Infinity", 0, 1e9, -1), -1);
  assert.equal(S.clampNumber(-3, 0, 10, -1), 0);
  assert.equal(S.clampNumber(99, 0, 10, -1), 10);
});
