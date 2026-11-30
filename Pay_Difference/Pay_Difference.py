# Compilation mode, support OS specific.
# nuitka-project-if: {OS} in ("Windows", "Linux", "Darwin", "FreeBSD"):
#    nuitka-project: --onefile
# nuitka-project-if: {OS} not in ("Windows", "Linux", "Darwin", "FreeBSD"):
#    nuitka-project: --standalone
# nuitka-project: --include-data-files=../data/tax_2026.json=data/tax_2026.json

"""
Program name: Pay Difference Calculator
Author: JMcDonald
date: 06/06/23
note: Calculates pay, both hourly and salary, in USD and compares a current
      figure with a new one. All maths lives in pay_calc.py; this file only
      handles the prompts and the printed report.
"""

from __future__ import annotations

from typing import Callable, Optional

from pay_calc import (
    FICA_RATE,
    Deductions,
    compare_salaries,
    compare_wages,
    monthly_to_weekly,
    project_wage,
    WEEKS_PER_YEAR,
)
from taxes import FILING_STATUSES, PaycheckInputs, estimated_deductions, load_data

FILING_CHOICES = {"s": "single", "m": "mfj", "h": "hoh"}

InputFn = Callable[[str], str]

MAX_HOURS_PER_WEEK = 168  # hours in a week


def money(amount: float) -> str:
    return f"${amount:,.2f}"


def ask_yn(prompt: str, input_fn: InputFn = input) -> bool:
    """Ask a yes/no question until the user answers y or n."""
    while True:
        answer = input_fn(f"{prompt} (y/n) ").strip().lower()
        if answer in ("y", "yes"):
            return True
        if answer in ("n", "no"):
            return False
        print("Please answer y or n.")


def ask_float(
    prompt: str,
    minimum: Optional[float] = 0.0,
    maximum: Optional[float] = None,
    default: Optional[float] = None,
    input_fn: InputFn = input,
) -> float:
    """Ask for a number until the answer parses and is within range.

    A blank answer returns ``default`` when one is given.
    """
    while True:
        raw = input_fn(prompt).strip().replace(",", "").lstrip("$")
        if raw == "" and default is not None:
            return default
        try:
            value = float(raw)
        except ValueError:
            print("Please enter a valid number.")
            continue
        if minimum is not None and value < minimum:
            print(f"Please enter a number that is at least {minimum:g}.")
            continue
        if maximum is not None and value > maximum:
            print(f"Please enter a number that is at most {maximum:g}.")
            continue
        return value


def ask_percent(prompt: str, input_fn: InputFn = input) -> float:
    """Ask for a percentage (0-100) and return it as a fraction."""
    return ask_float(prompt, minimum=0.0, maximum=100.0, input_fn=input_fn) / 100


def ask_state(prompt: str, input_fn: InputFn = input) -> str:
    """Ask for a two-letter state code (DC allowed) until it is one the tax data knows."""
    states = load_data()["states"]
    while True:
        code = input_fn(prompt).strip().upper()
        if code in states:
            return code
        print("Please enter a two-letter state code such as TX, CA or DC.")


def ask_filing_status(prompt: str, input_fn: InputFn = input) -> str:
    while True:
        answer = input_fn(prompt).strip().lower()[:1] or "s"
        if answer in FILING_CHOICES:
            return FILING_CHOICES[answer]
        print("Please answer s (single), m (married filing jointly) or h (head of household).")


def ask_tax_estimate(name: str, annual_wages: float, input_fn: InputFn = input) -> Deductions:
    """Estimate federal, FICA and state taxes from the 2026 tables and return them as flat rates."""
    state = ask_state("Which state do you work in (two-letter code, e.g. TX)? ", input_fn)
    status = ask_filing_status(
        "Filing status: s = single, m = married filing jointly, h = head of household [s]: ", input_fn
    )
    k401 = ask_float("Annual pre-tax 401(k) contribution? $ (Enter for 0) ", default=0.0, input_fn=input_fn)
    hsa = ask_float("Annual HSA contribution? $ (Enter for 0) ", default=0.0, input_fn=input_fn)
    health = ask_float("Annual pre-tax health premiums? $ (Enter for 0) ", default=0.0, input_fn=input_fn)

    inputs = PaycheckInputs(annual_wages, state, status, k401=k401, hsa=hsa, health=health)
    deductions = estimated_deductions(inputs)
    print(
        f"Estimated on {money(annual_wages)} a year: federal income tax {deductions.federal_rate:.1%}, "
        f"FICA {deductions.fica_rate:.1%}, state income + payroll tax {deductions.local_rate:.1%} of gross."
    )
    print("These are 2026 estimates (standard deduction only, no local taxes); see the README for limits.")
    return deductions


