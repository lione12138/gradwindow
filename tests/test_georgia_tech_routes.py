import json
from collections import Counter
from dataclasses import replace
from datetime import date
from functools import partial

import pytest

from gradwindow.programme_adapters.georgia_tech import GeorgiaTechAdapter
from gradwindow.programme_adapters.georgia_tech_routes import (
    enrich_routes as run_routes,
)

enrich_routes = partial(run_routes, today=date(2026, 12, 24))


def catalogue(*names, date="03/01/2027", intake="Fall 2027", campus="Atlanta"):
    rows = [
        {
            "name": name,
            "guid": f"id-{i}",
            "campus": campus,
            "level": "Masters",
            "terms": [{"ayt_guid": "term", "name": intake}],
            "deadlines": [{"ayt_guid": "term", "date": date}],
        }
        for i, name in enumerate(names)
    ]
    adapter = GeorgiaTechAdapter()
    adapter.minimum_expected_programmes = 1
    return adapter.parse_catalog(json.dumps({"row": rows}))


ANALYTICS = """
<h2>Deadlines for Fall 2027</h2>
<p>The application for the next admission term will be available by August 17th.</p>
<ul><li>The Priority Application Deadline for the Fall 2027 MS in Analytics Atlanta cohort is January 1st.</li>
<li>The Late Deadline is March 1st.</li>
<li>The application deadlines are the same for both domestic and international applicants.</li></ul>
"""
TRACKS = [
    "Analytics (Analytical Tools) - On Campus",
    "Analytics (Business Analytics) - On Campus",
    "Analytics (Computational Data Analytics) - On Campus",
]


def test_analytics_checks_campus_term_and_two_rounds_without_assuming_opening():
    results = catalogue(*TRACKS, "Analytics - Online")
    hits = Counter()

    def fetch(url):
        hits[url] += 1
        return ANALYTICS

    enrich_routes(results, fetch)
    assert list(hits.values()) == [1]
    for programme in results.programmes:
        if programme.name.endswith("Online"):
            assert programme.windows[0].round == "Application deadline"
            continue
        priority, late = programme.windows
        assert (priority.round, priority.closes_at) == (
            "Priority deadline",
            "2027-01-01",
        )
        assert (late.round, late.closes_at) == ("Late deadline", "2027-03-01")
        assert priority.source_url == next(iter(hits))
        assert late.source_url == programme.source_url
        assert all(
            not w.opens_at and w.applicant_categories == ["all"]
            for w in programme.windows
        )


@pytest.mark.parametrize(
    "old,new",
    [
        ("Fall 2027", "Fall 2026"),
        ("March 1st", "March 2nd"),
        ("January 1st", "April 1st"),
        ("January 1st", "February 31st"),
        ("Atlanta", "Online"),
        ("both domestic and international", "domestic"),
    ],
)
def test_unconfirmed_analytics_never_creates_a_priority_deadline(old, new):
    result = catalogue(TRACKS[0])
    enrich_routes(result, lambda _: ANALYTICS.replace(old, new))
    (portal,) = result.programmes[0].windows
    assert portal.round == "Application deadline"


@pytest.mark.parametrize(
    "name,html,date,expected,category",
    [
        (
            "Applied Languages & Intercultural Studies",
            "Master of Science in Applied Languages and Intercultural Studies Regular Deadline : February 10",
            "02/10/2027",
            "Regular deadline",
            "all",
        ),
        (
            "Geographic Information Science & Technology",
            "Master of Science in Geographic Information Science & Technology All other applications can be submitted by the regular application deadline of February 15th .",
            "02/15/2027",
            "Regular deadline",
            "all",
        ),
        (
            "Economics",
            "The priority admissions deadline for the M.S. in Economics is Feb. 1. All applications received after this date will be considered on a rolling and space-available admissions basis through Apr. 1 of each year.",
            "04/01/2027",
            "Rolling deadline (space available)",
            "all",
        ),
        (
            "International Security",
            "Sam Nunn School of International Affairs Master's programs — Apply by Jan. 15 for priority admissions. International students also must apply by Jan. 15. Applications received after Jan. 15 will be considered on a rolling and space-available admissions basis through April 1.",
            "04/01/2027",
            "Rolling deadline (space available)",
            "domestic-students",
        ),
        (
            "Mechanical Engineering (Joint program with Stuttgart)",
            "Joint M.S. with Universität Stuttgart (For Domestic Students Only)",
            "03/02/2027",
            "Application deadline",
            "domestic-students",
        ),
    ],
)
def test_department_resolves_portal_scope(name, html, date, expected, category):
    result = catalogue(name, date=date)
    enrich_routes(result, lambda _: html)
    (window,) = result.programmes[0].windows
    assert window.round == expected
    assert window.applicant_categories == [category]


CONSTRUCTION = """Master of Real Estate Development
Fall Admission: Early Deadline on January 15 Late Deadline for International applicants on April 1 Late Deadline for U.S. Applicants on May 1
Spring Admission: Early Deadline on July 15 Late Deadline for International applicants on September 1 Late Deadline for U.S. Applicants on October 1"""


