import pytest

from pay_calc import (
    FICA_RATE,
    Deductions,
    compare_salaries,
    compare_wages,
    monthly_to_weekly,
    project_wage,
)


def test_fica_rate_is_social_security_plus_medicare():
    assert FICA_RATE == pytest.approx(0.062 + 0.0145)


def test_net_without_deductions_is_gross():
    assert Deductions().net(1000, weeks=2) == 1000


def test_net_applies_percentages_then_flat_garnishment():
    d = Deductions(local_rate=0.03, federal_rate=0.07, garnishment_weekly=100)
    assert d.percent_rate == pytest.approx(0.10)
    assert d.net(78000, weeks=52) == pytest.approx(78000 * 0.9 - 5200)


def test_monthly_to_weekly_uses_twelve_over_fifty_two():
    assert monthly_to_weekly(1300) == pytest.approx(300)
    assert monthly_to_weekly(0) == 0


def test_compare_salaries():
    d = Deductions(local_rate=0.03, federal_rate=0.07, garnishment_weekly=100)
    r = compare_salaries(52000, 78000, d)
    assert r.current_hourly == pytest.approx(25)
    assert r.hourly_difference == pytest.approx(12.5)
    assert r.weekly_pay == pytest.approx(1500)
    assert r.weekly_difference == pytest.approx(500)
    assert r.biweekly_pay == pytest.approx(3000)
    assert r.biweekly_difference == pytest.approx(1000)
    assert r.gross_difference == 26000
    assert r.net_annual_pay == pytest.approx(65000)


def test_compare_salaries_pay_cut_is_negative():
    r = compare_salaries(80000, 70000, Deductions())
    assert r.gross_difference == -10000
    assert r.hourly_difference < 0


def test_compare_wages_uses_hours_per_week():
    full_time = compare_wages(20, 25, hours_per_week=40)
    assert full_time.wage_difference == 5
    assert full_time.new_biweekly_income == pytest.approx(2000)
    assert full_time.new_annual_gross == pytest.approx(52000)

    part_time = compare_wages(20, 25, hours_per_week=30)
    assert part_time.new_biweekly_income == pytest.approx(1500)
    assert part_time.new_annual_gross == pytest.approx(39000)


def test_project_wage_with_overtime():
    d = Deductions(local_rate=0.03, federal_rate=0.07, garnishment_weekly=50)
    p = project_wage(20, hours_per_week=40, overtime_hours=10, deductions=d)
    assert p.total_hours == 50
    assert p.weekly_gross == pytest.approx(800 + 10 * 30)
    assert p.biweekly_gross == pytest.approx(2200)
    assert p.biweekly_net == pytest.approx(2200 * 0.9 - 100)
    assert p.annual_gross == pytest.approx(57200)
    assert p.annual_net == pytest.approx(57200 * 0.9 - 50 * 52)


def test_project_wage_without_overtime():
    p = project_wage(20, hours_per_week=40, overtime_hours=0, deductions=Deductions())
    assert p.weekly_gross == 800
    assert p.annual_net == p.annual_gross == pytest.approx(41600)
