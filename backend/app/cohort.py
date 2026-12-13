"""Cohort fields (class, section) hold several values in one comma-separated column."""

from __future__ import annotations

MAX_COHORT_CHARS = 200


def parse_csv_values(value: str | None) -> list[str]:
    return [part.strip() for part in (value or "").replace(";", ",").split(",") if part.strip()]


def join_csv_values(values: list[str]) -> str:
    return ", ".join(values)


def normalize_cohort_values(values: list[str] | None, csv_value: str | None = "") -> list[str]:
    """Clean a cohort selection, falling back to the comma-separated field.

    Older clients send only the single string, so an empty list means "read the
    string instead" rather than "clear the selection".
    """
    raw = [str(item) for item in (values or [])] or [csv_value or ""]
    cleaned: list[str] = []
    for item in raw:
        for part in parse_csv_values(item):
            if part not in cleaned:
                cleaned.append(part)
    return cleaned
