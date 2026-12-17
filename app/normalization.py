"""Input and dataset normalization helpers."""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import date, datetime
from zoneinfo import ZoneInfo

_ISO_DATE_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
_SLASH_DATE_RE = re.compile(r"^(\d{2})/(\d{2})/(\d{4})$")


class DataLoadError(ValueError):
    """Raised when startup or reset data fails validation."""


def clean_display_name(name: str) -> str:
    """Trim outer whitespace while preserving internal case and punctuation."""
    if not isinstance(name, str) or not name.strip():
        raise DataLoadError("Name must be a non-empty string.")
    return name.strip()


def normalize_name_key(name: str) -> str:
    """Normalize a name for case-insensitive, whitespace-collapsed matching."""
    return " ".join(name.split()).casefold()


def normalize_summary(value: str | None) -> str | None:
    """Map null or whitespace-only family summaries to None."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise DataLoadError("Summary must be a string or null.")
    stripped = value.strip()
    return stripped if stripped else None


def parse_iso_datetime(value: str, tz: ZoneInfo) -> datetime:
    """Parse an aware ISO-8601 datetime string and convert it to tz."""
    if not isinstance(value, str) or not value.strip():
        raise DataLoadError("Datetime value must be a non-empty string.")
    raw = value.strip()
    if "T" not in raw and "t" not in raw and " " not in raw:
        raise DataLoadError(f"Expected datetime with time component, got {value!r}.")
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError as exc:
        raise DataLoadError(f"Invalid ISO datetime: {value!r}.") from exc
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise DataLoadError(f"Datetime must include a timezone offset or Z: {value!r}.")
    return dt.astimezone(tz)


def format_ist_iso(dt: datetime, tz: ZoneInfo) -> str:
    """Format an aware datetime in tz as ISO-8601 preserving instant precision."""
    return dt.astimezone(tz).isoformat()


def parse_date_flexible(value: str) -> date:
    """Parse YYYY-MM-DD or DD/MM/YYYY into a calendar date."""
    if not isinstance(value, str) or not value.strip():
        raise DataLoadError("Date value must be a non-empty string.")
    raw = value.strip()
    if match := _ISO_DATE_RE.fullmatch(raw):
        year, month, day = map(int, match.groups())
    elif match := _SLASH_DATE_RE.fullmatch(raw):
        day, month, year = map(int, match.groups())
    else:
        raise DataLoadError(f"Unsupported date format: {value!r}.")
    try:
        return date(year, month, day)
    except ValueError as exc:
        raise DataLoadError(f"Invalid calendar date: {value!r}.") from exc


def build_canonical_id_map(ids: Iterable[str], entity_name: str) -> dict[str, str]:
    """Build a casefolded lookup map for canonical IDs, rejecting collisions."""
    mapping: dict[str, str] = {}
    for raw_id in ids:
        if not isinstance(raw_id, str) or not raw_id.strip():
            raise DataLoadError(f"Invalid {entity_name} ID: {raw_id!r}.")
        canonical = raw_id.strip()
        key = canonical.casefold()
        existing = mapping.get(key)
        if existing is not None and existing != canonical:
            raise DataLoadError(
                f"Ambiguous canonical {entity_name} ID collision: {existing!r} vs {canonical!r}."
            )
        mapping[key] = canonical
    return mapping


def resolve_canonical_id(raw_id: str, id_map: dict[str, str], entity_name: str) -> str:
    """Resolve a stored foreign-key reference to its canonical ID."""
    if not isinstance(raw_id, str) or not raw_id.strip():
        raise DataLoadError(f"Missing {entity_name} reference.")
    canonical = id_map.get(raw_id.strip().casefold())
    if canonical is None:
        raise DataLoadError(f"Dangling {entity_name} reference: {raw_id!r}.")
    return canonical


def dedup_by_id(
    records: list[dict], id_key: str, entity_name: str
) -> dict[str, dict]:
    """Index records by ID, collapsing exact duplicates and rejecting conflicts."""
    indexed: dict[str, dict] = {}
    for record in records:
        if not isinstance(record, dict) or id_key not in record:
            raise DataLoadError(f"Malformed {entity_name} record missing {id_key!r}.")
        rec_id = record[id_key]
        if not isinstance(rec_id, str) or not rec_id.strip():
            raise DataLoadError(f"Invalid {entity_name} ID: {rec_id!r}.")
        existing = indexed.get(rec_id)
        if existing is not None:
            if existing != record:
                raise DataLoadError(
                    f"Conflicting duplicate {entity_name} record for ID {rec_id!r}."
                )
            continue
        indexed[rec_id] = dict(record)
    return indexed
