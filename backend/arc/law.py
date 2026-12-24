"""Phase F SPIKE — Norwegian building-law (TEK17) rule extraction + check.

Realizes the PRD §7 split: *"LLM extracts rule intent from regulation text; the
deterministic engine owns measurement and verdict."*

Three candidate ways to use a multilingual LLM on Norwegian regulation text are
implemented as tiny, swappable extractors. All three funnel into the SAME
structured ``Rule`` and the SAME deterministic ``check()`` — the LLM's job is
only to emit *facts about the rule* (citation, subject, predicate, value,
unit), never the verdict. A wrong or missing LLM extraction can therefore never
produce a silent PASS: it raises, or the engine returns UNKNOWN.

The clauses below are *representative excerpts* (bokmål) used to exercise the
contract. Real TEK17 wording + golden verdicts must be certified against
dibk.no / the ARCE rule-pack before this ships (Phase F, FR-09/FR-11).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from enum import Enum
from typing import Callable

# LLM adapter type: prompt (str) -> JSON text (str). BYO key, harness style.
LLM = Callable[[str], str]


class Verdict(str, Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    UNKNOWN = "UNKNOWN"


@dataclass
class Clause:
    """A verbatim regulation clause the LLM must extract rules from."""

    citation: str  # e.g. "TEK17 §12-7 (2)"
    text: str      # Norwegian source text, verbatim


@dataclass
class Rule:
    """One checkable predicate extracted from a clause.

    ``subject`` is a FactBus key the deterministic engine computes from the
    model. ``predicate`` is one of gte / lte / eq. The verdict is computed in
    ``check()`` — never by the LLM.
    """

    id: str
    citation: str
    subject: str
    predicate: str
    value: float
    unit: str
    source_text: str
    note: str = ""


_PREDICATES = {"gte", "lte", "eq"}


# --------------------------------------------------------------------------- #
# Deterministic check — the part that must NOT move to the LLM
# --------------------------------------------------------------------------- #

def check(rule: Rule, facts: dict) -> tuple[Verdict, dict]:
    """Measure ``rule.subject`` from ``facts`` and return a three-valued verdict.

    Missing fact -> UNKNOWN (never a silent pass). Unknown predicate already
    raised at parse time, so no predicate can silently default to pass here.
    """
    if rule.subject not in facts or facts[rule.subject] is None:
        return Verdict.UNKNOWN, {
            "citation": rule.citation,
            "rule": rule.id,
            "reason": f"fact {rule.subject!r} not provided",
        }

    actual = float(facts[rule.subject])
    ok = {
        "gte": actual >= rule.value,
        "lte": actual <= rule.value,
        "eq": actual == rule.value,
    }[rule.predicate]

    return (Verdict.PASS if ok else Verdict.FAIL), {
        "citation": rule.citation,
        "rule": rule.id,
        "subject": rule.subject,
        "expected": f"{rule.predicate} {rule.value} {rule.unit}".strip(),
        "actual": actual,
        "unit": rule.unit,
    }


# --------------------------------------------------------------------------- #
# Shared structured-output parser — deterministic, survives an LLM swap
# --------------------------------------------------------------------------- #

def parse_rules(raw: str, source: Clause) -> list[Rule]:
    """Parse an LLM JSON payload into validated ``Rule``s.

    Strips markdown fences, then validates every field. An unknown predicate
    raises ValueError (fail loud) instead of becoming a silent pass.
    """
    text = raw.strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.lower().startswith("json"):
            text = text[4:]
    data = json.loads(text)
    items = data["rules"] if isinstance(data, dict) else data

    rules: list[Rule] = []
    for it in items:
        predicate = it["predicate"]
        if predicate not in _PREDICATES:
            raise ValueError(f"unknown predicate {predicate!r} in {it!r}")
        rules.append(
            Rule(
                id=it["id"],
                citation=it.get("citation", source.citation),
                subject=it["subject"],
                predicate=predicate,
                value=float(it["value"]),
                unit=it.get("unit", ""),
                source_text=source.text,
                note=it.get("note", ""),
            )
        )
    return rules


# --------------------------------------------------------------------------- #
# Version 1 — translate to English, then extract (English-pivot, two hops)
# --------------------------------------------------------------------------- #

def extract_translate_then_extract(clause: Clause, llm: LLM) -> list[Rule]:
    translation = json.loads(
        llm(
            "TASK: translate Norwegian to English\n"
            f"CITATION: {clause.citation}\n"
            f"TEXT: {clause.text}\n"
            'Return JSON: {"translation": "..."}'
        )
    )["translation"]
    # Second hop: extract the predicate from the English translation.
    payload = llm(_extract_prompt(clause.citation, translation, lang="English"))
    return parse_rules(payload, clause)


# --------------------------------------------------------------------------- #
# Version 2 — extract directly from Norwegian (native, one hop)
# --------------------------------------------------------------------------- #

def extract_native(clause: Clause, llm: LLM) -> list[Rule]:
    payload = llm(_extract_prompt(clause.citation, clause.text, lang="Norwegian"))
    return parse_rules(payload, clause)


def _extract_prompt(citation: str, text: str, lang: str) -> str:
    instruct = (
        "reason directly in Norwegian, do not translate"
        if lang == "Norwegian"
        else "reason in English"
    )
    return (
        "TASK: extract rules as JSON\n"
        f"Language: {lang} ({instruct}).\n"
        f"CITATION: {citation}\n"
        f"TEXT: {text}\n"
        "Emit exactly: {\"rules\": [{\"id\", \"citation\", \"subject\", "
        "\"predicate\" (gte|lte|eq), \"value\" (number), \"unit\"}]}\n"
        "Return JSON only. Never compute a PASS/FAIL verdict."
    )


# --------------------------------------------------------------------------- #
# Version 3 — RAG: deterministic retrieval, then native extraction (one hop)
# --------------------------------------------------------------------------- #

def extract_rag(clause: Clause, llm: LLM, retrieved: list[Clause]) -> list[Rule]:
    context = "\n".join(
        f"RELATED {c.citation}: {c.text}" for c in retrieved
    )
    payload = llm(
        _extract_prompt(clause.citation, clause.text, lang="Norwegian")
        + f"\nRETRIEVED CONTEXT:\n{context}"
    )
    return parse_rules(payload, clause)


def retrieve(corpus: list[Clause], query: Clause, top_k: int = 2) -> list[Clause]:
    """Deterministic keyword retrieval over a TEK17 corpus.

    A real build uses embeddings; here keyword overlap is enough to exercise
    the RAG version's contract (retrieval is code, not the LLM).
    """
    q = set(query.text.lower().split())
    scored = sorted(
        ((len(q & set(c.text.lower().split())), c) for c in corpus if c is not query),
        key=lambda pair: pair[0],
        reverse=True,
    )
    return [c for _, c in scored[:top_k]]
