"""Tests for the prompt helpers and the end-to-end CLI flows."""

import pytest

import Pay_Difference as cli
from pay_calc import FICA_RATE


def scripted(*answers):
    """Return an input function that replays ``answers`` and fails if it runs out."""
    it = iter(answers)

    def _input(prompt=""):
        try:
            return next(it)
        except StopIteration:  # pragma: no cover - only hit on a test bug
            raise AssertionError(f"ran out of scripted answers at prompt: {prompt!r}")

    return _input


# ---------------------------------------------------------------- ask_yn


@pytest.mark.parametrize("answer,expected", [("y", True), ("Y", True), (" yes ", True),
                                             ("n", False), ("N", False), ("no", False)])
def test_ask_yn_accepts_yes_and_no(answer, expected):
    assert cli.ask_yn("Q?", scripted(answer)) is expected


def test_ask_yn_reprompts_on_invalid_answer(capsys):
    assert cli.ask_yn("Q?", scripted("maybe", "", "y")) is True
    assert capsys.readouterr().out.count("Please answer y or n.") == 2


def test_ask_yn_survives_thousands_of_bad_answers():
    # The old implementation recursed on every bad answer and hit RecursionError.
    answers = ["x"] * 5000 + ["n"]
    assert cli.ask_yn("Q?", scripted(*answers)) is False


# -------------------------------------------------------------- ask_float


def test_ask_float_parses_money_formatting():
    assert cli.ask_float("$? ", input_fn=scripted("$1,234.50")) == 1234.5


def test_ask_float_rejects_text_negative_and_over_max(capsys):
    value = cli.ask_float("n? ", maximum=10, input_fn=scripted("abc", "-1", "11", "7"))
    assert value == 7
    out = capsys.readouterr().out
    assert "valid number" in out
    assert "at least 0" in out
    assert "at most 10" in out


def test_ask_float_blank_uses_default():
    assert cli.ask_float("n? ", default=3.5, input_fn=scripted("")) == 3.5


def test_ask_percent_returns_fraction():
    assert cli.ask_percent("%? ", scripted("7.5")) == pytest.approx(0.075)


# ---------------------------------------------------------- ask_deductions


def test_no_deductions():
    d = cli.ask_deductions("Josh", scripted("n", "n", "n", "n"))
    assert d.percent_rate == 0
    assert d.garnishment_weekly == 0


def test_garnishment_asks_for_a_dollar_amount_not_a_tax_rate():
    """Regression: answering 'y' to garnishments used to ask for a tax rate."""
    prompts = []

    def recording(answers):
        it = iter(answers)

        def _input(prompt=""):
            prompts.append(prompt)
            return next(it)

        return _input

    d = cli.ask_deductions("Josh", recording(["n", "n", "n", "y", "1300"]))
    assert d.garnishment_weekly == pytest.approx(300)  # $1,300/month -> $300/week
    assert d.local_rate == 0
    assert "garnishment amount" in prompts[-1]
    assert not any("tax rate percentage" in p for p in prompts)


def test_fica_is_separate_from_federal_income_tax():
    d = cli.ask_deductions("Josh", scripted("y", "5", "y", "12", "y", "n"))
    assert d.local_rate == pytest.approx(0.05)
    assert d.federal_rate == pytest.approx(0.12)
    assert d.fica_rate == pytest.approx(FICA_RATE)
    assert d.percent_rate == pytest.approx(0.05 + 0.12 + FICA_RATE)


# ------------------------------------------------- tax estimate (state-based)


def test_ask_state_retries_until_a_known_code(capsys):
    assert cli.ask_state("State? ", scripted("", "ZZ", "Texas", " ca ")) == "CA"
    assert capsys.readouterr().out.count("two-letter state code") == 3


def test_ask_state_accepts_dc():
    assert cli.ask_state("State? ", scripted("dc")) == "DC"


@pytest.mark.parametrize("answer,expected", [("", "single"), ("s", "single"), ("M", "mfj"),
                                             (" married", "mfj"), ("h", "hoh"), ("Head", "hoh")])
def test_ask_filing_status_accepts_first_letter_and_defaults_to_single(answer, expected):
    assert cli.ask_filing_status("Status? ", scripted(answer)) == expected


def test_ask_filing_status_reprompts_on_garbage(capsys):
    assert cli.ask_filing_status("Status? ", scripted("x", "7", "m")) == "mfj"
    assert capsys.readouterr().out.count("Please answer s") == 2


def test_estimate_path_skips_manual_rate_questions_and_matches_the_engine():
    from taxes import PaycheckInputs, compute_paycheck

    prompts = []
    answers = iter(["y",                  # estimate from state + filing status
                    "tx", "s", "", "", "",  # TX, single, no 401k/HSA/health
                    "n"])                 # no garnishment

    def _input(prompt=""):
        prompts.append(prompt)
        return next(answers)

    d = cli.ask_deductions("Josh", _input, estimate_wages=100_000)
    expected = compute_paycheck(PaycheckInputs(100_000, "TX"))
    assert d.federal_rate == pytest.approx(expected.federal_income_tax / 100_000)
    assert d.fica_rate == pytest.approx(expected.fica_total / 100_000)
    assert d.local_rate == 0  # Texas has no state income or payroll tax
    assert not any("local/state tax rate" in p or "federal income tax" in p for p in prompts)