def ask_deductions(
    name: str, input_fn: InputFn = input, estimate_wages: Optional[float] = None
) -> Deductions:
    """Collect tax and garnishment deductions.

    When ``estimate_wages`` (annual gross) is given, first offer to estimate taxes from state and
    filing status instead of asking for each rate by hand.
    """
    local_rate = 0.0
    federal_rate = 0.0
    fica_rate = 0.0
    contributions_weekly = 0.0
    garnishment_weekly = 0.0

    estimated = False
    if estimate_wages is not None and estimate_wages > 0:
        if ask_yn(
            f"{name}, would you like to estimate taxes from your state and filing status?", input_fn
        ):
            estimate = ask_tax_estimate(name, estimate_wages, input_fn)
            local_rate = estimate.local_rate
            federal_rate = estimate.federal_rate
            fica_rate = estimate.fica_rate
            contributions_weekly = estimate.contributions_weekly
            estimated = True

    if not estimated:
        if ask_yn(f"{name}, would you like to input your local/state tax rate?", input_fn):
            local_rate = ask_percent("What is your local/state tax rate percentage? ", input_fn)
        if ask_yn(f"{name}, would you like to deduct federal income tax?", input_fn):
            federal_rate = ask_percent(
                "What is your federal income tax rate percentage (your effective rate)? ", input_fn
            )
        if ask_yn(
            f"{name}, would you like to deduct FICA (Social Security + Medicare, {FICA_RATE:.2%})?",
            input_fn,
        ):
            fica_rate = FICA_RATE
    if ask_yn(
        f"{name}, would you like to include any garnishments? (e.g. child support or alimony)",
        input_fn,
    ):
        monthly = ask_float("What is the monthly garnishment amount? $", input_fn=input_fn)
        garnishment_weekly = monthly_to_weekly(monthly)

    return Deductions(
        local_rate=local_rate,
        federal_rate=federal_rate,
        fica_rate=fica_rate,
        garnishment_weekly=garnishment_weekly,
        contributions_weekly=contributions_weekly,
    )


def run_salary(name: str, input_fn: InputFn = input) -> None:
    current = ask_float("How much do you currently make per year? $", input_fn=input_fn)
    new = ask_float("What is the new salary? $", input_fn=input_fn)
    deductions = ask_deductions(name, input_fn, estimate_wages=new)

    result = compare_salaries(current, new, deductions)
    print(f"Your current hourly rate is {money(result.current_hourly)}")
    print(f"Your hourly pay difference is {money(result.hourly_difference)}")
    print(f"Your estimated weekly pay difference is {money(result.weekly_difference)}")
    print(f"Your estimated weekly pay is {money(result.weekly_pay)}")
    print(f"Your estimated bi-weekly pay difference is {money(result.biweekly_difference)}")
    print(f"Your estimated bi-weekly pay is {money(result.biweekly_pay)}")
    print(f"Your estimated gross pay difference is {money(result.gross_difference)}")
    print(f"Your estimated annual net pay is {money(result.net_annual_pay)}")


def run_hourly(name: str, input_fn: InputFn = input) -> None:
    current_wage = ask_float("What is your current wage? $", input_fn=input_fn)
    hours = ask_float(
        "How many hours do you expect to work per week? ",
        maximum=MAX_HOURS_PER_WEEK,
        input_fn=input_fn,
    )
    deductions = ask_deductions(
        name, input_fn, estimate_wages=current_wage * hours * WEEKS_PER_YEAR
    )

    wage = current_wage
    if ask_yn(f"{name}, do you want to input a projected wage?", input_fn):
        wage = ask_float("What is your projected wage? $", input_fn=input_fn)
        comparison = compare_wages(current_wage, wage, hours)
        print(f"Your pay difference is {money(comparison.wage_difference)} per hour")
        print(f"Your new bi-weekly income is {money(comparison.new_biweekly_income)}")
        print(f"Your new gross annual income is {money(comparison.new_annual_gross)}")

    overtime = 0.0
    if ask_yn(
        f"{name}, are you interested in finding out how much you could make per week "
        "with overtime?",
        input_fn,
    ):
        overtime = ask_float(
            "How many hours do you project to work over 40? ",
            maximum=MAX_HOURS_PER_WEEK,
            input_fn=input_fn,
        )

    projection = project_wage(wage, hours, overtime, deductions)
    print(
        f"Your projected weekly pay is {money(projection.weekly_gross)} "
        f"for {projection.total_hours:g} hours"
    )
    print(f"Your projected bi-weekly gross is {money(projection.biweekly_gross)}")
    print(f"Your projected bi-weekly net is {money(projection.biweekly_net)}")
    print(
        f"Your projected annual gross is {money(projection.annual_gross)} "
        "(based on working all 52 weeks)"
    )
    print(f"Your projected annual net is {money(projection.annual_net)}")


def main(input_fn: InputFn = input) -> None:
    print("Pay Calculator with Difference Calculation By Josh McDonald")
    name = input_fn("What is your name? ").strip() or "friend"
    while True:
        if ask_yn(f"{name}, are you salaried?", input_fn):
            run_salary(name, input_fn)
        else:
            run_hourly(name, input_fn)
        if not ask_yn(f"{name}, do you want to perform another calculation?", input_fn):
            print(f"{name}, thank you for using my calculator!")
            return


if __name__ == "__main__":
    try:
        main()
    except (EOFError, KeyboardInterrupt):
        print("\nGoodbye!")
