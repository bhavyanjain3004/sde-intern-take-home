"""search_faqs tool handler with audience filtering and version resolution."""

from __future__ import annotations

import re
from typing import Any

from app.auth import CallerContext
from app.responses import ToolDomainError, project_faq
from app.schemas import SearchFaqsArgs
from app.store import Store

_PUNCT_RE = re.compile(r"[^\w\s]")

_STOPWORDS = frozenset(
    {
        "a",
        "about",
        "after",
        "an",
        "and",
        "another",
        "are",
        "as",
        "at",
        "be",
        "by",
        "can",
        "could",
        "did",
        "do",
        "does",
        "for",
        "from",
        "get",
        "has",
        "have",
        "how",
        "i",
        "if",
        "in",
        "is",
        "it",
        "many",
        "much",
        "my",
        "need",
        "needed",
        "of",
        "on",
        "or",
        "our",
        "that",
        "the",
        "there",
        "this",
        "to",
        "was",
        "we",
        "were",
        "what",
        "when",
        "where",
        "which",
        "who",
        "will",
        "with",
        "within",
        "you",
        "your",
    }
)

# High-frequency domain nouns that are too broad on their own to identify an FAQ.
_SUBJECT_GENERIC_TERMS = frozenset(
    {
        "alcovia",
        "coach",
        "mentor",
        "parent",
        "programme",
        "session",
        "student",
    }
)

_AMBIGUOUS_SINGLE_TERMS = _SUBJECT_GENERIC_TERMS | {
    "duration",
    "faq",
    "help",
    "policy",
}

_PHRASE_SYNONYMS: tuple[tuple[str, str], ...] = (
    ("how long", "duration"),
    ("year long", "year_long duration"),
    ("takes up to", "duration"),
    ("money back", "refund"),
    ("get in touch", "contact"),
    ("reach out", "contact"),
    ("temporarily stop", "pause"),
    ("take a break", "pause"),
    ("one on one", "1on1"),
    ("check ins", "checkin"),
    ("check in", "checkin"),
)

_TOKEN_SYNONYMS: dict[str, str] = {
    "accepted": "accept",
    "aged": "age",
    "ages": "age",
    "applications": "application",
    "apply": "application",
    "applying": "application",
    "breaks": "break",
    "certificates": "certificate",
    "changing": "change",
    "checkins": "checkin",
    "child": "student",
    "children": "student",
    "coaches": "coach",
    "college": "university",
    "colleges": "university",
    "conducted": "held",
    "days": "day",
    "discounts": "discount",
    "eligibility": "age",
    "eligible": "age",
    "escalate": "escalation",
    "escalations": "escalation",
    "families": "parent",
    "family": "parent",
    "holidays": "break",
    "holiday": "break",
    "hours": "hour",
    "instalments": "instalment",
    "installment": "instalment",
    "installments": "instalment",
    "join": "start",
    "joined": "start",
    "joining": "start",
    "mentors": "mentor",
    "message": "contact",
    "missed": "miss",
    "misses": "miss",
    "missing": "miss",
    "monthly": "month",
    "months": "month",
    "move": "reschedule",
    "parents": "parent",
    "paused": "pause",
    "pausing": "pause",
    "pay": "payment",
    "paying": "payment",
    "payments": "payment",
    "postpone": "reschedule",
    "private": "privacy",
    "program": "programme",
    "programmes": "programme",
    "programs": "programme",
    "protect": "privacy",
    "protected": "privacy",
    "protection": "privacy",
    "refunded": "refund",
    "refunds": "refund",
    "renew": "retention",
    "renewal": "retention",
    "replace": "change",
    "replacement": "change",
    "reports": "report",
    "rescheduled": "reschedule",
    "rescheduling": "reschedule",
    "run": "held",
    "runs": "held",
    "see": "visible",
    "sessions": "session",
    "siblings": "sibling",
    "students": "student",
    "switch": "change",
    "teen": "student",
    "teens": "student",
    "times": "time",
    "timings": "time",
    "tracked": "track",
    "tracking": "track",
    "universities": "university",
    "vacation": "break",
    "view": "visible",
    "weeks": "week",
    "workshops": "workshop",
}


def _normalize_text(text: str) -> str:
    cleaned = _PUNCT_RE.sub(" ", text.casefold())
    return " ".join(cleaned.split())


def _extract_tokens(text: str) -> tuple[set[str], set[str]]:
    """Return (specific_tokens, subject_generic_tokens) after phrase/synonym canonicalization."""
    norm = f" {_normalize_text(text)} "
    for phrase, replacement in _PHRASE_SYNONYMS:
        target = f" {phrase} "
        if target in norm:
            norm = norm.replace(target, f" {replacement} ")

    specific: set[str] = set()
    generic: set[str] = set()
    for raw_tok in norm.split():
        tok = _TOKEN_SYNONYMS.get(raw_tok, raw_tok)
        if tok in _STOPWORDS:
            continue
        if tok in _SUBJECT_GENERIC_TERMS:
            generic.add(tok)
        else:
            specific.add(tok)
    return specific, generic


