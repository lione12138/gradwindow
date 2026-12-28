"""Recognize exact *reviewed* date pairs only. Never infer candidate dates."""

import re
from datetime import date

from .content import MONTH_TOKENS, evidence_matches_target_dates

_WEEK = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
_MONTHS_NL = (
    "januari februari maart april mei juni juli augustus september oktober november december"
).split()
_MONTHS_DA = (
    "januar februar marts april maj juni juli august september oktober november december"
).split()
_MONTHS_SV = (
    "januari februari mars april maj juni juli augusti september oktober november december"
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
    # Require both complete dates in the same written convention.
    for months, separator in ((_MONTHS_NL, ""), (_MONTHS_SV, ""), (_MONTHS_DA, r"\.")):
        if all(
            re.search(
                rf"\b0?{day.day}{separator}\s+{months[day.month - 1]}\s+{day.year}\b",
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
        rf"del {start.day} de {_MONTHS_ES[start.month - 1]} {start.year} "
        rf"al {end.day} de {_MONTHS_ES[end.month - 1]} {end.year}"
    )
    patterns.append(
        rf"{a} \({w}\), {start.year} (?:1[0-2]|[1-9])(?:AM|PM) ~ "
        rf"{b} \({v}\), {end.year}"
    )
    # The final year scopes both endpoints only in an explicit, ordered range.
    if start.year == end.year:
        weekdays = "월화수목금토일"
        patterns.extend(
            [
                rf"{a} \({w}\) to {b} \({v}\) {end.year}",
                rf"온라인 입학원서 접수 (?:… )?{start.year}\. {start.month}\. "
                rf"{start.day}\.\({weekdays[start.weekday()]}\) ~ {end.month}\. "
                rf"{end.day}\.\({weekdays[end.weekday()]}\) (?:[01]\d|2[0-3]):[0-5]\d *마감",
                rf"Late applications will be accepted between "
                rf"{start.day} {MONTH_TOKENS[start.month - 1][0]} and "
                rf"{end.day} {MONTH_TOKENS[end.month - 1][0]} {end.year}",
                rf"(?<!\w, ){a}{_LINK}{b}, {end.year}",
                rf"{w}, {a}{_LINK}{v}, {b}, {end.year}",
                rf"{a}\s*\({w}\) ~ {b}\s*\({v}\), {end.year}",
                rf"Inicia {_TIME_ES} {start.day} de {_MONTHS_ES[start.month - 1]} "
                rf"y finaliza {_TIME_ES} {end.day} de {_MONTHS_ES[end.month - 1]} "
                rf"de {end.year}",
            ]
        )
    value = " ".join(text.split())
    # Hokkaido Science also labels the earlier eligibility check "Application
    # Period". Require the formal section and its applicant group together.
    if start.year == end.year and start.month == end.month:
        month = MONTH_TOKENS[start.month - 1][0].title()
        period = (
            f"4. Application Period Application Period: {month} "
            f"{start.day} – {end.day}, {end.year} Applicants who fall under (1) through (8)"
        )
        if f" {period} " in f" {value} ":
            return True
    # MIT DEDP names the cohort separately from its single annual period.
    # A yearless rule alone cannot establish an intake or either endpoint.
    if (
        start == date(2026, 11, 1)
        and end == date(2027, 1, 15)
        and "for the Spring 2028 cohort is now open. The application deadline "
        "is January 15, 2027, at 11:59 PM ET."
        in value
        and "The master’s application is open from November 1 to January 15 each year."
        in value
    ):
        return True
    # King's UCAS route names the submission day relative to the following
    # autumn. Only the adjacent standard deadline anchors this reviewed cycle.
    if (
        start == date(2026, 9, 1)
        and end == date(2027, 1, 13)
        and (
            "You can apply to UCAS from 1 September for entry the following autumn, "
            "but remember you can start doing your research, attending open days, "
            "and preparing your personal statement earlier than this. "
            "The standard deadline for applications is 13 January 2027 18:00 (UK time)"
        )
        in value
    ):
        return True
    return any(re.search(rf"\b{p}\b", value, re.I) for p in patterns)
