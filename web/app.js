/*
 * Page controller: binds the form to state, renders the three views, handles share link and CSV.
 * All maths lives in engine.js; all pure helpers (hash, CSV, pay periods) live in state.js.
 * User-supplied text is only ever written with textContent, never innerHTML.
 */
(function () {
  "use strict";

  var D = window.TAX_DATA;
  var E = window.PayEngine;
  var S = window.PayState;
  var $ = function (id) { return document.getElementById(id); };
  var fatal = $("fatal");

  if (!D || !E || !S) {
    fatal.hidden = false;
    fatal.textContent = "The calculator could not load its data files. Make sure data.js, engine.js and state.js sit next to index.html.";
    return;
  }

  var codes = Object.keys(D.states).sort(function (a, b) {
    return D.states[a].name < D.states[b].name ? -1 : 1;
  });
  var names = {};
  codes.forEach(function (c) { names[c] = D.states[c].name; });

  var st = S.fromHash(location.hash, codes);
  var sortKey = "net";
  var sortDir = -1;

  // ---------- small DOM helpers ----------
  function el(tag, props, kids) {
    var node = document.createElement(tag);
    if (props) {
      Object.keys(props).forEach(function (k) {
        if (k === "class") node.className = props[k];
        else if (k === "text") node.textContent = props[k];
        else node.setAttribute(k, props[k]);
      });
    }
    (kids || []).forEach(function (kid) {
      if (kid === null || kid === undefined) return;
      node.appendChild(typeof kid === "string" ? document.createTextNode(kid) : kid);
    });
    return node;
  }
  function clear(node) { while (node.firstChild) node.removeChild(node.firstChild); }

  var usd0 = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 });
  var usd2 = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", minimumFractionDigits: 2, maximumFractionDigits: 2 });
  function money(n, cents) { return (cents ? usd2 : usd0).format(n); }
  function signed(n, cents) { return (n < 0 ? "−" : n > 0 ? "+" : "") + money(Math.abs(n), cents); }
  function pct(n) { return (n * 100).toFixed(1) + "%"; }
  function rateText(r) { return (r * 100).toFixed(3).replace(/0+$/, "").replace(/\.$/, "") + "%"; }

  function getPath(path) {
    var o = st;
    path.split(".").forEach(function (p) { o = o[p]; });
    return o;
  }
  function setPath(path, value) {
    var parts = path.split(".");
    var o = st;
    for (var i = 0; i < parts.length - 1; i++) o = o[parts[i]];
    o[parts[parts.length - 1]] = value;
  }

  // ---------- calculations ----------
  function jobA() { return { pay: st.pay, salary: st.salary, wage: st.wage, hours: st.hours, ot: st.ot }; }
  function jobB() { return { pay: st.b.pay, salary: st.b.salary, wage: st.b.wage, hours: st.b.hours, ot: st.b.ot }; }
  function inputsFor(wages, stateCode) {
    return {
      wages: wages, state: stateCode, filing_status: st.status,
      k401: st.k401, hsa: st.hsa, hsa_coverage: st.cover, health: st.health,
    };
  }
  function calc(job, stateCode) { return E.computePaycheck(D, inputsFor(S.annualGross(job), stateCode)); }
  function per(n) { return S.perPeriod(n, st.freq); }
  function periodLabel() { return S.PERIODS[st.freq].label; }

  // ---------- form ----------
  function fillStateSelects() {
    ["state", "bstate"].forEach(function (id) {
      var sel = $(id);
      codes.forEach(function (c) { sel.appendChild(el("option", { value: c, text: names[c] })); });
    });
  }

  function syncForm() {
    Array.prototype.forEach.call(document.querySelectorAll("[data-bind]"), function (node) {
      node.value = String(getPath(node.dataset.bind));
      node.setAttribute("aria-invalid", "false");
    });
  }

  function onField(e) {
    var t = e.target;
    var path = t.dataset && t.dataset.bind;
    if (!path) return;
    if (t.tagName === "SELECT") {
      setPath(path, t.value);
    } else {
      var max = parseFloat(t.dataset.max);
      var raw = t.value.trim();
      var n = S.clampNumber(raw, -Infinity, Infinity, NaN);
      var bad = raw !== "" && (isNaN(n) || n < 0 || n > max);
      t.setAttribute("aria-invalid", bad ? "true" : "false");
      setPath(path, isNaN(n) ? 0 : Math.min(max, Math.max(0, n)));
    }
    update();
  }

  function applyVisibility() {
    Array.prototype.forEach.call(document.querySelectorAll("[data-if]"), function (node) {
      var parts = node.dataset["if"].split(":");
      node.hidden = String(getPath(parts[0])) !== parts[1];
    });
    Array.prototype.forEach.call(document.querySelectorAll("[data-tab-only]"), function (node) {
      node.hidden = node.dataset.tabOnly !== st.tab;
    });
  }

  function approxNote(code) {
    var s = D.states[code];
    if (st.status === "hoh" && s.hoh_approximate) {
      return names[code] + " publishes no separate head-of-household figures here, so its single-filer values are used for state tax.";
    }
    return null;
  }

  function updateHints() {
    var lim = D.federal.limits;
    $("k401-hint").textContent = "2026 limit " + money(lim.k401) + ". Higher amounts are capped automatically.";
    $("hsa-hint").textContent = "2026 limit " + money(lim.hsa_self) + " self-only, " + money(lim.hsa_family) + " family.";
    var note = approxNote(st.state);
    $("status-note").hidden = !note;
    $("status-note").textContent = note || "";
  }

  // ---------- shared render pieces ----------
  function sourceLinks(code) {
    var s = D.states[code];
    var ids = (s.sources || []).slice();
    s.payroll.forEach(function (p) { if (p.source && ids.indexOf(p.source) < 0) ids.push(p.source); });
    var links = [];
    ids.forEach(function (id) {
      var src = D.meta.sources[id];
      if (src && /^https:\/\//.test(src.url)) {
        if (links.length) links.push(", ");
        links.push(el("a", { href: src.url, target: "_blank", rel: "noopener noreferrer", text: src.title }));
      }
    });
    return links;
  }

  function stateNotes(code) {
    var s = D.states[code];
    var box = el("div", { class: "notes" });
    box.appendChild(el("h3", null, [
      names[code] + " notes",
      el("span", { class: "badge" + (s.confidence === "low" ? " low" : ""), text: "data confidence: " + s.confidence }),
    ]));
    var approx = approxNote(code);
    if (approx) box.appendChild(el("p", { class: "warn", text: approx }));
    if (s.notes && s.notes.length) {
      var ul = el("ul");
      s.notes.forEach(function (n) { ul.appendChild(el("li", { text: n })); });
      box.appendChild(ul);
    }
    if (s.payroll.length) {
      var ul2 = el("ul");
      s.payroll.forEach(function (p) {
        var text = p.name + ": " + rateText(p.rate) + " of wages";
        if (p.wage_cap) text += " up to " + money(p.wage_cap);
        if (p.dollar_cap) text += ", max " + money(p.dollar_cap) + " a year";
        if (p.note) text += ". " + p.note;
        ul2.appendChild(el("li", { text: text }));
      });
      box.appendChild(el("p", { text: "Payroll taxes included:" }));
      box.appendChild(ul2);
    }
    var links = sourceLinks(code);
    if (links.length) box.appendChild(el("p", null, ["Sources: "].concat(links)));
    return box;
  }

  function warnings(list) {
    return list.map(function (w) { return el("p", { class: "warn", text: w }); });
  }

  function hourWarnings(job) {
    if (job.pay === "hourly" && job.hours + job.ot > 168) {
      return ["Regular plus overtime hours exceed the 168 hours in a week."];
    }
    return [];
  }

  function row(label, cells, cls) {
    var tr = el("tr", cls ? { class: cls } : null);
    tr.appendChild(el("th", { scope: "row", text: label }));
    cells.forEach(function (c) {
      if (c && c.nodeType) tr.appendChild(c);
      else tr.appendChild(el("td", { text: c }));
    });
    return tr;
  }

  // ---------- paycheck view ----------
  function renderPaycheck(panel) {
    var job = jobA();
    var r = calc(job, st.state);
    var showPer = st.freq !== "annual";
    var marginal = E.marginalRate(D, inputsFor(r.wages, st.state));

    warnings(r.warnings.map(function (w) { return "Adjusted to the 2026 limit: " + w + "."; })
      .concat(hourWarnings(job))).forEach(function (n) { panel.appendChild(n); });

    var head = el("p", { class: "headline" }, [money(per(r.net), true), el("small", { text: " take-home per " + periodLabel() })]);
    panel.appendChild(head);
    var stats = el("p", { class: "stats" });
    [
      ["Gross", money(r.wages)],
      ["Take-home / year", money(r.net)],
      ["Total tax rate", pct(r.effective_rate)],
      ["Tax on your next $1,000", pct(marginal)],
    ].forEach(function (s) {
      stats.appendChild(el("span", null, [s[0] + ": ", el("strong", { text: s[1] })]));
    });
    panel.appendChild(stats);

    var parts = [
      ["c-net", "Take-home", r.net],
      ["c-pretax", "Pre-tax savings & premiums", r.pretax_total],
      ["c-fed", "Federal income tax", r.federal_income_tax],
      ["c-fica", "Social Security & Medicare", r.fica_total],
      ["c-state", "State income tax", r.state_income_tax],
      ["c-payroll", "State payroll taxes", r.state_payroll_total],
    ];
    var bar = el("div", { class: "bar", role: "img", "aria-label": "Where your pay goes: " + parts.map(function (p) {
      return p[1] + " " + (r.wages > 0 ? pct(p[2] / r.wages) : "0%");
    }).join(", ") });
    parts.forEach(function (p) {
      if (r.wages > 0 && p[2] > 0) {
        var seg = el("span", { class: p[0] });
        seg.style.width = (p[2] / r.wages * 100).toFixed(3) + "%"; // CSSOM, so the strict CSP (no inline styles) still applies
        bar.appendChild(seg);
      }
    });
    panel.appendChild(bar);
    var legend = el("ul", { class: "legend" });
    parts.forEach(function (p) {
      legend.appendChild(el("li", null, [el("i", { class: p[0], "aria-hidden": "true" }),
        p[1] + " " + (r.wages > 0 ? pct(p[2] / r.wages) : "0.0%")]));
    });
    panel.appendChild(legend);

    var thead = el("thead", null, [el("tr", null, [
      el("th", { scope: "col", text: "Item" }),
      showPer ? el("th", { scope: "col", text: "Per " + periodLabel().split(" ")[0] }) : null,
      el("th", { scope: "col", text: "Per year" }),
    ])]);
    var tbody = el("tbody");
    function add(label, amount, kind) {
      var neg = kind === "minus";
      var fmt = function (n, cents) { return (neg && n > 0 ? "−" : "") + money(n, cents); };
      var cells = [];
      if (showPer) cells.push(fmt(per(amount), true));
      cells.push(fmt(amount, false));
      tbody.appendChild(row(label, cells, kind === "total" ? "total" : kind === "memo" ? "memo" : ""));
    }
    add("Gross pay", r.wages, "plain");
    if (r.k401 > 0) add("401(k)", r.k401, "minus");
    if (r.hsa > 0) add("HSA", r.hsa, "minus");
    if (r.health > 0) add("Health premiums", r.health, "minus");
    add("Federal income tax", r.federal_income_tax, "minus");
    add("Social Security", r.social_security, "minus");
    add("Medicare" + (r.additional_medicare > 0 ? " (incl. additional 0.9%)" : ""), r.medicare + r.additional_medicare, "minus");
    add(D.states[st.state].income_tax ? names[st.state] + " income tax" : "State income tax (none in " + names[st.state] + ")", r.state_income_tax, "minus");
    r.state_payroll.forEach(function (p) { add(p.name, p.amount, "minus"); });
    add("Take-home pay", r.net, "total");
    add("Federal taxable income", r.federal_taxable, "memo");
    if (D.states[st.state].income_tax) add("State taxable income", r.state_taxable, "memo");
    panel.appendChild(el("div", { class: "tablewrap" }, [el("table", null, [thead, tbody])]));
    panel.appendChild(stateNotes(st.state));
  }

  // ---------- compare view ----------
  function renderCompare(panel) {
    var a = calc(jobA(), st.state);
    var b = calc(jobB(), st.b.state);
    warnings(hourWarnings(jobA()).concat(hourWarnings(jobB()))).forEach(function (n) { panel.appendChild(n); });

    var diffPer = per(b.net) - per(a.net);
    var diffYear = b.net - a.net;
    var verdict;
    if (Math.abs(diffYear) < 1) {
      verdict = "Both jobs take home about the same.";
    } else {
      verdict = "The other job takes home " + (st.freq === "annual"
        ? money(Math.abs(diffYear)) + " " + (diffYear > 0 ? "more" : "less") + " per year."
        : money(Math.abs(diffPer), true) + " " + (diffPer > 0 ? "more" : "less") + " per " + periodLabel() +
          " (" + money(Math.abs(diffYear)) + " a year).");
    }
    panel.appendChild(el("p", { class: "verdict" }, [el("strong", { text: verdict })]));

    var need = S.solveGrossForNet(function (w) {
      return E.computePaycheck(D, inputsFor(w, st.b.state)).net;
    }, a.net);
    if (need !== null && need > 0) {
      var sameState = st.state === st.b.state;
      panel.appendChild(el("p", { text: sameState
        ? "Same state: the difference comes from the pay itself."
        : "To take home what you do now, a job in " + names[st.b.state] + " would need to pay about " +
          money(Math.round(need / 100) * 100) + " gross a year (you earn " + money(a.wages) + " now)." }));
    }

    var thead = el("thead", null, [el("tr", null, [
      el("th", { scope: "col", text: "Per year" }),
      el("th", { scope: "col", text: "Current (" + st.state + ")" }),
      el("th", { scope: "col", text: "Other (" + st.b.state + ")" }),
      el("th", { scope: "col", text: "Difference" }),
    ])]);
    var tbody = el("tbody");
    function add(label, x, y, higherBetter, cls, cents) {
      var d = y - x;
      var cell = el("td", { class: Math.abs(d) < 0.005 ? "" : (d > 0) === higherBetter ? "pos" : "neg", text: signed(d, cents) });
      tbody.appendChild(row(label, [money(x, cents), money(y, cents), cell], cls));
    }
    add("Gross pay", a.wages, b.wages, true);
    add("Pre-tax savings & premiums", a.pretax_total, b.pretax_total, true);
    add("Federal income tax", a.federal_income_tax, b.federal_income_tax, false);
    add("Social Security & Medicare", a.fica_total, b.fica_total, false);
    add("State income tax", a.state_income_tax, b.state_income_tax, false);
    add("State payroll taxes", a.state_payroll_total, b.state_payroll_total, false);
    add("Take-home pay", a.net, b.net, true, "total");
    if (st.freq !== "annual") add("Take-home per " + periodLabel(), per(a.net), per(b.net), true, "total", true);
    panel.appendChild(el("div", { class: "tablewrap" }, [el("table", null, [thead, tbody])]));
    panel.appendChild(el("p", { class: "hint", text: "Pre-tax savings count toward the same gross pay, so more savings lowers take-home but is not a tax." }));
    panel.appendChild(stateNotes(st.state));
    if (st.b.state !== st.state) panel.appendChild(stateNotes(st.b.state));
  }

  // ---------- all-states view ----------
  var COLUMNS = [
    { key: "name", label: "State", dir: 1 },
    { key: "net", label: "Take-home", dir: -1 },
    { key: "total_tax", label: "Total tax", dir: 1 },
    { key: "effective_rate", label: "Tax rate", dir: 1 },
    { key: "state_income_tax", label: "Income tax", dir: 1 },
    { key: "state_payroll_total", label: "Payroll tax", dir: 1 },
  ];

  function statesResults() {
    var wages = S.annualGross(jobA());
    return E.compareStates(D, inputsFor(wages, st.state));
  }

  function renderStates(panel) {
    var job = jobA();
    var results = statesResults();
    var rank = {};
    results.forEach(function (r, i) { rank[r.state] = i + 1; });
    var rows = results.slice().sort(function (x, y) {
      var vx = sortKey === "name" ? names[x.state] : x[sortKey];
      var vy = sortKey === "name" ? names[y.state] : y[sortKey];
      if (vx < vy) return -sortDir;
      if (vx > vy) return sortDir;
      return rank[x.state] - rank[y.state];
    });

    warnings(hourWarnings(job).concat(results[0].warnings.map(function (w) { return "Adjusted to the 2026 limit: " + w + "."; })))
      .forEach(function (n) { panel.appendChild(n); });
    var best = results[0];
    var worst = results[results.length - 1];
    var wages = results[0].wages;
    panel.appendChild(el("p", { class: "verdict" }, [el("strong", {
      text: "At " + money(wages) + " gross, take-home ranges from " + money(per(worst.net), true) + " (" + names[worst.state] +
        ") to " + money(per(best.net), true) + " (" + names[best.state] + ") per " + periodLabel() + ".",
    })]));

    var headRow = el("tr", null, [el("th", { scope: "col", text: "#" })]);
    COLUMNS.forEach(function (c) {
      var th = el("th", { scope: "col", class: c.key === "name" ? "left" : "", "aria-sort": sortKey === c.key ? (sortDir > 0 ? "ascending" : "descending") : "none" });
      var label = c.key === "net" ? "Take-home / " + (st.freq === "annual" ? "year" : periodLabel().split(" ")[0]) : c.label;
      var btn = el("button", { type: "button", class: "sort", "data-sort": c.key, text: label });
      th.appendChild(btn);
      headRow.appendChild(th);
    });
    var tbody = el("tbody");
    rows.forEach(function (r) {
      var selected = r.state === st.state;
      var nameBtn = el("button", { type: "button", class: "linkbtn", "data-pick": r.state, text: names[r.state] });
      var tr = el("tr", selected ? { class: "sel", "aria-current": "true" } : null, [
        el("td", { text: String(rank[r.state]) }),
        el("th", { scope: "row", class: "left" }, [nameBtn, selected ? el("span", { class: "badge", text: "yours" }) : null]),
        el("td", { text: money(per(r.net), st.freq !== "annual") }),
        el("td", { text: money(r.total_tax) }),
        el("td", { text: pct(r.effective_rate) }),
        el("td", { text: money(r.state_income_tax) }),
        el("td", { text: money(r.state_payroll_total) }),
      ]);
      tbody.appendChild(tr);
    });
    panel.appendChild(el("div", { class: "tablewrap" }, [el("table", null, [el("thead", null, [headRow]), tbody])]));
    panel.appendChild(el("p", { class: "hint", text: "Uses your pay, filing status and pre-tax amounts. Tax columns are per year. Select a state name to see its full paycheck. State taxes only: living costs and local taxes are not compared." }));
  }

  // ---------- update loop ----------
  var TAB_IDS = ["paycheck", "compare", "states"];
  var renderers = { paycheck: renderPaycheck, compare: renderCompare, states: renderStates };

  function writeHash() {
    var h = S.toHash(st);
    try {
      history.replaceState(null, "", location.pathname + location.search + (h ? "#" + h : ""));
    } catch (e) { /* some sandboxes forbid history changes; sharing still works from the copied link */ }
  }

  function update() {
    try {
      fatal.hidden = true;
      applyVisibility();
      updateHints();
      TAB_IDS.forEach(function (id) {
        var active = id === st.tab;
        var tab = $("tab-" + id);
        tab.setAttribute("aria-selected", active ? "true" : "false");
        tab.tabIndex = active ? 0 : -1;
        $("panel-" + id).hidden = !active;
      });
      var panel = $("panel-" + st.tab);
      clear(panel);
      renderers[st.tab](panel);
      writeHash();
    } catch (err) {
      fatal.hidden = false;
      fatal.textContent = "Something went wrong while calculating: " + (err && err.message ? err.message : err);
    }
  }

  // ---------- share + export ----------
  var toastTimer = null;
  function toast(text) {
    var t = $("toast");
    t.textContent = text;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { t.textContent = ""; }, 5000);
  }

  function share() {
    writeHash();
    var url = location.href;
    var note = location.protocol === "file:" ? " This page is opened from a file, so the link only works on this computer until the page is hosted." : "";
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(url).then(
        function () { toast("Link copied." + note); },
        function () { showLinkBox(url); }
      );
    } else {
      showLinkBox(url);
    }
  }

  function showLinkBox(url) {
    var box = $("linkbox");
    if (!box) {
      box = el("input", { id: "linkbox", readonly: "readonly", "aria-label": "Share link" });
      $("toast").insertAdjacentElement("afterend", box);
    }
    box.value = url;
    box.select();
    toast("Copy the link below.");
  }

  function download(filename, text) {
    var blob = new Blob(["﻿" + text], { type: "text/csv;charset=utf-8" });
    var url = URL.createObjectURL(blob);
    var a = el("a", { href: url, download: filename });
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(function () { URL.revokeObjectURL(url); }, 2000);
  }

  function exportCsv() {
    var year = D.meta.tax_year;
    if (st.tab === "paycheck") {
      var r = calc(jobA(), st.state);
      download("paycheck-" + st.state + "-" + year + ".csv", S.paycheckCsv(r, names[st.state], st.freq));
    } else if (st.tab === "compare") {
      var a = calc(jobA(), st.state);
      var b = calc(jobB(), st.b.state);
      download("compare-" + st.state + "-vs-" + st.b.state + "-" + year + ".csv", S.compareCsv(a, b, names, st.freq));
    } else {
      download("states-" + year + ".csv", S.statesCsv(statesResults(), names, st.freq));
    }
    toast("CSV downloaded.");
  }

  // ---------- wire up ----------
  fillStateSelects();
  syncForm();
  $("vintage").textContent = "Tax year " + D.meta.tax_year + ". Data collected " + D.meta.retrieved +
    ": state rates from the Tax Foundation's 2026 tables (as of Jan 1, 2026) with later law changes applied for GA, SC, AR, WV and UT, federal figures from IRS Rev. Proc. 2025-32. " +
    "Each state's notes list its sources and how confident we are in the data.";

  $("inputs").addEventListener("input", onField);
  $("inputs").addEventListener("change", onField);
  $("share").addEventListener("click", share);
  $("export").addEventListener("click", exportCsv);
  Array.prototype.forEach.call(document.querySelectorAll("[data-tab]"), function (btn) {
    if (btn.getAttribute("role") !== "tab") return;
    btn.addEventListener("click", function () { st.tab = btn.dataset.tab; update(); });
    btn.addEventListener("keydown", function (e) {
      var i = TAB_IDS.indexOf(st.tab);
      if (e.key === "ArrowRight") i = (i + 1) % TAB_IDS.length;
      else if (e.key === "ArrowLeft") i = (i + TAB_IDS.length - 1) % TAB_IDS.length;
      else return;
      st.tab = TAB_IDS[i];
      update();
      $("tab-" + st.tab).focus();
    });
  });
  $("panel-states").addEventListener("click", function (e) {
    var t = e.target;
    if (!t.dataset) return;
    if (t.dataset.sort) {
      var col = COLUMNS.filter(function (c) { return c.key === t.dataset.sort; })[0];
      if (sortKey === col.key) sortDir = -sortDir;
      else { sortKey = col.key; sortDir = col.dir; }
      update();
    } else if (t.dataset.pick) {
      st.state = t.dataset.pick;
      st.tab = "paycheck";
      syncForm();
      update();
    }
  });
  window.addEventListener("hashchange", function () {
    var next = S.fromHash(location.hash, codes);
    if (S.toHash(next) !== S.toHash(st)) {
      st = next;
      syncForm();
      update();
    }
  });
  update();
})();
