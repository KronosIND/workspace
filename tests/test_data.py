"""Schema and spot checks on data/tax_2026.json."""

import copy

import pytest

from taxes import load_data, validate_data


@pytest.fixture(scope="module")
def data():
    return load_data()


def test_data_validates_cleanly(data):
    assert validate_data(data) == []


def test_all_fifty_states_and_dc_are_present(data):
    codes = set(data["states"])
    assert len(codes) == 51 and "DC" in codes
    assert {"CA", "TX", "NY", "WY", "AK", "HI"} <= codes


def test_every_taxing_state_has_a_source_and_confidence(data):
    for code, entry in data["states"].items():
        assert entry["sources"], code
        assert entry["confidence"] in {"high", "medium", "low"}


def test_state_rates_reflect_mid_2026_law_changes(data):
    """These states changed after the Tax Foundation table the data started from."""
    assert data["states"]["GA"]["income_tax"]["brackets"]["single"] == [[0, 0.0499]]
    assert data["states"]["UT"]["income_tax"]["brackets"]["single"] == [[0, 0.0445]]
    assert data["states"]["SC"]["income_tax"]["brackets"]["single"] == [[0, 0.0199], [30000, 0.0521]]
    assert data["states"]["WV"]["income_tax"]["brackets"]["single"][-1] == [60000, 0.0458]
    assert data["states"]["AR"]["income_tax"]["brackets"]["single"][-1] == [26400, 0.037]


def test_federal_numbers(data):
    fed = data["federal"]
    assert fed["standard_deduction"] == {"single": 16100, "mfj": 32200, "hoh": 24150}
    assert fed["fica"]["social_security_wage_base"] == 184500
    assert fed["limits"] == {"k401": 24500, "hsa_self": 4400, "hsa_family": 8750}
    assert fed["brackets"]["single"][1] == [12400, 0.12]


def test_federal_hoh_brackets_sit_between_single_and_joint(data):
    """HoH thresholds are >= single's, except two top brackets the IRS rounds $25 lower (201,750 / 256,200)."""
    single, hoh, mfj = (data["federal"]["brackets"][k] for k in ("single", "hoh", "mfj"))
    for i in range(1, 7):
        assert single[i][0] - 25 <= hoh[i][0] <= mfj[i][0], i
    assert hoh[4][0] == 201_750 and hoh[5][0] == 256_200  # cross-checked against two published tables


def test_validator_catches_problems(data):
    broken = copy.deepcopy(data)
    broken["states"]["TX"]["sources"] = ["NOPE"]
    broken["states"]["CA"]["income_tax"]["brackets"]["single"][0][0] = 5
    del broken["states"]["WY"]
    problems = validate_data(broken)
    assert any("unknown source NOPE" in p for p in problems)
    assert any("CA/single" in p and "start at 0" in p for p in problems)
    assert any("expected 51" in p for p in problems)


def test_payroll_items_have_sources(data):
    for code, entry in data["states"].items():
        for item in entry["payroll"]:
            assert item["source"] in data["meta"]["sources"], (code, item["name"])
