"""Pure pay calculations for the Pay Difference calculator.

Nothing in this module reads input or prints, so every function can be tested
directly. The command-line front end lives in ``Pay_Difference.py``.

Assumptions (all estimates, not tax advice):

* A year has 52 weeks and a full-time year is 2,080 hours (40 h x 52 wk).
* Overtime is paid at 1.5x the hourly wage.
* Tax rates are flat percentages applied to gross pay. FICA is the flat 7.65%
  employee share (6.2% Social Security + 1.45% Medicare); it does not model the
  Social Security wage-base cap or the Additional Medicare Tax.
* Garnishments are fixed dollar amounts, so they are tracked per week and
  subtracted after percentage-based deductions.
"""

from __future__ import annotations

from dataclasses import dataclass

WEEKS_PER_YEAR = 52
STANDARD_HOURS_PER_YEAR = 2080
OVERTIME_MULTIPLIER = 1.5

# Employee share of FICA: 6.2% Social Security + 1.45% Medicare.
FICA_RATE = 0.0765


@dataclass(frozen=True)
class Deductions:
    """Everything taken out of gross pay.

    Rates are fractions (0.0765 means 7.65%). ``garnishment_weekly`` is dollars
    per week. ``contributions_weekly`` is voluntary pre-tax savings (401(k), HSA,
    health premiums) in dollars per week; it comes out of take-home pay but, unlike
    a garnishment, it also lowers taxes (see ``taxes.estimated_deductions``).
    """

    local_rate: float = 0.0
    federal_rate: float = 0.0
    fica_rate: float = 0.0
    garnishment_weekly: float = 0.0
    contributions_weekly: float = 0.0

    @property
    def percent_rate(self) -> float:
        """Combined percentage-based deduction rate."""
        return self.local_rate + self.federal_rate + self.fica_rate

    def net(self, gross: float, weeks: float) -> float:
        """Take-home pay for ``gross`` earned over ``weeks`` weeks."""
        return (
            gross * (1 - self.percent_rate)
            - self.garnishment_weekly * weeks
            - self.contributions_weekly * weeks
        )


def monthly_to_weekly(monthly_amount: float) -> float:
    """Convert a monthly dollar amount to its weekly equivalent (12 / 52)."""
    return monthly_amount * 12 / WEEKS_PER_YEAR


@dataclass(frozen=True)
class SalaryComparison:
    current_hourly: float
    hourly_difference: float
    weekly_pay: float
    weekly_difference: float
    biweekly_pay: float
    biweekly_difference: float
    gross_difference: float
    net_annual_pay: float


def compare_salaries(current: float, new: float, deductions: Deductions) -> SalaryComparison:
    """Compare a current annual salary with a new one."""
    gross_difference = new - current
    return SalaryComparison(
        current_hourly=current / STANDARD_HOURS_PER_YEAR,
        hourly_difference=(new - current) / STANDARD_HOURS_PER_YEAR,
        weekly_pay=new / WEEKS_PER_YEAR,
        weekly_difference=gross_difference / WEEKS_PER_YEAR,
        biweekly_pay=new / (WEEKS_PER_YEAR / 2),
        biweekly_difference=gross_difference / (WEEKS_PER_YEAR / 2),
        gross_difference=gross_difference,
        net_annual_pay=deductions.net(new, WEEKS_PER_YEAR),
    )


@dataclass(frozen=True)
class WageComparison:
    wage_difference: float
    new_biweekly_income: float
    new_annual_gross: float


def compare_wages(current_wage: float, new_wage: float, hours_per_week: float) -> WageComparison:
    """Compare a current hourly wage with a projected one at the same weekly hours."""
    return WageComparison(
        wage_difference=new_wage - current_wage,
        new_biweekly_income=new_wage * hours_per_week * 2,
        new_annual_gross=new_wage * hours_per_week * WEEKS_PER_YEAR,
    )


@dataclass(frozen=True)
class WageProjection:
    total_hours: float
    weekly_gross: float
    biweekly_gross: float
    biweekly_net: float
    annual_gross: float
    annual_net: float


def project_wage(
    wage: float,
    hours_per_week: float,
    overtime_hours: float,
    deductions: Deductions,
) -> WageProjection:
    """Project pay for an hourly wage, with optional weekly overtime hours."""
    weekly_gross = wage * hours_per_week + overtime_hours * wage * OVERTIME_MULTIPLIER
    biweekly_gross = weekly_gross * 2
    annual_gross = weekly_gross * WEEKS_PER_YEAR
    return WageProjection(
        total_hours=hours_per_week + overtime_hours,
        weekly_gross=weekly_gross,
        biweekly_gross=biweekly_gross,
        biweekly_net=deductions.net(biweekly_gross, 2),
        annual_gross=annual_gross,
        annual_net=deductions.net(annual_gross, WEEKS_PER_YEAR),
    )
