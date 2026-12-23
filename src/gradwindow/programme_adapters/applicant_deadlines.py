"""Parse labelled applicant deadlines inside an already scoped official section."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime

from .base import DiscoveredWindow


def parse_day_month_year(value: str) -> str:
    clean = re.sub(r"(?<=\d)(?:st|nd|rd|th)\b", "", value, flags=re.I)
    return datetime.strptime(clean, "%d %B %Y").date().isoformat()


@dataclass(frozen=True, slots=True)
class DeadlineRule:
    pattern: re.Pattern[str]
    round_name: str
    category: str = "all"

    def __post_init__(self) -> None:
        if "date" not in self.pattern.groupindex:
            raise ValueError("Deadline rule must capture a named 'date' group")


def applicant_deadlines(
    text: str,
    intake: str,
    source_url: str,
    *,
    rules: tuple[DeadlineRule, ...],
    fallback: DeadlineRule,
) -> list[DiscoveredWindow]:
    """Take one match per rule. Use a general deadline only if no label matched."""
    for tier in (rules, (fallback,)):
        windows = []
        for rule in tier:
            match = rule.pattern.search(text)
            if match:
                windows.append(
                    DiscoveredWindow(
                        round=rule.round_name,
                        applicant_categories=[rule.category],
                        closes_at=parse_day_month_year(match["date"]),
                        intake=intake,
                        source_url=source_url,
                    )
                )
        if windows:
            return windows
    return []
