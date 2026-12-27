"""Recognize exact *reviewed* date pairs only. Never infer candidate dates."""

import re
from datetime import date

from .content import MONTH_TOKENS, evidence_matches_target_dates

_WEEK = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
_MONTHS_NL = (
    "januari februari maart april mei juni juli augustus september oktober november december"
).split()
_MONTHS_ES = (
    "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre"
).split()
_TIME_ES = r"a las (?:[01]?\d|2[0-3]):[0-5]\d horas del"
_LINK = r" (?:[-–—]|until|to) "


def _english(day):
    number = day.day
    suffix = (
        "th"
        if 11 <= number <= 13
        else {1: "st", 2: "nd", 3: "rd"}.get(number % 10, "th")
    )
    return rf"{MONTH_TOKENS[day.month - 1][0]} {number}(?:{suffix})?"


def _weekday(day):
    name = _WEEK[day.weekday()]
    return rf"(?:{name}|{name[:3]}" + ("|Thur)" if name == "Thursday" else ")")


def schedule_dates_match(text, dates):
    if evidence_matches_target_dates(text, dates):
        return True
    start, end = map(date.fromisoformat, dates)
    if start >= end:
        return False
    # A reviewed Dutch schedule may list the two days in separate sentences.
    # Require a complete day, month and year at each end of the interval.
    if all(
        re.search(
            rf"\b0?{day.day}\s+{_MONTHS_NL[day.month - 1]}\s+{day.year}\b",
            text,
            re.I,
        )
        for day in (start, end)
    ):
        return True
    patterns = [re.escape(f"{start:%Y.%m.%d}") + _LINK + re.escape(f"{end:%Y.%m.%d}")]
    # A day above 12 anchors the order for a single linked D/M/Y range.
    if max(start.day, end.day) > 12:
        for sep in ("/", r"\."):
            left = rf"{start.day:02}{sep}{start.month:02}{sep}{start.year}"
            right = rf"{end.day:02}{sep}{end.month:02}{sep}{end.year}"
            patterns.append(left + _LINK + right)
    a, b = _english(start), _english(end)
    w, v = _weekday(start), _weekday(end)
    patterns.append(
        rf"{a} \({w}\), {start.year} (?:1[0-2]|[1-9])(?:AM|PM) ~ "
        rf"{b} \({v}\), {end.year}"
    )
    # The final year scopes both endpoints only in an explicit, ordered range.
    if start.year == end.year:
        patterns.extend(
            [
                rf"(?<!\w, ){a}{_LINK}{b}, {end.year}",
                rf"{w}, {a}{_LINK}{v}, {b}, {end.year}",
                rf"Inicia {_TIME_ES} {start.day} de {_MONTHS_ES[start.month - 1]} "
                rf"y finaliza {_TIME_ES} {end.day} de {_MONTHS_ES[end.month - 1]} "
                rf"de {end.year}",
            ]
        )
    value = " ".join(text.split())
    return any(re.search(rf"\b{p}\b", value, re.I) for p in patterns)
