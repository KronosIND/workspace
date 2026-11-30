# workspace

Personal projects. Right now that is the **Pay Difference Calculator**.

## Pay Difference Calculator

A command-line calculator that compares a current pay figure with a new one, for
salaried and hourly workers, and estimates take-home pay.

```
python Pay_Difference/Pay_Difference.py
```

Requires Python 3.9 or newer and nothing else.

What it does:

- **Salary mode** - hourly, weekly, bi-weekly and annual differences, plus estimated annual net pay.
- **Hourly mode** - optional projected wage, optional weekly overtime (paid at 1.5x), and bi-weekly / annual gross and net.
- **Deductions** (all optional) - local/state tax rate, federal income tax rate, FICA (7.65%: 6.2% Social Security + 1.45% Medicare), and garnishments entered as a monthly amount.

### Layout

| File | Purpose |
|------|---------|
| `Pay_Difference/pay_calc.py` | Pure calculations, no input or printing |
| `Pay_Difference/Pay_Difference.py` | Prompts and printed report |
| `tests/` | pytest tests for the calculations and the CLI flows |

### Assumptions

These are estimates, not tax advice.

- 52 weeks per year and a 2,080-hour full-time year.
- Tax rates are flat percentages of gross pay. FICA ignores the Social Security wage-base cap and the Additional Medicare Tax. Use your effective federal rate rather than your top bracket.
- Garnishments are a flat dollar amount per week (monthly amount x 12 / 52), subtracted after percentage deductions.

### Tests

```
pip install -r requirements-dev.txt
pytest
```

### Building a single executable

`Pay_Difference.py` carries [Nuitka](https://nuitka.net/) project options at the top, so
`python -m nuitka Pay_Difference/Pay_Difference.py` produces a one-file build on desktop platforms.