def _resolve_current_faqs(
    store: Store, allowed_audiences: set[str]
) -> tuple[list[dict[str, Any]], dict[tuple[str, str, str], list[dict[str, Any]]]]:
    """Filter by audience and resolve latest FAQ version at or before meta.now."""
    as_of_date = store.now.date()
    grouped: dict[tuple[str, str, str], list[dict[str, Any]]] = {}

    for faq in store.faqs:
        if faq["audience"] not in allowed_audiences:
            continue
        if faq["updated_at_date"] > as_of_date:
            continue
        key = (_normalize_text(faq["question"]), faq["category"], faq["audience"])
        grouped.setdefault(key, []).append(faq)

    current: list[dict[str, Any]] = []
    conflicts: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for key, entries in grouped.items():
        latest_date = max(item["updated_at_date"] for item in entries)
        latest_entries = [item for item in entries if item["updated_at_date"] == latest_date]
        distinct_answers = {item["answer"].strip() for item in latest_entries}
        if len(distinct_answers) > 1:
            conflicts[key] = latest_entries
        else:
            latest_entries.sort(key=lambda item: item["faq_id"])
            current.append(latest_entries[0])

    return current, conflicts


def _is_role_mismatch(
    q_all: set[str], faq_q_all: set[str], faq_a_all: set[str]
) -> bool:
    """Prevent coach queries from matching mentor-only FAQs (and vice versa)."""
    if "coach" in q_all and "mentor" in faq_q_all and "coach" not in faq_q_all:
        # F004 is titled "How long is a mentor session?" but explicitly answers coach check-ins.
        return not ("checkin" in q_all and "coach" in faq_a_all and "checkin" in faq_a_all)
    if "mentor" in q_all and "coach" in faq_q_all and "mentor" not in faq_q_all:
        return True
    return False


def search_faqs(
    store: Store, caller: CallerContext, args: SearchFaqsArgs
) -> dict[str, Any]:
    """Search authorized, current FAQs deterministically without external AI."""
    allowed_audiences = {"all", "internal"} if caller.role == "coach" else {"all"}
    current_faqs, conflicts = _resolve_current_faqs(store, allowed_audiences)

    norm_query = _normalize_text(args.query)
    if not norm_query:
        return {"results": []}

    q_specific, q_generic = _extract_tokens(args.query)
    q_all = q_specific | q_generic

    # Refuse to guess if a matching FAQ group has conflicting equal-date versions.
    for (norm_q, _cat, _aud), conflict_entries in conflicts.items():
        if norm_query == norm_q:
            raise ToolDomainError(
                "needs_clarification",
                "Conflicting current FAQ versions exist for this question.",
            )
        c_spec, _ = _extract_tokens(conflict_entries[0]["question"])
        if q_specific and len(q_specific & c_spec) >= max(1, len(q_specific) // 2):
            raise ToolDomainError(
                "needs_clarification",
                "Conflicting current FAQ versions exist for this topic.",
            )

    exact_matches = [
        faq for faq in current_faqs if norm_query == _normalize_text(faq["question"])
    ]
    if exact_matches:
        exact_matches.sort(key=lambda item: (-item["updated_at_date"].toordinal(), item["faq_id"]))
        return {"results": [project_faq(item) for item in exact_matches]}

    if len(q_all) <= 1 and (not q_all or q_all <= _AMBIGUOUS_SINGLE_TERMS):
        return {"results": []}

    if not q_specific:
        return {"results": []}

    scored: list[tuple[float, int, str, dict[str, Any]]] = []
    for faq in current_faqs:
        faq_q_spec, faq_q_gen = _extract_tokens(faq["question"])
        faq_a_spec, faq_a_gen = _extract_tokens(faq["answer"])
        faq_q_all = faq_q_spec | faq_q_gen
        faq_a_all = faq_a_spec | faq_a_gen

        if _is_role_mismatch(q_all, faq_q_all, faq_a_all):
            continue

        q_spec_hits = len(q_specific & faq_q_spec)
        a_spec_hits = len(q_specific & (faq_a_spec - faq_q_spec))
        total_spec_hits = q_spec_hits + a_spec_hits
        if total_spec_hits == 0:
            continue

        # Require either a question-level specific match or an answer match on a broad-title FAQ (e.g. F001).
        if q_spec_hits == 0 and faq_q_spec and a_spec_hits < 2:
            continue

        # Answer-only matches on broad-title FAQs must not satisfy role-targeted queries (e.g. mentor age, coach session).
        query_roles = q_generic & {"coach", "mentor"}
        if q_spec_hits == 0 and query_roles and not (query_roles & faq_q_gen):
            continue

        # A standalone "duration" match without a matching subject (programme/session/checkin/change) is ambiguous.
        matched_spec = q_specific & (faq_q_spec | faq_a_spec)
        q_gen_hits = len(q_generic & faq_q_gen)
        a_gen_hits = len(q_generic & (faq_a_gen - faq_q_gen))
        if matched_spec == {"duration"} and (q_gen_hits + a_gen_hits) == 0:
            continue

        score = (
            (q_spec_hits * 4.0)
            + (a_spec_hits * 2.0)
            + (q_gen_hits * 1.5)
            + (a_gen_hits * 0.75)
        )
        # Require majority query coverage so stray shared words do not match unrelated FAQs.
        coverage = (total_spec_hits + q_gen_hits + a_gen_hits) / len(q_all)
        if coverage <= 0.5:
            continue
        score += coverage * 2.0

        scored.append((score, faq["updated_at_date"].toordinal(), faq["faq_id"], faq))

    scored.sort(key=lambda item: (-item[0], -item[1], item[2]))
    return {"results": [project_faq(item[3]) for item in scored]}
