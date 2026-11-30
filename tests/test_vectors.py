"""The committed parity vectors must match what the Python engine produces today."""

import json

import gen_vectors


def test_committed_vectors_are_fresh():
    committed = json.loads(gen_vectors.VECTORS_PATH.read_text(encoding="utf-8"))
    assert committed == json.loads(json.dumps(gen_vectors.build())), (
        "tests/vectors.json is stale: run `python tests/gen_vectors.py` and commit the result"
    )


def test_vectors_cover_every_state_and_status():
    committed = json.loads(gen_vectors.VECTORS_PATH.read_text(encoding="utf-8"))
    seen = {(v["in"]["state"], v["in"]["filing_status"]) for v in committed["vectors"]}
    assert len(seen) == 51 * 3
