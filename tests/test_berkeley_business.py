from copy import deepcopy

import pytest

from gradwindow.programme_adapters.base import DiscoveredProgramme, DiscoveredWindow
from gradwindow.programme_adapters.berkeley_business import enrich_business

EXEC = "https://mbaforexecs.haas.berkeley.edu/admissions"
EVENING = "https://ewmba.haas.berkeley.edu/admissions"
PORTAL = "https://applynow.haas.berkeley.edu/apply/"
EXEC_ROUNDS = (
    "Round 1 Deadline: October 29, 2026 Decision: December 16, 2026 "
    "Round 2 Deadline: January 19, 2027 Decision: March 18, 2027 "
    "Round 3 Deadline: March 31, 2027 Decision: May 7, 2027"
)
EVENING_ROUNDS = (
    "Round 1 Deadline: November 5, 2026 Decision: December 7, 2026 "
    "Round 2 Deadline: January 14, 2027 Decision: March 9, 2027 "
    "Round 3 Deadline: March 29, 2027 Decision: May 14, 2027"
)
VISA = " is a part-time program, we are unable to assist with student visas. We cannot issue an F-1 student visa."


def _programme(slug):
    return DiscoveredProgramme(
        id="berkeley-test",
        name="MBA",
        degree_type="MBA",
        faculty="Business",
        department="Business",
        source_url=f"https://grad.berkeley.edu/program/{slug}/",
        application_url="https://grad.berkeley.edu/",
        windows=[
            DiscoveredWindow(
                "Application deadline", "2027-05-31", intake="Fall admission"
            )
        ],
        deadline_text="Directory",
        parse_status="incomplete",
    )


def _executive_pages():
    visa = EXEC + "/international-application"
    faq = EXEC + "/emba-faq"
    return {
        EXEC: (
            "We have three application rounds for the cohort entering in Fall 2027. "
            + EXEC_ROUNDS,
            {PORTAL, faq, visa},
        ),
        faq: ("The application will go live in July. " + EXEC_ROUNDS, {EXEC}),
        visa: ("The Berkeley MBA for Executives Program" + VISA, {EXEC}),
    }


def test_executive_mba_preserves_numbered_deadlines_and_visa_limit():
    programme = _programme("executive-mba")
    assert enrich_business(programme, "executive-mba", _executive_pages().__getitem__)
    assert programme.application_url == PORTAL
    assert [(w.round, w.closes_at) for w in programme.windows] == [
        ("Round 1", "2026-10-29"),
        ("Round 2", "2027-01-19"),
        ("Round 3", "2027-03-31"),
    ]
    for w in programme.windows:
        assert w.intake == "Fall 2027"
        assert w.opens_at is None and w.opens_at_basis is None
        assert w.source_url == EXEC
        assert w.applicant_categories == ["no-f1-sponsorship-required"]
    assert "May 31" not in programme.deadline_text


def test_evening_mba_does_not_renumber_or_publish_disputed_first_round():
    slug = "evening-and-weekend-mba"
    faq = EVENING + "/faq"
    visa = EVENING + "/part-time-mba-international-applicants"
    scope = EVENING + "/caladvantage"
    repeated = EVENING_ROUNDS.replace("Deadline:", "Application submitted by:")
    pages = {
        EVENING: (
            "Evening & Weekend MBA Application Deadlines "
            + EVENING_ROUNDS
            + " "
            + repeated,
            {PORTAL, faq, visa, scope},
        ),
        scope: (
            "Evening & Weekend MBA Program for Fall 2027 enrollment through Cal Advantage. "
            "There are three Application Deadlines , which can be found on the main admissions page.",
            {EVENING},
        ),
        faq: (repeated.replace("November 5", "October 15"), {EVENING}),
        visa: ("The Berkeley Haas Evening & Weekend MBA Program" + VISA, {EVENING}),
    }
    programme = _programme(slug)
    assert enrich_business(programme, slug, pages.__getitem__)
    assert [(w.round, w.closes_at) for w in programme.windows] == [
        ("Round 2", "2027-01-14"),
        ("Round 3", "2027-03-29"),
    ]
    assert "Round 1" not in programme.deadline_text
    assert all(
        w.opens_at is None and w.source_url == EVENING for w in programme.windows
    )
    pages[scope] = (pages[scope][0], set())
    assert not enrich_business(_programme(slug), slug, pages.__getitem__)


@pytest.mark.parametrize(
    ("url", "old", "new"),
    [
        (EXEC, "2027.", "2028."),
        (
            EXEC,
            "Fall 2027.",
            "Fall 2027. Three application rounds for the cohort entering in Fall 2028.",
        ),
        (EXEC, "January 19, 2027", "January 19, 2026"),
        (EXEC, "January 19, 2027", "February 30, 2027"),
        (EXEC, "Round 3", "Round 4"),
        (EXEC + "/international-application", "cannot issue", "can issue"),
        (EXEC + "/international-application", "part-time", "full-time"),
        (EXEC + "/emba-faq", "Round 1", "Round 3"),
    ],
)
def test_inconsistent_haas_evidence_leaves_catalogue_unchanged(url, old, new):
    pages = _executive_pages()
    text, links = pages[url]
    pages[url] = (text.replace(old, new), links)
    programme = _programme("executive-mba")
    original = deepcopy(programme)
    assert not enrich_business(programme, "executive-mba", pages.__getitem__)
    assert programme == original


def test_scope_requires_the_part_time_degree_and_matching_directory_year_and_route():
    pages = _executive_pages()
    for slug in (
        "business-administration-law-mba-jd",
        "business-administration-law-mba-jd-hastings",
        "business-administration-mba",
        "master-of-real-estate-development-design-mredd",
    ):
        assert not enrich_business(_programme(slug), slug, {}.__getitem__)
    slug = "executive-mba"
    programme = _programme(slug)
    programme.windows[0].closes_at = "2026-05-31"
    assert not enrich_business(programme, slug, pages.__getitem__)
    pages[EXEC][1].remove(PORTAL)
    assert not enrich_business(_programme(slug), slug, pages.__getitem__)
