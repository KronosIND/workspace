"""2026 U.S. paycheck tax estimator: federal, FICA, state income tax, state payroll taxes.

Pure functions only (no input/print). Every number comes from ``data/tax_2026.json``;
``web/engine.js`` is a line-for-line port that must agree with this module (see
``tests/vectors.json`` and the ``node --test`` suite).

Scope and simplifications (the UI repeats these):

* One wage earner (or a married couple with a single combined wage figure) with W-2 wages only.
* Standard deduction only; no itemizing, dependents, or tax credits except where a state's
  standard relief is itself a credit (NE, OR, UT, IA).
* Local income taxes (cities, counties, school districts) are not included.
* Head of household uses the single-filer state brackets unless a state's data says otherwise.
* Nothing is rounded here; callers round for display.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from pay_calc import Deductions

_HERE = Path(__file__).resolve().parent
# Repo layout puts the data next to this package; a Nuitka --onefile build bundles it beside the script.
DATA_PATH = next(
    (p for p in (_HERE.parent / "data" / "tax_2026.json", _HERE / "data" / "tax_2026.json") if p.exists()),
    _HERE.parent / "data" / "tax_2026.json",
)
FILING_STATUSES = ("single", "mfj", "hoh")
HSA_COVERAGES = ("self", "family")
WEEKS_PER_YEAR = 52


@lru_cache(maxsize=4)
def _load(path: str) -> Dict[str, Any]:
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def load_data(path: Optional[Path] = None) -> Dict[str, Any]:
    """Load the canonical tax data (cached). Treat the result as read-only."""
    return _load(str(path or DATA_PATH))


@dataclass(frozen=True)
class PaycheckInputs:
    wages: float
    state: str
    filing_status: str = "single"
    k401: float = 0.0
    hsa: float = 0.0
    hsa_coverage: str = "self"
    health: float = 0.0


@dataclass(frozen=True)
class Breakdown:
    state: str
    filing_status: str
    wages: float
    k401: float
    hsa: float
    health: float
    federal_taxable: float
    federal_income_tax: float
    social_security: float
    medicare: float
    additional_medicare: float
    state_taxable: float
    state_income_tax: float
    state_payroll: Tuple[Tuple[str, float], ...]
    state_payroll_total: float
    fica_total: float
    total_tax: float
    net: float
    warnings: Tuple[str, ...] = field(default_factory=tuple)

    @property
    def pretax_total(self) -> float:
        return self.k401 + self.hsa + self.health

    @property
    def effective_rate(self) -> float:
        return self.total_tax / self.wages if self.wages > 0 else 0.0

    def to_dict(self) -> Dict[str, Any]:
        out = asdict(self)
        out["state_payroll"] = [[name, amount] for name, amount in self.state_payroll]
        out["warnings"] = list(self.warnings)
        return out


# --------------------------------------------------------------------------- helpers

def bracket_tax(brackets: List[List[float]], income: float) -> float:
    """Progressive tax. ``brackets`` is [[lower_bound, rate], ...] sorted ascending from 0."""
    if income <= 0:
        return 0.0
    tax = 0.0
    for i, (lower, rate) in enumerate(brackets):
        if income <= lower:
            break
        upper = brackets[i + 1][0] if i + 1 < len(brackets) else math.inf
        tax += (min(income, upper) - lower) * rate
    return tax


def _by_status(table: Dict[str, Any], status: str) -> Any:
    """Look up a per-filing-status value; head of household falls back to single."""
    if status in table and table[status] is not None:
        return table[status]
    return table.get("single")


def clamp_contributions(
    data: Dict[str, Any], wages: float, k401: float, hsa: float, hsa_coverage: str, health: float
) -> Tuple[float, float, float, List[str]]:
    """Clamp pre-tax inputs to legal limits and to available wages."""
    limits = data["federal"]["limits"]
    warnings: List[str] = []
    hsa_limit = limits["hsa_family"] if hsa_coverage == "family" else limits["hsa_self"]

    def clamp(value: float, ceiling: float, label: str) -> float:
        value = max(0.0, value)
        if value > ceiling:
            warnings.append(f"{label} reduced to {ceiling:,.0f}")
            return ceiling
        return value

    k401 = clamp(k401, min(limits["k401"], max(wages, 0.0)), "401(k)")
    hsa = clamp(hsa, min(hsa_limit, max(wages - k401, 0.0)), "HSA")
    health = clamp(health, max(wages - k401 - hsa, 0.0), "Health premiums")
    return k401, hsa, health, warnings


def federal_income_tax(data: Dict[str, Any], status: str, taxable: float) -> float:
    return bracket_tax(data["federal"]["brackets"][status], taxable)


def fica(data: Dict[str, Any], status: str, fica_wages: float) -> Tuple[float, float, float]:
    cfg = data["federal"]["fica"]
    social_security = min(fica_wages, cfg["social_security_wage_base"]) * cfg["social_security_rate"]
    medicare = fica_wages * cfg["medicare_rate"]
    threshold = _by_status(cfg["additional_medicare_threshold"], status)
    additional = max(0.0, fica_wages - threshold) * cfg["additional_medicare_rate"]
    return social_security, medicare, additional


def state_income_tax(
    data: Dict[str, Any],
    state: str,
    status: str,
    wages: float,
    k401: float,
    hsa: float,
    health: float,
    federal_tax: float,
) -> Tuple[float, float]:
    """Return (state taxable income, state income tax)."""
    income_tax = data["states"][state]["income_tax"]
    if income_tax is None:
        return 0.0, 0.0

    conformity = income_tax.get("conformity", {})
    special = income_tax.get("special", {})

    agi = wages - health
    if conformity.get("hsa", True):
        agi -= hsa
    if conformity.get("k401", True):
        agi -= k401

    std = 0.0
    if income_tax.get("std"):
        std = _by_status(income_tax["std"], status)
        phase = special.get("std_phaseout")
        if phase:
            start = _by_status(phase["start"], status)
            std = max(0.0, std - phase["rate"] * max(0.0, agi - start))

    exemption = 0.0
    if income_tax.get("exemption"):
        exemption = _by_status(income_tax["exemption"], status)
        phase = special.get("exemption_phaseout")
        if phase:
            kind = phase["type"]
            if kind == "cliff":
                if agi > _by_status(phase, status):
                    exemption = 0.0
            elif kind == "tiers":
                multiplier = 0.0
                for bound, mult in _by_status(phase, status):
                    if agi <= bound:
                        multiplier = mult
                        break
                exemption = exemption * multiplier
            elif kind == "linear":
                start = _by_status(phase["start"], status)
                exemption = max(0.0, exemption - phase["rate"] * max(0.0, agi - start))

    sciad = 0.0
    if "sciad" in special:
        cfg = _by_status(special["sciad"], status)
        if agi <= cfg["start"]:
            sciad = cfg["amount"]
        elif agi >= cfg["end"]:
            sciad = 0.0
        else:
            reduction = cfg["amount"] * (agi - cfg["start"]) / (cfg["end"] - cfg["start"])
            sciad = cfg["amount"] - math.floor(reduction / 10.0) * 10.0

    federal_deduction = 0.0
    if "federal_tax_deduction" in special:
        cfg = special["federal_tax_deduction"]
        limit = cfg.get("limit")
        if limit is None:
            federal_deduction = federal_tax
        else:
            factor = 1.0
            if cfg.get("phaseout"):
                lo, hi = _by_status(cfg["phaseout"], status)
                if agi >= hi:
                    factor = 0.0
                elif agi > lo:
                    factor = (hi - agi) / (hi - lo)
            federal_deduction = min(federal_tax, limit * factor)

    taxable = max(0.0, agi - std - exemption - sciad - federal_deduction)
    tax = bracket_tax(_by_status(income_tax["brackets"], status), taxable)

    high = special.get("high_income_formula")
    if high and taxable > high["threshold"]:
        adjustment = max(0.0, high["adjustment_slope"] * (high["adjustment_end"] - taxable))
        tax = high["rate"] * taxable + high["constant"] - adjustment

    credit = 0.0
    if income_tax.get("credits"):
        credit = _by_status(income_tax["credits"], status)
        cliff = special.get("credit_cliff")
        if cliff and agi > _by_status(cliff, status):
            credit = 0.0
        phase = special.get("credit_phaseout")
        if phase:
            start = _by_status(phase["start"], status)
            credit = max(0.0, credit - phase["rate"] * max(0.0, taxable - start))
    tax = max(0.0, tax - credit)
    return taxable, tax


def state_payroll_taxes(data: Dict[str, Any], state: str, fica_wages: float) -> List[Tuple[str, float]]:
    items = []
    for item in data["states"][state]["payroll"]:
        base = fica_wages
        if item.get("wage_cap") is not None:
            base = min(base, item["wage_cap"])
        amount = base * item["rate"]
        if item.get("dollar_cap") is not None:
            amount = min(amount, item["dollar_cap"])
        items.append((item["name"], amount))
    return items


# --------------------------------------------------------------------------- public API

def compute_paycheck(inputs: PaycheckInputs, data: Optional[Dict[str, Any]] = None) -> Breakdown:
    """Estimate annual taxes and take-home pay for ``inputs``."""
    data = data or load_data()
    if inputs.filing_status not in FILING_STATUSES:
        raise ValueError(f"filing_status must be one of {FILING_STATUSES}")
    if inputs.state not in data["states"]:
        raise ValueError(f"unknown state: {inputs.state!r}")
    if inputs.hsa_coverage not in HSA_COVERAGES:
        raise ValueError(f"hsa_coverage must be one of {HSA_COVERAGES}")

    status = inputs.filing_status
    wages = max(0.0, inputs.wages)
    k401, hsa, health, warnings = clamp_contributions(
        data, wages, inputs.k401, inputs.hsa, inputs.hsa_coverage, inputs.health
    )

    fica_wages = wages - health - hsa
    std = data["federal"]["standard_deduction"][status]
    federal_taxable = max(0.0, wages - k401 - health - hsa - std)
    federal_tax = federal_income_tax(data, status, federal_taxable)
    social_security, medicare, additional = fica(data, status, fica_wages)

    state_taxable, state_tax = state_income_tax(
        data, inputs.state, status, wages, k401, hsa, health, federal_tax
    )
    payroll = state_payroll_taxes(data, inputs.state, fica_wages)
    payroll_total = sum(amount for _, amount in payroll)

    fica_total = social_security + medicare + additional
    total_tax = federal_tax + fica_total + state_tax + payroll_total
    net = wages - k401 - hsa - health - total_tax

    return Breakdown(
        state=inputs.state,
        filing_status=status,
        wages=wages,
        k401=k401,
        hsa=hsa,
        health=health,
        federal_taxable=federal_taxable,
        federal_income_tax=federal_tax,
        social_security=social_security,
        medicare=medicare,
        additional_medicare=additional,
        state_taxable=state_taxable,
        state_income_tax=state_tax,
        state_payroll=tuple(payroll),
        state_payroll_total=payroll_total,
        fica_total=fica_total,
        total_tax=total_tax,
        net=net,
        warnings=tuple(warnings),
    )


def marginal_rate(inputs: PaycheckInputs, data: Optional[Dict[str, Any]] = None, step: float = 1000.0) -> float:
    """Combined tax on the next ``step`` dollars of wages, as a fraction."""
    data = data or load_data()
    base = compute_paycheck(inputs, data)
    bumped = compute_paycheck(
        PaycheckInputs(
            wages=inputs.wages + step,
            state=inputs.state,
            filing_status=inputs.filing_status,
            k401=inputs.k401,
            hsa=inputs.hsa,
            hsa_coverage=inputs.hsa_coverage,
            health=inputs.health,
        ),
        data,
    )
    return (bumped.total_tax - base.total_tax) / step


def compare_states(
    inputs: PaycheckInputs, states: Optional[Iterable[str]] = None, data: Optional[Dict[str, Any]] = None
) -> List[Breakdown]:
    """Take-home pay for the same job in each state, best first."""
    data = data or load_data()
    codes = list(states) if states is not None else list(data["states"])
    results = [
        compute_paycheck(
            PaycheckInputs(
                wages=inputs.wages,
                state=code,
                filing_status=inputs.filing_status,
                k401=inputs.k401,
                hsa=inputs.hsa,
                hsa_coverage=inputs.hsa_coverage,
                health=inputs.health,
            ),
            data,
        )
        for code in codes
    ]
    return sorted(results, key=lambda b: (-b.net, b.state))


def estimated_deductions(inputs: PaycheckInputs, data: Optional[Dict[str, Any]] = None) -> Deductions:
    """Convert the detailed estimate into the flat rates the CLI comparison uses.

    The rates are effective rates on gross wages, so they are exact at ``inputs.wages`` and a
    reasonable approximation for nearby pay levels.
    """
    result = compute_paycheck(inputs, data)
    if result.wages <= 0:
        return Deductions()
    return Deductions(
        local_rate=(result.state_income_tax + result.state_payroll_total) / result.wages,
        federal_rate=result.federal_income_tax / result.wages,
        fica_rate=result.fica_total / result.wages,
        contributions_weekly=result.pretax_total / WEEKS_PER_YEAR,
    )


# --------------------------------------------------------------------------- data validation

def validate_data(data: Dict[str, Any]) -> List[str]:
    """Return a list of problems with the tax data (empty means it is well-formed)."""
    problems: List[str] = []
    sources = data.get("meta", {}).get("sources", {})

    def check_brackets(label: str, brackets: Any, max_rate: float = 0.2) -> None:
        if not brackets or brackets[0][0] != 0:
            problems.append(f"{label}: brackets must start at 0")
            return
        lowers = [b[0] for b in brackets]
        if lowers != sorted(set(lowers)):
            problems.append(f"{label}: bracket lower bounds must be strictly ascending")
        for lower, rate in brackets:
            if not (0 <= rate <= max_rate):
                problems.append(f"{label}: rate {rate} out of range")

    federal = data.get("federal", {})
    for status in FILING_STATUSES:
        check_brackets(f"federal/{status}", federal.get("brackets", {}).get(status), max_rate=0.5)
        if status not in federal.get("standard_deduction", {}):
            problems.append(f"federal: missing standard deduction for {status}")
    for source_id in federal.get("sources", []):
        if source_id not in sources:
            problems.append(f"federal: unknown source {source_id}")

    states = data.get("states", {})
    if len(states) != 51:
        problems.append(f"expected 51 states (50 + DC), found {len(states)}")
    for code, entry in states.items():
        if len(code) != 2 or not code.isupper():
            problems.append(f"{code}: state key must be a two-letter postal code")
        if not entry.get("name"):
            problems.append(f"{code}: missing name")
        if entry.get("confidence") not in ("high", "medium", "low"):
            problems.append(f"{code}: confidence must be high/medium/low")
        for source_id in entry.get("sources", []):
            if source_id not in sources:
                problems.append(f"{code}: unknown source {source_id}")
        income_tax = entry.get("income_tax")
        if income_tax is not None:
            for status in ("single", "mfj"):
                check_brackets(f"{code}/{status}", income_tax.get("brackets", {}).get(status))
        for item in entry.get("payroll", []):
            if not (0 < item["rate"] < 0.05):
                problems.append(f"{code}: payroll rate {item['rate']} for {item['name']} out of range")
            if item.get("source") and item["source"] not in sources:
                problems.append(f"{code}: unknown payroll source {item['source']}")
    for source_id, source in sources.items():
        if not source.get("url", "").startswith("https://"):
            problems.append(f"source {source_id}: url must be https")
        if not source.get("retrieved"):
            problems.append(f"source {source_id}: missing retrieved date")
    return problems
