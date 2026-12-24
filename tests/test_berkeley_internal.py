from __future__ import annotations

from copy import deepcopy

import pytest

from gradwindow.programme_adapters.berkeley import GRAD_REQUIREMENTS, _programme
from gradwindow.programme_adapters.berkeley_internal import (
    ME_URL,
    MPH_URL,
    STATS_URL,
    enrich_internal,
    enrich_mph,
)

ME = "mechanical-engineering-5th-year-ms-for-ucb-students-only"
STATS = "statistics-and-data-science-5th-year-ma-for-ucb-students-only"
FNPH = "public-health-mph-food-nutrition-and-population-health-"
INTER = "public-health-mph-interdisciplinary-11-month"
DIVISION = (
    "For Fall 2027 admissions, the application will open on "
    "September 24, 2026 at 12:00 pm Pacific Time."
)
ME_DETAILS = (
    "All applications must be submitted through the Berkeley campus’ Online Application "
    "for graduate admissions. The 5th Year B.S./M.S. program is exclusively reserved for "
    "UC Berkeley Mechanical Engineering undergraduate applicants. "
    "Deadline: January 6, 2027, 11:59 PM PST Test Scores GRE scores are not required "
    "for Fall 2027 admissions."
)
STATS_DETAILS = (
    "5th-Year MA Statistics & Data Science Applications for Fall 2027 open Sept. 24, 2026 "
    "Key Dates: F27 Applications Open : 9/24/2026 F27 Application Deadline : 1/20/2027 "
    "Important Information: For UC Berkeley Undergraduates Only. Applicants must graduate "
    "from their undergraduate degree in Fall 2026 , Spring 2027 or Summer 2027 "
    "to be eligible to start in Fall 2027."
)
MPH_DETAILS = (
    "The dates and deadlines for the Summer/Fall 2027 on-campus application cycle are below. "
    "For the on-campus graduate program, 11-month applicants are admitted for the summer term only. "
    "For all other on-campus programs, students are admitted for the fall term only. "
    "September 24: UC Berkeley Graduate Application Portal Opens "
    "Priority Deadline: December 1, 2026 at 8:59pm PST "
    "Secondary Deadline: March 1, 2027 at 8:59pm PST (for select programs only) "
    "In the event that the following programs are not full*, applications will be accepted "
    "until March 1: Interdisciplinary (11-month MPH) "
    "Food, Nutrition and Population Health (11-month and 2-Year MPH) "
    "If your program/degree of interest is not listed above, it is not eligible for the "
    "secondary deadline. *Applying for the second round does not guarantee that your "
    "application will be reviewed. It will only be reviewed in the case that the program "
    "did not fill all of its slots in the priority round."
)


def programme(slug, deadline, term="Fall"):
    return _programme(
        {
            "sourceUrl": f"https://grad.berkeley.edu/program/{slug}/",
            "websiteUrl": f"https://grad.berkeley.edu/program/{slug}/",
            "catalogueId": "123",
            "name": slug,
            "degreeTypes": "M.P.H." if "mph" in slug else "M.S.",
            "department": "Berkeley",
            "deadline": deadline,
            "admitTerms": term,
        }
    )


def pages(me=ME_DETAILS, stats=STATS_DETAILS, division=DIVISION, mph=MPH_DETAILS):
    return {
        GRAD_REQUIREMENTS: (division, set()),
        ME_URL: (me, {"https://grad.berkeley.edu/admissions/"}),
        STATS_URL: (stats, set()),
        MPH_URL: (mph, set()),
    }.__getitem__


@pytest.mark.parametrize(
    ("slug", "day", "category"),
    [
        (ME, 6, "berkeley-me-undergraduates"),
        (STATS, 20, "berkeley-masds-eligible-undergraduates"),
    ],
)
def test_fifth_year_windows_are_never_general_admission(slug, day, category):
    p = programme(slug, f"January {day}, 2027")
    assert enrich_internal(p, slug, pages())
    w = p.windows[0]
    assert w.applicant_categories == [category]
    assert w.intake == "Fall 2027"
    assert (w.opens_at, w.opens_at_basis) == ("2026-09-24", "official")
    assert w.closes_at == f"2027-01-{day:02d}"
    assert p.admission_route == "restricted-master"
    assert "UC Berkeley" in p.deadline_text


@pytest.mark.parametrize(
    ("slug", "day", "read"),
    [
        (ME, 6, pages(me=ME_DETAILS.replace("exclusively reserved", "recommended"))),
        (ME, 6, pages(division=DIVISION.replace("2027", "2028"))),
        (ME, 7, pages()),
        (STATS, 20, pages(stats=STATS_DETAILS.replace("F27", "F26"))),
        (STATS, 20, pages(stats=STATS_DETAILS.replace("Summer 2027", "Summer 2026"))),
        (STATS, 20, pages(stats=STATS_DETAILS.replace("9/24", "9/25"))),
        (STATS, 20, pages(stats=STATS_DETAILS * 2)),
        ("economics-ma-ucb-graduate-students-only", 6, pages()),
    ],
)
def test_unconfirmed_restrictions_stay_in_review(slug, day, read):
    p = programme(slug, f"January {day}, 2027")
    prior = deepcopy(p)
    assert not enrich_internal(p, slug, read)
    assert p == prior


@pytest.mark.parametrize(
    ("slug", "term"),
    [(INTER, "Summer"), (FNPH + "11-month", "Summer"), (FNPH + "2-year", "Fall")],
)
def test_mph_secondary_deadline_is_conditional_and_has_no_opening(slug, term):
    p = programme(slug, "March 1, 2027", term)
    assert enrich_mph(p, slug, pages())
    assert len(p.windows) == 1
    w = p.windows[0]
    assert w.opens_at is None and w.opens_at_basis != "official"
    assert (w.intake, w.closes_at) == (f"{term} 2027", "2027-03-01")
    assert w.round == "Supplemental deadline (space available)"
    assert w.source_url == MPH_URL
    assert "does not guarantee" in p.deadline_text
    assert p.parse_status == "incomplete"


@pytest.mark.parametrize(
    ("slug", "term", "details"),
    [
        (INTER, "Fall", MPH_DETAILS),
        (INTER, "Summer", MPH_DETAILS.replace("Summer/Fall 2027", "Summer/Fall 2026")),
        (INTER, "Summer", MPH_DETAILS.replace("Interdisciplinary", "Other")),
        (INTER, "Summer", MPH_DETAILS.replace("not full", "eligible")),
        (INTER, "Summer", MPH_DETAILS.replace("March 1,", "March 2,")),
        (INTER, "Summer", MPH_DETAILS * 2),
        (FNPH + "2-year", "Fall", MPH_DETAILS.replace(" and 2-Year", "")),
        ("public-health-mph-other", "Fall", MPH_DETAILS),
    ],
)
def test_mph_rejects_scope_or_date_mismatch(slug, term, details):
    p = programme(slug, "March 1, 2027", term)
    prior = deepcopy(p)
    assert not enrich_mph(p, slug, pages(mph=details))
    assert p == prior
