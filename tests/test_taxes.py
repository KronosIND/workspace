"""Engine tests. Expected values are worked out by hand from the 2026 tables, not copied from output."""

import pytest

from pay_calc import Deductions
from taxes import (
    FILING_STATUSES,
    PaycheckInputs,
    bracket_tax,
    compare_states,
    compute_paycheck,
    estimated_deductions,
    load_data,
    marginal_rate,
)


@pytest.fixture(scope="module")
def data():
    return load_data()


def paycheck(wages, state="TX", status="single", **kw):
    return compute_paycheck(PaycheckInputs(wages, state, status, **kw))


# ------------------------------------------------------------------ brackets


def test_bracket_tax_is_progressive():
    brackets = [[0, 0.10], [10000, 0.20]]
    assert bracket_tax(brackets, 0) == 0
    assert bracket_tax(brackets, 5000) == pytest.approx(500)
    assert bracket_tax(brackets, 10000) == pytest.approx(1000)
    assert bracket_tax(brackets, 15000) == pytest.approx(1000 + 0.20 * 5000)


# ------------------------------------------------------------------- federal


def test_federal_single_100k():
    # taxable 83,900: 10% of 12,400 + 12% of 38,000 + 22% of 33,500
    b = paycheck(100_000)
    assert b.federal_taxable == pytest.approx(83_900)
    assert b.federal_income_tax == pytest.approx(1_240 + 4_560 + 7_370)


def test_federal_mfj_and_hoh_use_their_own_tables():
    # MFJ taxable 100,000 - 32,200 = 67,800: 10% of 24,800 + 12% of 43,000
    assert paycheck(100_000, status="mfj").federal_income_tax == pytest.approx(2_480 + 5_160)
    # HoH taxable 100,000 - 24,150 = 75,850: 10% of 17,700 + 12% of 49,750 + 22% of 8,400
    assert paycheck(100_000, status="hoh").federal_income_tax == pytest.approx(1_770 + 5_970 + 1_848)


def test_standard_deduction_floors_taxable_income_at_zero():
    b = paycheck(10_000)
    assert b.federal_taxable == 0 and b.federal_income_tax == 0


# ---------------------------------------------------------------------- FICA


def test_fica_below_wage_base_is_7_65_percent():
    b = paycheck(100_000)
    assert b.social_security == pytest.approx(6_200)
    assert b.medicare == pytest.approx(1_450)
    assert b.additional_medicare == 0


def test_social_security_stops_at_wage_base():
    b = paycheck(300_000)
    assert b.social_security == pytest.approx(184_500 * 0.062)
    assert b.medicare == pytest.approx(300_000 * 0.0145)


@pytest.mark.parametrize("status,threshold", [("single", 200_000), ("hoh", 200_000), ("mfj", 250_000)])
def test_additional_medicare_threshold_depends_on_filing_status(status, threshold):
    assert paycheck(threshold, status=status).additional_medicare == 0
    assert paycheck(threshold + 10_000, status=status).additional_medicare == pytest.approx(90)


# ----------------------------------------------------- pre-tax contributions


def test_401k_lowers_income_tax_but_not_fica():
    base, with_401k = paycheck(100_000), paycheck(100_000, k401=10_000)
    # taxable 73,900: 1,240 + 4,560 + 22% of 23,500
    assert with_401k.federal_income_tax == pytest.approx(1_240 + 4_560 + 5_170)
    assert with_401k.fica_total == pytest.approx(base.fica_total)


def test_hsa_and_health_premiums_lower_fica_too():
    b = paycheck(100_000, hsa=4_000, health=2_000)
    assert b.social_security == pytest.approx(94_000 * 0.062)
    assert b.medicare == pytest.approx(94_000 * 0.0145)


def test_contributions_are_clamped_with_a_warning():
    b = paycheck(100_000, k401=50_000, hsa=10_000)
    assert b.k401 == 24_500 and b.hsa == 4_400
    assert any("401(k)" in w for w in b.warnings) and any("HSA" in w for w in b.warnings)
    assert paycheck(100_000, hsa=9_000, hsa_coverage="family").hsa == 8_750


