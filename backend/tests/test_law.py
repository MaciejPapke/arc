"""Spike tests: three LLM-usage versions for Norwegian-law (TEK17) decisions.

The LLM is a deterministic mock (BYO keys don't exist in Phase A). What these
tests prove is the *contract* that must hold regardless of the model:

1. ``check()`` owns measurement + verdict (PASS/FAIL/UNKNOWN) — pure code.
2. All three extractors funnel into the same ``Rule`` + ``parse_rules``.
3. A bad predicate raises (fail loud) instead of silently passing.

Real-model accuracy on certified TEK17 text is the follow-up; see report.
"""

import json

import pytest

from arc.law import (
    Clause,
    Rule,
    Verdict,
    check,
    extract_native,
    extract_rag,
    extract_translate_then_extract,
    parse_rules,
    retrieve,
)

# --------------------------------------------------------------------------- #
# Representative TEK17 clauses (bokmål) + canned mock-LLM outputs
# --------------------------------------------------------------------------- #

CLAUSES = {
    "TEK17 §12-7 (2)": Clause(
        "TEK17 §12-7 (2)",
        "Dør i rømningsvei skal ha fri bredde på minst 0,9 m og fri høyde på minst 2,0 m.",
    ),
    "TEK17 §12-7 (4)": Clause(
        "TEK17 §12-7 (4)",
        "Vindu som er rømningsvei skal ha fri høyde på minst 0,6 m, fri bredde på "
        "minst 0,5 m og samlet fri åpning på minst 0,5 m².",
    ),
    "TEK17 §13-7 (2)": Clause(
        "TEK17 §13-7 (2)",
        "Rom for varig opphold skal ha vindu som gir tilfredsstillende tilgang på "
        "dagslys. Vindusarealet skal være minst 10 % av rommets bruksareal.",
    ),
}

CANNED = {
    "TEK17 §12-7 (2)": {
        "translation": (
            "Doors in escape routes must have a clear width of at least 0.9 m "
            "and a clear height of at least 2.0 m."
        ),
        "rules": [
            {"id": "tek17-12-7-2-width", "citation": "TEK17 §12-7 (2)",
             "subject": "door_clear_width", "predicate": "gte",
             "value": 0.9, "unit": "m"},
            {"id": "tek17-12-7-2-height", "citation": "TEK17 §12-7 (2)",
             "subject": "door_clear_height", "predicate": "gte",
             "value": 2.0, "unit": "m"},
        ],
    },
    "TEK17 §12-7 (4)": {
        "translation": (
            "Windows serving as escape routes must have a clear height of at "
            "least 0.6 m, a clear width of at least 0.5 m and a combined free "
            "opening of at least 0.5 m²."
        ),
        "rules": [
            {"id": "tek17-12-7-4-height", "citation": "TEK17 §12-7 (4)",
             "subject": "window_clear_height", "predicate": "gte",
             "value": 0.6, "unit": "m"},
            {"id": "tek17-12-7-4-width", "citation": "TEK17 §12-7 (4)",
             "subject": "window_clear_width", "predicate": "gte",
             "value": 0.5, "unit": "m"},
            {"id": "tek17-12-7-4-area", "citation": "TEK17 §12-7 (4)",
             "subject": "window_free_area", "predicate": "gte",
             "value": 0.5, "unit": "m2"},
        ],
    },
    "TEK17 §13-7 (2)": {
        "translation": (
            "Rooms for permanent occupancy must have a window giving satisfactory "
            "daylight. The window area must be at least 10 % of the room's usable area."
        ),
        "rules": [
            {"id": "tek17-13-7-2-ratio", "citation": "TEK17 §13-7 (2)",
             "subject": "window_floor_area_ratio", "predicate": "gte",
             "value": 0.10, "unit": "ratio"},
        ],
    },
}


def mock_llm(prompt: str) -> str:
    # Key on the target citation (the "CITATION:" line), not any citation that
    # appears in retrieved context — mirrors the extractor's real contract.
    citation = next((c for c in CANNED if f"CITATION: {c}" in prompt), None)
    if citation is None:
        return json.dumps({"rules": []})
    if "TASK: translate" in prompt:
        return json.dumps({"translation": CANNED[citation]["translation"]})
    return json.dumps({"rules": CANNED[citation]["rules"]})