@pytest.mark.parametrize(
    "intake, date, matched",
    [
        ("Fall 2027", "05/01/2027", True),
        ("Spring 2028", "10/01/2027", True),
        ("Spring 2028", "10/01/2028", False),
        ("Fall 2027", "04/01/2027", False),
        ("Fall 2027", "10/01/2027", False),
    ],
)
def test_construction_does_not_generalize_us_deadlines(intake, date, matched):
    result = catalogue("Real Estate Development", intake=intake, date=date)
    enrich_routes(result, lambda _: CONSTRUCTION)
    (window,) = result.programmes[0].windows
    assert window.applicant_categories == (
        ["domestic-students"] if matched else ["all"]
    )
    assert window.round == ("Late deadline" if matched else "Application deadline")


def test_mixed_terms_never_replace_one_reviewed_scope_with_a_generic_deadline():
    result = catalogue("Real Estate Development", date="05/01/2027")
    (programme,) = result.programmes
    programme.windows.append(
        replace(programme.windows[0], intake="Spring 2028", closes_at="2027-10-12")
    )
    enrich_routes(result, lambda _: CONSTRUCTION)
    assert all(w.applicant_categories == ["all"] for w in programme.windows)
    assert result.diagnostics["detailFailedProgrammeIds"] == [programme.id]


def test_construction_applies_domestic_scope_until_each_same_season_cutoff():
    result = catalogue(
        "Real Estate Development", intake="Spring 2028", date="10/01/2027"
    )
    (programme,) = result.programmes
    (current,) = programme.windows
    old = replace(current, intake="Spring 2027", closes_at="2026-10-01")
    future = replace(current, intake="Spring 2029", closes_at="2028-10-01")
    programme.windows = [old, current, future]
    run_routes(result, lambda _: CONSTRUCTION, today=date(2027, 10, 1))
    assert programme.windows[0] == old
    assert [
        (w.intake, w.round, w.applicant_categories) for w in programme.windows[1:]
    ] == [
        ("Spring 2028", "Late deadline", ["domestic-students"]),
        ("Spring 2029", "Late deadline", ["domestic-students"]),
    ]
    assert not result.warnings


def test_live_earlier_season_with_unmatched_dates_defers_the_whole_programme():
    result = catalogue("Real Estate Development", date="05/02/2027")
    (programme,) = result.programmes
    programme.windows.append(
        replace(programme.windows[0], intake="Fall 2028", closes_at="2028-05-01")
    )
    enrich_routes(result, lambda _: CONSTRUCTION)
    assert result.diagnostics["detailFailedProgrammeIds"] == [programme.id]
    assert all(w.round == "Application deadline" for w in programme.windows)


def test_previous_years_remain_untouched_and_duplicate_latest_terms_defer():
    result = catalogue(TRACKS[0])
    (programme,) = result.programmes
    (term,) = programme.windows
    old = replace(term, intake="Fall 2026", closes_at="2026-03-01")
    programme.windows.insert(0, old)
    enrich_routes(result, lambda _: ANALYTICS)
    assert programme.windows[0] == old
    assert len(programme.windows) == 3
    programme.windows = [old, term, replace(term, closes_at="2027-03-02")]
    enrich_routes(result, lambda _: ANALYTICS)
    assert result.diagnostics["detailFailedProgrammeIds"] == [programme.id]
    assert all(w.round == "Application deadline" for w in programme.windows)


def test_non_matching_admissions_department_and_campus_require_no_fetch():
    result = catalogue("Global Development (City and Regional Planning)")
    result.programmes += catalogue(TRACKS[0], campus="Distance Learning").programmes
    enrich_routes(result, lambda _: pytest.fail("unrelated programme"))
    assert not result.warnings
    assert not result.diagnostics


def test_conflicting_department_year_and_duplicate_deadline_are_not_applied():
    for policy in (
        "Regular Deadline: February 10, 2028",
        "Regular Deadline: February 10 Regular Deadline: February 12",
    ):
        result = catalogue(
            "Applied Languages & Intercultural Studies", date="02/10/2027"
        )
        enrich_routes(
            result,
            lambda _, instruction=policy: (
                "Applied Languages and Intercultural Studies " + instruction
            ),
        )
        assert result.programmes[0].windows[0].round == "Application deadline"
        assert result.warnings


def test_fetch_error_defers_only_affected_programmes_once():
    result = catalogue(*TRACKS, "Unrelated")
    result.diagnostics["detailFailedProgrammeIds"] = ["previous"]
    calls = []

    def unavailable(url):
        calls.append(url)
        raise TimeoutError

    enrich_routes(result, unavailable)
    assert len(calls) == 1
    assert result.warnings
    assert result.diagnostics["detailFailedProgrammeIds"] == [
        "previous",
        *[p.id for p in result.programmes if p.name in TRACKS],
    ]