def test_estimate_path_carries_pretax_contributions_into_net_pay():
    d = cli.ask_deductions("Josh", scripted("y", "CA", "s", "6000", "2000", "1800", "n"),
                           estimate_wages=95_000)
    assert d.contributions_weekly * 52 == pytest.approx(6000 + 2000 + 1800)
    # The flat-rate CLI model is exact at the wage it was estimated for: it must agree with the
    # detailed engine (and with the web page, which shows $63,091 for this scenario).
    from taxes import PaycheckInputs, compute_paycheck

    detailed = compute_paycheck(PaycheckInputs(95_000, "CA", k401=6000, hsa=2000, health=1800))
    assert d.net(95_000, weeks=52) == pytest.approx(detailed.net, abs=0.01)
    assert detailed.net == pytest.approx(63_090.58, abs=0.01)


def test_estimate_path_still_asks_about_garnishments():
    d = cli.ask_deductions("Josh", scripted("y", "TX", "s", "", "", "", "y", "1300"),
                           estimate_wages=60_000)
    assert d.garnishment_weekly == pytest.approx(300)


def test_declining_the_estimate_keeps_the_manual_flow():
    d = cli.ask_deductions("Josh", scripted("n", "n", "y", "12", "n", "n"), estimate_wages=60_000)
    assert d.federal_rate == pytest.approx(0.12)
    assert d.contributions_weekly == 0


def test_no_estimate_offered_without_a_wage():
    # estimate_wages=None (or 0) must not add the estimator question.
    d = cli.ask_deductions("Josh", scripted("n", "n", "n", "n"))
    assert d.percent_rate == 0


def test_salary_flow_with_state_estimate(capsys):
    cli.main(scripted(
        "Josh",
        "y",                    # salaried
        "52000", "78000",       # current, new
        "y",                    # estimate taxes
        "tx", "s", "", "", "",  # state, filing status, no pre-tax
        "n",                    # no garnishment
        "n",                    # no another calculation
    ))
    out = capsys.readouterr().out
    assert "Estimated on $78,000.00 a year" in out
    assert "2026 estimates" in out
    assert "Your estimated gross pay difference is $26,000.00" in out
    # Net must be below gross and above what a flat 40% rate would leave.
    net_line = next(l for l in out.splitlines() if l.startswith("Your estimated annual net pay"))
    net = float(net_line.split("$")[1].replace(",", ""))
    assert 78_000 * 0.6 < net < 78_000


# --------------------------------------------------------- end-to-end flows


def test_salary_flow_end_to_end(capsys):
    cli.main(scripted(
        "Josh",
        "y",              # salaried
        "52000", "78000",  # current, new
        "n",              # no tax estimate
        "n", "y", "10", "n", "n",  # no local, federal 10%, no FICA, no garnishment
        "n",              # no another calculation
    ))
    out = capsys.readouterr().out
    assert "Your hourly pay difference is $12.50" in out
    assert "Your estimated weekly pay is $1,500.00" in out
    assert "Your estimated gross pay difference is $26,000.00" in out
    assert "Your estimated annual net pay is $70,200.00" in out
    assert "Josh, thank you for using my calculator!" in out


def test_hourly_flow_with_projected_wage_and_overtime(capsys):
    cli.main(scripted(
        "Josh",
        "n",              # hourly
        "20", "40",       # current wage, hours/week
        "n", "n", "n", "n", "n",  # no estimate, no deductions
        "y", "25",        # projected wage
        "y", "10",        # overtime hours
        "n",
    ))
    out = capsys.readouterr().out
    # comparison output is no longer overwritten by the projection output
    assert "Your pay difference is $5.00 per hour" in out
    assert "Your new bi-weekly income is $2,000.00" in out
    assert "Your new gross annual income is $52,000.00" in out
    # 25*40 + 10*25*1.5 = 1375 weekly
    assert "Your projected weekly pay is $1,375.00 for 50 hours" in out
    assert "Your projected annual gross is $71,500.00" in out


def test_hourly_flow_without_projection_or_overtime(capsys):
    cli.main(scripted("", "n", "20", "40", "n", "n", "n", "n", "n", "n", "n", "n"))
    out = capsys.readouterr().out
    assert "friend, thank you for using my calculator!" in out
    assert "Your projected weekly pay is $800.00 for 40 hours" in out
    assert "per hour" not in out


def test_flow_can_repeat(capsys):
    cli.main(scripted(
        "Josh",
        "y", "50000", "60000", "n", "n", "n", "n", "n", "y",   # salary, then another
        "n", "20", "40", "n", "n", "n", "n", "n", "n", "n", "n",  # hourly, then done
    ))
    out = capsys.readouterr().out
    assert out.count("Your estimated annual net pay") == 1
    assert out.count("Your projected weekly pay") == 1