# --------------------------------------------------------------------------- #
# Deterministic check
# --------------------------------------------------------------------------- #

def test_check_pass():
    rule = Rule("r", "TEK17 §12-7 (2)", "door_clear_width", "gte", 0.9, "m", "")
    verdict, ev = check(rule, {"door_clear_width": 1.0})
    assert verdict is Verdict.PASS
    assert ev["actual"] == 1.0


def test_check_fail():
    rule = Rule("r", "TEK17 §12-7 (4)", "window_clear_height", "gte", 0.6, "m", "")
    verdict, _ = check(rule, {"window_clear_height": 0.55})
    assert verdict is Verdict.FAIL


def test_check_unknown_on_missing_fact():
    rule = Rule("r", "TEK17 §13-7 (2)", "window_floor_area_ratio", "gte", 0.10, "ratio", "")
    verdict, ev = check(rule, {})
    assert verdict is Verdict.UNKNOWN
    assert "window_floor_area_ratio" in ev["reason"]


def test_bad_predicate_raises():
    bad = json.dumps({"rules": [
        {"id": "x", "citation": "c", "subject": "s", "predicate": "min", "value": 1, "unit": "m"}
    ]})
    with pytest.raises(ValueError):
        parse_rules(bad, CLAUSES["TEK17 §12-7 (2)"])


# --------------------------------------------------------------------------- #
# Version 2 — native Norwegian extraction (recommended baseline)
# --------------------------------------------------------------------------- #

def test_native_extract_produces_rules():
    rules = extract_native(CLAUSES["TEK17 §12-7 (2)"], mock_llm)
    assert [(r.subject, r.value) for r in rules] == [
        ("door_clear_width", 0.9),
        ("door_clear_height", 2.0),
    ]
    assert all(r.source_text == CLAUSES["TEK17 §12-7 (2)"].text for r in rules)


# --------------------------------------------------------------------------- #
# Version 1 — English-pivot (two hops)
# --------------------------------------------------------------------------- #

def test_translate_then_extract_two_hops():
    seen = []

    def spy(prompt):
        seen.append(prompt)
        return mock_llm(prompt)

    rules = extract_translate_then_extract(CLAUSES["TEK17 §12-7 (2)"], spy)
    assert len(rules) == 2
    assert len(seen) == 2
    assert "TASK: translate" in seen[0]
    assert "TASK: extract rules as JSON" in seen[1]
    assert "Language: English" in seen[1]


# --------------------------------------------------------------------------- #
# Version 3 — RAG retrieval + native extraction
# --------------------------------------------------------------------------- #

def test_rag_injects_retrieved_context():
    corpus = list(CLAUSES.values())
    related = retrieve(corpus, CLAUSES["TEK17 §13-7 (2)"], top_k=2)

    seen = []

    def spy(prompt):
        seen.append(prompt)
        return mock_llm(prompt)

    rules = extract_rag(CLAUSES["TEK17 §13-7 (2)"], spy, related)
    assert rules[0].subject == "window_floor_area_ratio"
    assert "RETRIEVED CONTEXT" in seen[0]


# --------------------------------------------------------------------------- #
# End-to-end golden verdicts (all three extractors, mock LLM)
# --------------------------------------------------------------------------- #

def test_end_to_end_golden_verdicts():
    scenarios = [
        ("TEK17 §12-7 (2)",
         {"door_clear_width": 1.0, "door_clear_height": 2.1},
         [Verdict.PASS, Verdict.PASS]),
        ("TEK17 §12-7 (4)",
         {"window_clear_height": 0.55, "window_clear_width": 0.6, "window_free_area": 0.6},
         [Verdict.FAIL, Verdict.PASS, Verdict.PASS]),
        ("TEK17 §13-7 (2)", {}, [Verdict.UNKNOWN]),
    ]
    for citation, facts, expected in scenarios:
        clause = CLAUSES[citation]
        for extractor in (extract_native, extract_translate_then_extract):
            rules = extractor(clause, mock_llm)
            assert [check(r, facts)[0] for r in rules] == expected, citation
