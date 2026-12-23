"""Deadline-section precedence on the official Bristol and Southampton templates."""

import re

import pytest

from gradwindow.programme_adapters import bristol, southampton
from gradwindow.programme_adapters.applicant_deadlines import (
    DeadlineRule,
    parse_day_month_year,
)
from gradwindow.programme_adapters.base import DiscoveredProgramme

INTAKE = "September 2026"


def _programme(url):
    return DiscoveredProgramme(
        id="example-msc",
        name="Example MSc",
        degree_type="MSc",
        faculty="",
        department="",
        source_url=url,
        application_url=url,
        windows=[],
        deadline_text="",
        parse_status="no-deadline",
    )


@pytest.mark.parametrize(
    ("adapter", "deadline_text", "expected"),
    [
        (
            bristol,
            "Overseas applicants: 13th August 2026. "
            "Home applicants: 10 September 2026. Other awards: 31 July 2026.",
            [
                ("Overseas applicants", ["international"], "2026-08-13"),
                ("Home applicants", ["home"], "2026-09-10"),
            ],
        ),
        (
            southampton,
            "The deadline to apply is 30th June 2026. "
            "International students must apply by 19 August 2026. "
            "UK applicants must apply by 2nd September 2026.",
            [
                ("UK students", ["domestic-students"], "2026-09-02"),
                ("International students", ["international-students"], "2026-08-19"),
            ],
        ),
        (
            bristol,
            "31 July 2026",
            [("Final application deadline", ["all"], "2026-07-31")],
        ),
        (southampton, "31 July 2026", []),
        (
            southampton,
            "Applications close on 30th June 2026.",
            [("Main deadline", ["all"], "2026-06-30")],
        ),
        (bristol, "Overseas applicants: August 2026.", []),
        (southampton, "UK students: applications close in June 2026.", []),
        (southampton, "Applications close on 30 June 2025.", []),
    ],
)
def test_adapters_preserve_applicants_intake_and_fallback(
    adapter, deadline_text, expected
):
    if adapter is bristol:
        html = (
            f"<dl><dt>Start date</dt><dd>{INTAKE}</dd>"
            f"<dt>Application deadline</dt><dd>{deadline_text}</dd></dl>"
        )
    else:
        html = (
            f"<p>Next course starts {INTAKE}</p>"
            f"<div><h3>Application deadlines</h3>{deadline_text}</div>"
        )
    item = adapter._parse_detail(_programme(adapter.CATALOG_URL), html)
    assert item.parse_status == ("incomplete" if expected else "no-deadline")
    assert [
        (w.round, w.applicant_categories, w.closes_at) for w in item.windows
    ] == expected
    for window in item.windows:
        assert window.opens_at is None
        assert window.opens_at_basis is None
        assert window.intake == INTAKE
        assert window.source_url == adapter.CATALOG_URL


def test_bristol_intake_precedes_category_rules():
    dates = bristol._parse_windows(
        "For January 2027 start: 5 January 2027. Overseas applicants: 13 August 2026.",
        INTAKE,
        bristol.CATALOG_URL,
    )
    assert [(w.intake, w.closes_at, w.applicant_categories) for w in dates] == [
        ("January 2027", "2027-01-05", ["all"])
    ]


def test_reject_incomplete_or_invalid_dates_and_invalid_rules():
    for value in ("August 2026", "31st February 2026"):
        with pytest.raises(ValueError):
            parse_day_month_year(value)
    with pytest.raises(ValueError, match="date"):
        DeadlineRule(re.compile(".*"), "Missing date")
