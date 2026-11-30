/*
 * Pure helpers for the web page: default state, share-link (URL hash) encoding, pay-period maths and
 * CSV builders. No DOM access, so everything here is unit-tested in Node (web/tests/state.test.mjs).
 */
(function (root, factory) {
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    root.PayState = factory();
  }
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  var WEEKS_PER_YEAR = 52;
  var OVERTIME_MULTIPLIER = 1.5;
  var MAX_AMOUNT = 100000000;
  var MAX_HOURS = 168;

  var PERIODS = {
    weekly: { label: "week", perYear: 52 },
    biweekly: { label: "paycheck (every 2 weeks)", perYear: 26 },
    semimonthly: { label: "paycheck (twice a month)", perYear: 24 },
    monthly: { label: "month", perYear: 12 },
    annual: { label: "year", perYear: 1 },
  };

  var TABS = ["paycheck", "compare", "states"];
  var PAY_TYPES = ["salary", "hourly"];
  var STATUSES = ["single", "mfj", "hoh"];
  var COVERAGES = ["self", "family"];

  function defaults() {
    return {
      tab: "paycheck",
      pay: "salary", salary: 85000, wage: 30, hours: 40, ot: 0,
      state: "TX", status: "single",
      k401: 0, hsa: 0, cover: "self", health: 0,
      freq: "biweekly",
      b: { pay: "salary", salary: 95000, wage: 33, hours: 40, ot: 0, state: "CA" },
    };
  }

  function clampNumber(value, min, max, fallback) {
    var text = typeof value === "number" ? "" : String(value).replace(/[$,\s]/g, "");
    if (typeof value !== "number" && text === "") return fallback;
    var n = typeof value === "number" ? value : Number(text); // strict: "12abc" is not a number
    if (!isFinite(n)) return fallback;
    return Math.min(max, Math.max(min, n));
  }

  function pick(value, allowed, fallback) {
    return allowed.indexOf(value) >= 0 ? value : fallback;
  }

  function annualGross(job) {
    if (job.pay === "hourly") {
      var weekly = job.wage * job.hours + job.ot * job.wage * OVERTIME_MULTIPLIER;
      return weekly * WEEKS_PER_YEAR;
    }
    return job.salary;
  }

  var KEYS = {
    tab: "t", pay: "p", salary: "s", wage: "w", hours: "h", ot: "o", state: "st", status: "f",
    k401: "k", hsa: "hs", cover: "c", health: "hl", freq: "fq",
    bpay: "bp", bsalary: "bs", bwage: "bw", bhours: "bh", bot: "bo", bstate: "bst",
  };

  /** Encode state as a compact query string for the URL hash (only values that differ from defaults). */
  function toHash(state) {
    var d = defaults();
    var flat = {
      tab: state.tab, pay: state.pay, salary: state.salary, wage: state.wage, hours: state.hours, ot: state.ot,
      state: state.state, status: state.status, k401: state.k401, hsa: state.hsa, cover: state.cover,
      health: state.health, freq: state.freq,
      bpay: state.b.pay, bsalary: state.b.salary, bwage: state.b.wage, bhours: state.b.hours, bot: state.b.ot,
      bstate: state.b.state,
    };
    var dflat = {
      tab: d.tab, pay: d.pay, salary: d.salary, wage: d.wage, hours: d.hours, ot: d.ot, state: d.state,
      status: d.status, k401: d.k401, hsa: d.hsa, cover: d.cover, health: d.health, freq: d.freq,
      bpay: d.b.pay, bsalary: d.b.salary, bwage: d.b.wage, bhours: d.b.hours, bot: d.b.ot, bstate: d.b.state,
    };
    var parts = [];
    Object.keys(KEYS).forEach(function (name) {
      if (flat[name] !== dflat[name]) parts.push(KEYS[name] + "=" + encodeURIComponent(flat[name]));
    });
    return parts.join("&");
  }

  /** Decode a hash (with or without leading '#'). Unknown or invalid values fall back to defaults. */
  function fromHash(hash, validStates) {
    var s = defaults();
    var text = String(hash || "").replace(/^#/, "");
    var params = {};
    text.split("&").forEach(function (pair) {
      if (!pair) return;
      var i = pair.indexOf("=");
      var key = i < 0 ? pair : pair.slice(0, i);
      var val = i < 0 ? "" : pair.slice(i + 1);
      try {
        params[key] = decodeURIComponent(val);
      } catch (e) {
        /* malformed escape: ignore this parameter */
      }
    });
    var get = function (name) {
      return params[KEYS[name]];
    };
    var stateOk = function (value, fallback) {
      var code = String(value || "").toUpperCase();
      return validStates.indexOf(code) >= 0 ? code : fallback;
    };

    if (get("tab") !== undefined) s.tab = pick(get("tab"), TABS, s.tab);
    if (get("pay") !== undefined) s.pay = pick(get("pay"), PAY_TYPES, s.pay);
    if (get("salary") !== undefined) s.salary = clampNumber(get("salary"), 0, MAX_AMOUNT, s.salary);
    if (get("wage") !== undefined) s.wage = clampNumber(get("wage"), 0, 100000, s.wage);
    if (get("hours") !== undefined) s.hours = clampNumber(get("hours"), 0, MAX_HOURS, s.hours);
    if (get("ot") !== undefined) s.ot = clampNumber(get("ot"), 0, MAX_HOURS, s.ot);
    if (get("state") !== undefined) s.state = stateOk(get("state"), s.state);
    if (get("status") !== undefined) s.status = pick(get("status"), STATUSES, s.status);
    if (get("k401") !== undefined) s.k401 = clampNumber(get("k401"), 0, MAX_AMOUNT, s.k401);
    if (get("hsa") !== undefined) s.hsa = clampNumber(get("hsa"), 0, MAX_AMOUNT, s.hsa);
    if (get("cover") !== undefined) s.cover = pick(get("cover"), COVERAGES, s.cover);
    if (get("health") !== undefined) s.health = clampNumber(get("health"), 0, MAX_AMOUNT, s.health);
    if (get("freq") !== undefined) s.freq = pick(get("freq"), Object.keys(PERIODS), s.freq);
    if (get("bpay") !== undefined) s.b.pay = pick(get("bpay"), PAY_TYPES, s.b.pay);
    if (get("bsalary") !== undefined) s.b.salary = clampNumber(get("bsalary"), 0, MAX_AMOUNT, s.b.salary);
    if (get("bwage") !== undefined) s.b.wage = clampNumber(get("bwage"), 0, 100000, s.b.wage);
    if (get("bhours") !== undefined) s.b.hours = clampNumber(get("bhours"), 0, MAX_HOURS, s.b.hours);
    if (get("bot") !== undefined) s.b.ot = clampNumber(get("bot"), 0, MAX_HOURS, s.b.ot);
    if (get("bstate") !== undefined) s.b.state = stateOk(get("bstate"), s.b.state);
    return s;
  }

  function perPeriod(annual, freq) {
    return annual / PERIODS[freq].perYear;
  }

  function csvEscape(value) {
    var text = value === null || value === undefined ? "" : String(value);
    // Quote fields with separators/quotes/newlines; neutralize spreadsheet formula injection.
    if (/^[=+\-@\t\r]/.test(text) && isNaN(Number(text))) text = "'" + text;
    return /[",\n\r]/.test(text) ? '"' + text.replace(/"/g, '""') + '"' : text;
  }

  function toCsv(rows) {
    return rows.map(function (row) { return row.map(csvEscape).join(","); }).join("\r\n") + "\r\n";
  }

  function round2(n) {
    return Math.round(n * 100) / 100;
  }

  function paycheckCsv(result, stateName, freq) {
    var per = function (n) { return round2(perPeriod(n, freq)); };
    var rows = [
      ["2026 paycheck estimate", stateName, result.filing_status],
      ["Item", "Annual", "Per " + PERIODS[freq].label],
      ["Gross pay", round2(result.wages), per(result.wages)],
      ["401(k)", round2(result.k401), per(result.k401)],
      ["HSA", round2(result.hsa), per(result.hsa)],
      ["Health premiums", round2(result.health), per(result.health)],
      ["Federal income tax", round2(result.federal_income_tax), per(result.federal_income_tax)],
      ["Social Security", round2(result.social_security), per(result.social_security)],
      ["Medicare", round2(result.medicare + result.additional_medicare), per(result.medicare + result.additional_medicare)],
      ["State income tax", round2(result.state_income_tax), per(result.state_income_tax)],
    ];
    result.state_payroll.forEach(function (item) {
      rows.push([item.name, round2(item.amount), per(item.amount)]);
    });
    rows.push(["Total taxes", round2(result.total_tax), per(result.total_tax)]);
    rows.push(["Take-home pay", round2(result.net), per(result.net)]);
    rows.push(["Effective total tax rate", round2(result.effective_rate * 10000) / 100 + "%", ""]);
    rows.push(["Estimate only. Not tax advice. See the tool's notes for what is not modeled.", "", ""]);
    return toCsv(rows);
  }

  function statesCsv(results, names, freq) {
    var rows = [["Rank", "State", "Code", "Take-home (annual)", "Take-home per " + PERIODS[freq].label,
      "Total tax", "Effective rate %", "State income tax", "State payroll taxes"]];
    results.forEach(function (r, i) {
      rows.push([i + 1, names[r.state], r.state, round2(r.net), round2(perPeriod(r.net, freq)), round2(r.total_tax),
        round2(r.effective_rate * 10000) / 100, round2(r.state_income_tax), round2(r.state_payroll_total)]);
    });
    return toCsv(rows);
  }

  function compareCsv(a, b, names, freq) {
    var per = function (n) { return round2(perPeriod(n, freq)); };
    var row = function (label, x, y) { return [label, round2(x), round2(y), round2(y - x)]; };
    var rows = [
      ["Job comparison (2026)", "Current job", "New job", "Difference"],
      ["State", names[a.state], names[b.state], ""],
      row("Gross pay (annual)", a.wages, b.wages),
      row("Federal income tax", a.federal_income_tax, b.federal_income_tax),
      row("FICA", a.fica_total, b.fica_total),
      row("State income tax", a.state_income_tax, b.state_income_tax),
      row("State payroll taxes", a.state_payroll_total, b.state_payroll_total),
      row("Pre-tax savings", a.pretax_total, b.pretax_total),
      row("Take-home (annual)", a.net, b.net),
      ["Take-home per " + PERIODS[freq].label, per(a.net), per(b.net), round2(per(b.net) - per(a.net))],
    ];
    return toCsv(rows);
  }

  /**
   * Smallest gross pay whose take-home reaches `target`, found by bisection on netFn(gross).
   * Take-home rises with gross apart from small dips at state credit cliffs (e.g. Oregon), so the
   * answer there is a crossing point rather than a unique solution. Returns null if unreachable.
   */
  function solveGrossForNet(netFn, target) {
    if (!(target > 0)) return 0;
    var lo = 0;
    var hi = Math.max(target * 2, 1000);
    for (var guard = 0; netFn(hi) < target && guard < 40; guard++) hi *= 2;
    if (netFn(hi) < target) return null;
    for (var i = 0; i < 80; i++) {
      var mid = (lo + hi) / 2;
      if (netFn(mid) < target) lo = mid;
      else hi = mid;
    }
    return hi;
  }

  return {
    solveGrossForNet: solveGrossForNet,
    PERIODS: PERIODS, TABS: TABS, STATUSES: STATUSES,
    defaults: defaults, annualGross: annualGross, toHash: toHash, fromHash: fromHash, perPeriod: perPeriod,
    csvEscape: csvEscape, toCsv: toCsv, paycheckCsv: paycheckCsv, statesCsv: statesCsv, compareCsv: compareCsv,
    clampNumber: clampNumber,
  };
});
