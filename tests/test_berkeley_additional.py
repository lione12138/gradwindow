from copy import deepcopy

import pytest

from gradwindow.programme_adapters.berkeley import (
    GRAD_APPLY,
    GRAD_REQUIREMENTS,
    _programme,
)
from gradwindow.programme_adapters.berkeley_additional import (
    DASHBOARD,
    MACSS_APPLY,
    MACSS_INFO,
    MACSS_SITE,
    MBT_SITE,
    enrich_additional,
)

MBT = "master-of-biotechnology"
MACSS = "master-of-computational-social-science-macss"
PAGES = {
    MBT_SITE: (
        "Master of Biotechnology September 24, 2026: Applications for our 2027-28 cohort are now open! "
        "Applications open: September 24, 2026 Applications close: January 14, 2027 "
        "Our program admits for the summer term, so you will need to select Summer for the admit term.",
        {GRAD_APPLY},
    ),
    MACSS_APPLY: (
        "Apply MACSS",
        {"https://grad.berkeley.edu/admissions/steps-to-apply/apply/"},
    ),
    MACSS_SITE: ("UC Berkeley Master of Computational Social Science", {MACSS_INFO}),
    MACSS_INFO: (
        "Are you planning to apply for the MaCSS January 6, 2027 admissions deadline? "
        "Note: Those who are admitted in the upcoming admissions process will begin "
        "classes on June 21, 2027. The next application deadline is January 6, 2028.",
        set(),
    ),
    GRAD_APPLY: (
        "Under Application Type, select the 2027-2028 admissions cycle, then choose "
        "the appropriate term: Summer and Fall Admissions or Spring 2028 Admissions.",
        set(),
    ),
    GRAD_REQUIREMENTS: (
        "For Fall 2027 admissions, the application will open on September 24, 2026 "
        "at 12:00 pm Pacific Time.",
        {GRAD_APPLY},
    ),
    DASHBOARD: (
        "The Graduate Application for the 2027-28 admissions cycle will go live on Thursday, September 24.",
        set(),
    ),
}


def _summer(slug):
    return _programme(
        {
            "sourceUrl": f"https://grad.berkeley.edu/program/{slug}/",
            "websiteUrl": MBT_SITE if slug == MBT else MACSS_APPLY,
            "catalogueId": "123",
            "name": slug,
            "degreeTypes": "MBT" if slug == MBT else "MCSS",
            "admitTerms": "Summer",
            "deadline": "January 14, 2027" if slug == MBT else "January 6, 2027",
            "department": "test",
        }
    )


@pytest.mark.parametrize(
    "slug,source,deadline",
    [(MACSS, MACSS_INFO, "2027-01-06"), (MBT, MBT_SITE, "2027-01-14")],
)
def test_berkeley_summer_opening_requires_matching_route(slug, source, deadline):
    programme = _summer(slug)
    assert enrich_additional(programme, slug, PAGES.__getitem__)
    assert programme.application_url == GRAD_APPLY
    assert programme.parse_status == "parsed"
    (window,) = programme.windows
    assert window.intake == "Summer 2027"
    assert window.source_url == source
    assert window.opens_at == "2026-09-24"
    assert window.opens_at_basis == "official"
    assert window.closes_at == deadline
    assert "September 24, 2026" in programme.deadline_text
    assert "January 6, 2028" not in programme.deadline_text
    if slug == MACSS:
        assert "June 21, 2027" in programme.deadline_text
        assert DASHBOARD in programme.deadline_text
        assert GRAD_REQUIREMENTS in programme.deadline_text


@pytest.mark.parametrize(
    "slug,url,old,new",
    [
        (MBT, MBT_SITE, "summer term", "fall term"),
        (MBT, MBT_SITE, "January 14", "January 15"),
        (MBT, MBT_SITE, "2027-28", "2026-27"),
        (MBT, MBT_SITE, "open: September 24", "open: September 25"),
        (MBT, MBT_SITE, "", ""),
        (MACSS, MACSS_INFO, "June 21, 2027", "June 21, 2028"),
        (MACSS, MACSS_INFO, "January 6, 2027", "January 5, 2027"),
        (MACSS, MACSS_SITE, "", ""),
        (MACSS, MACSS_APPLY, "", ""),
        (MACSS, DASHBOARD, "2027-28", "2026-27"),
        (MACSS, DASHBOARD, "Thursday", "Friday"),
        (MACSS, GRAD_REQUIREMENTS, "September 24", "September 26"),
        (MACSS, GRAD_APPLY, "Summer and Fall", "Fall"),
        (MACSS, GRAD_APPLY, "2027-2028", "2027-2029"),
    ],
)
def test_incomplete_summer_evidence_does_not_mutate_directory(slug, url, old, new):
    pages = dict(PAGES)
    text, links = pages[url]
    pages[url] = (text.replace(old, new), links if old else set())
    programme = _summer(slug)
    before = deepcopy(programme)
    assert not enrich_additional(programme, slug, pages.__getitem__)
    assert programme == before