def test_contributions_cannot_exceed_wages():
    b = paycheck(5_000, k401=24_500, hsa=4_400, health=9_000)
    assert b.k401 + b.hsa + b.health <= 5_000


def test_net_pay_adds_up():
    b = paycheck(120_000, "CA", "mfj", k401=12_000, hsa=3_000, health=2_400)
    assert b.net == pytest.approx(b.wages - b.pretax_total - b.total_tax)
    assert b.total_tax == pytest.approx(
        b.federal_income_tax + b.fica_total + b.state_income_tax + b.state_payroll_total
    )


# ----------------------------------------------------------- state income tax


@pytest.mark.parametrize("state", ["TX", "FL", "NV", "SD", "TN", "WY", "AK", "NH"])
def test_no_income_tax_states(state):
    assert paycheck(100_000, state).state_income_tax == 0


def test_new_york_100k_single():
    # taxable 92,000 after the $8,000 standard deduction
    expected = 0.039 * 8_500 + 0.044 * 3_200 + 0.0515 * 2_200 + 0.054 * 66_750 + 0.059 * 11_350
    b = paycheck(100_000, "NY")
    assert b.state_income_tax == pytest.approx(expected)
    # DBL capped at $31.20, PFL capped at $411.91
    assert b.state_payroll_total == pytest.approx(31.20 + 411.91)


def test_south_carolina_2026_two_bracket_formula():
    # No SCIAD at this income (>= $95,000 AGI): 5.21% of 100,000 minus $966
    assert paycheck(100_000, "SC").state_income_tax == pytest.approx(0.0521 * 100_000 - 966)


def test_south_carolina_sciad_phases_out_in_ten_dollar_steps():
    assert paycheck(40_000, "SC").state_taxable == pytest.approx(25_000)        # full $15,000
    assert paycheck(67_500, "SC").state_taxable == pytest.approx(60_000)        # half ($7,500) left
    assert paycheck(95_000, "SC").state_taxable == pytest.approx(95_000)        # gone
    # mfj: $30,000 at $80,000 AGI
    assert paycheck(80_000, "SC", "mfj").state_taxable == pytest.approx(50_000)


def test_pennsylvania_does_not_exempt_401k_but_does_tax_flat():
    b = paycheck(100_000, "PA", k401=10_000)
    assert b.state_taxable == pytest.approx(100_000)
    assert b.state_income_tax == pytest.approx(3_070)
    assert b.state_payroll_total == pytest.approx(70)  # 0.07% employee UI


def test_california_taxes_hsa_but_not_401k():
    b = paycheck(100_000, "CA", k401=10_000, hsa=4_000)
    assert b.state_taxable == pytest.approx(100_000 - 10_000 - 5_540)  # HSA added back


def test_alabama_deducts_federal_income_tax():
    b = paycheck(100_000, "AL")
    taxable = 100_000 - 3_000 - 1_500 - 13_170
    assert b.state_taxable == pytest.approx(taxable)
    assert b.state_income_tax == pytest.approx(0.02 * 500 + 0.04 * 2_500 + 0.05 * (taxable - 3_000))


def test_mississippi_zero_bracket_then_four_percent():
    # taxable 50,000 - 2,300 - 6,000 = 41,700; first $10,000 untaxed
    assert paycheck(50_000, "MS").state_income_tax == pytest.approx(0.04 * 31_700)


def test_georgia_uses_the_2026_rate_and_deduction():
    assert paycheck(100_000, "GA").state_income_tax == pytest.approx(0.0499 * 85_000)


def test_utah_credit_phases_out():
    # tax 4.45% of 30,000 = 1,335; credit 966 - 1.3% * (30,000 - 18,213)
    credit = 966 - 0.013 * (30_000 - 18_213)
    assert paycheck(30_000, "UT").state_income_tax == pytest.approx(1_335 - credit)
    assert paycheck(100_000, "UT").state_income_tax == pytest.approx(4_450)


