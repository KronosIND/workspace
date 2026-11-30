"""Generate tests/vectors.json: engine outputs the JavaScript port must reproduce.

Run ``python tests/gen_vectors.py`` after changing ``data/tax_2026.json`` or the Python engine.
``tests/test_vectors.py`` fails if the committed file is stale, and ``web/tests/engine.test.mjs``
checks the JS engine against it, so the two implementations cannot drift apart silently.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "Pay_Difference"))

from taxes import FILING_STATUSES, PaycheckInputs, compute_paycheck, load_data, marginal_rate  # noqa: E402

VECTORS_PATH = ROOT / "tests" / "vectors.json"
WAGES = [28_000, 61_000, 104_000, 187_000, 310_000]
CONTRIBUTIONS = [
    {"k401": 0, "hsa": 0, "hsa_coverage": "self", "health": 0},
    {"k401": 9_000, "hsa": 3_000, "hsa_coverage": "family", "health": 2_400},
]
EDGE_CASES = [  # boundaries and phase-outs worth pinning down exactly
    ("SC", "single", 40_000), ("SC", "single", 67_500), ("SC", "mfj", 135_000), ("SC", "hoh", 100_000),
    ("OR", "single", 100_000), ("OR", "single", 100_001), ("OR", "single", 135_000), ("OR", "mfj", 270_000),
    ("AR", "single", 97_000), ("AR", "single", 99_000), ("UT", "single", 30_000), ("UT", "mfj", 70_000),
    ("WI", "single", 30_119), ("WI", "mfj", 50_000), ("MD", "single", 120_000), ("MD", "mfj", 190_000),
    ("CT", "single", 38_000), ("IL", "single", 250_001), ("AL", "single", 50_000), ("MS", "single", 9_999),
    ("CA", "single", 1_200_000), ("NY", "single", 5_500_000), ("NJ", "single", 300_000),
    ("TX", "single", 0), ("CA", "single", 0), ("DC", "hoh", 1), ("WA", "single", 184_500),
    ("GA", "mfj", 60_000), ("ME", "hoh", 80_000), ("HI", "single", 90_000), ("PA", "single", 75_000),
]
FIELDS = [
    "federal_taxable", "federal_income_tax", "social_security", "medicare", "additional_medicare",
    "state_taxable", "state_income_tax", "state_payroll_total", "fica_total", "total_tax", "net", "k401", "hsa", "health",
]


def _vector(data, inputs):
    result = compute_paycheck(inputs, data)
    out = {
        "in": {
            "wages": inputs.wages, "state": inputs.state, "filing_status": inputs.filing_status,
            "k401": inputs.k401, "hsa": inputs.hsa, "hsa_coverage": inputs.hsa_coverage, "health": inputs.health,
        },
        "out": {name: round(getattr(result, name), 6) for name in FIELDS},
        "payroll": [round(amount, 6) for _, amount in result.state_payroll],
        "warnings": len(result.warnings),
    }
    return out


def build():
    data = load_data()
    vectors = []
    for state in data["states"]:
        for status in FILING_STATUSES:
            for wages in WAGES:
                for extra in CONTRIBUTIONS:
                    vectors.append(_vector(data, PaycheckInputs(wages, state, status, **extra)))
    for state, status, wages in EDGE_CASES:
        vectors.append(_vector(data, PaycheckInputs(wages, state, status)))
    vectors.append(_vector(data, PaycheckInputs(90_000, "CA", "single", k401=99_999, hsa=99_999, health=999_999)))  # clamping
    margin = [
        {"in": {"wages": w, "state": s, "filing_status": f}, "rate": round(marginal_rate(PaycheckInputs(w, s, f), data), 8)}
        for s, f, w in [("TX", "single", 60_000), ("CA", "mfj", 150_000), ("NY", "hoh", 90_000), ("OR", "single", 99_500)]
    ]
    return {"tax_year": data["meta"]["tax_year"], "vectors": vectors, "marginal": margin}


if __name__ == "__main__":
    VECTORS_PATH.write_text(json.dumps(build(), separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"wrote {VECTORS_PATH} ({VECTORS_PATH.stat().st_size // 1024} KiB)")
