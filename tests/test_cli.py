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


# --------------------------------------------------------- end-to-end flows


def test_salary_flow_end_to_end(capsys):
    cli.main(scripted(
        "Josh",
        "y",              # salaried
        "52000", "78000",  # current, new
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
        "n", "n", "n", "n",  # no deductions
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
    cli.main(scripted("", "n", "20", "40", "n", "n", "n", "n", "n", "n", "n"))
    out = capsys.readouterr().out
    assert "friend, thank you for using my calculator!" in out
    assert "Your projected weekly pay is $800.00 for 40 hours" in out
    assert "per hour" not in out


def test_flow_can_repeat(capsys):
    cli.main(scripted(
        "Josh",
        "y", "50000", "60000", "n", "n", "n", "n", "y",   # salary, then another
        "n", "20", "40", "n", "n", "n", "n", "n", "n", "n",  # hourly, then done
    ))
    out = capsys.readouterr().out
    assert out.count("Your estimated annual net pay") == 1
    assert out.count("Your projected weekly pay") == 1