def test_oregon_exemption_credit_cliff():
    below, above = paycheck(100_000, "OR"), paycheck(100_001, "OR")
    # crossing $100,000 loses the $263 credit, so the tax jump is bigger than the marginal tax alone
    assert above.state_income_tax - below.state_income_tax > 200


def test_wisconsin_standard_deduction_phases_out_at_12_percent():
    wages = 20_119 + 10_000
    b = paycheck(wages, "WI")
    assert b.state_taxable == pytest.approx(wages - (13_960 - 0.12 * 10_000) - 700)


def test_arkansas_high_income_table_joins_the_bracket_table():
    # Just under and just over $94,700 of taxable income should be within a few dollars.
    low = paycheck(94_700 + 2_470, "AR").state_income_tax
    high = paycheck(94_701 + 2_470, "AR").state_income_tax
    assert abs(high - low) < 5


# ---------------------------------------------------------- state payroll taxes


def test_california_sdi_has_no_wage_cap():
    assert paycheck(500_000, "CA").state_payroll_total == pytest.approx(6_500)


def test_new_jersey_payroll_caps(data):
    b = paycheck(300_000, "NJ")
    expected = 44_800 * 0.003825 + 44_800 * 0.000425 + 171_100 * 0.0019 + 171_100 * 0.0023
    assert b.state_payroll_total == pytest.approx(expected)


def test_washington_has_payroll_tax_but_no_income_tax():
    b = paycheck(100_000, "WA")
    assert b.state_income_tax == 0
    assert b.state_payroll_total == pytest.approx(100_000 * 0.0080716 + 100_000 * 0.0058)


def test_hawaii_tdi_dollar_cap():
    assert paycheck(200_000, "HI").state_payroll_total == pytest.approx(390)


# ------------------------------------------------------------------ properties


@pytest.mark.parametrize("status", FILING_STATUSES)
def test_net_pay_never_falls_when_wages_rise(data, status):
    """A raise should never reduce take-home pay (catches bracket and phase-out mistakes)."""
    for state in data["states"]:
        previous = None
        for wages in range(0, 1_500_001, 5_000):
            net = compute_paycheck(PaycheckInputs(wages, state, status), data).net
            if previous is not None:
                assert net > previous - 1e-6, f"{state}/{status}: net fell at {wages}"
            previous = net


def test_taxes_are_never_negative(data):
    for state in data["states"]:
        for wages in (0, 1, 9_999, 33_333, 250_000):
            b = compute_paycheck(PaycheckInputs(wages, state), data)
            assert min(b.federal_income_tax, b.fica_total, b.state_income_tax, b.state_payroll_total) >= 0


def test_marginal_rate_in_the_12_percent_bracket():
    # taxable 43,900 -> 12% federal + 7.65% FICA, Texas has nothing else
    assert marginal_rate(PaycheckInputs(60_000, "TX")) == pytest.approx(0.12 + 0.0765)


def test_compare_states_is_sorted_best_first(data):
    results = compare_states(PaycheckInputs(90_000, "TX"), data=data)
    assert len(results) == 51
    nets = [r.net for r in results]
    assert nets == sorted(nets, reverse=True)
    assert results[-1].state in {"NY", "CA", "OR", "NJ", "MN", "HI", "DC", "ME", "VT", "CT"}


def test_estimated_deductions_reproduce_the_detailed_net():
    inputs = PaycheckInputs(95_000, "NJ", "mfj", k401=6_000, hsa=2_000, health=1_500)
    detailed = compute_paycheck(inputs)
    rates = estimated_deductions(inputs)
    assert isinstance(rates, Deductions)
    assert rates.net(95_000, 52) == pytest.approx(detailed.net)


# -------------------------------------------------------------------- failures


def test_rejects_bad_inputs():
    with pytest.raises(ValueError):
        paycheck(50_000, "ZZ")
    with pytest.raises(ValueError):
        paycheck(50_000, "TX", "widowed")
    with pytest.raises(ValueError):
        paycheck(50_000, "TX", hsa_coverage="plus-one")


def test_negative_wages_are_treated_as_zero():
    b = paycheck(-5_000, "CA")
    assert b.wages == 0 and b.total_tax == 0
