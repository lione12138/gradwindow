from __future__ import annotations

import pytest

from gradwindow.http_client import FetchFailure
from gradwindow.programme_adapters.polyu import (
    APPLICATION_URL,
    CATALOG_URL,
    PolyUAdapter,
)

POLYU_HTML = """
<html><body>
  <div class="key-dates">
    <div class="title">SEPT 2027 Entry</div>
    <div class="swiper-slide event">
      <img alt="Application Starts" />
      <div class="event-date" data-start-date="2026-07-02" data-end-date="2026-07-02"></div>
    </div>
  </div>
  <a class="programme" href="/study/pg/tpg/2027/61030-fit-pit">
    <div class="programmes-code-and-entry-description">61030 | Sept 2027 Entry</div>
    <div class="title">Information Technology - MSc - Master of Science</div>
    <div class="deadline-section">
      <div>Local Application Deadline: 20 Oct 2026 (Early Round)</div>
      <div>Non-Local Application Deadline: 25 Feb 2027 (Main Round)</div>
    </div>
  </a>
  <a class="programme" href="/study/pg/tpg/2027/02018">
    <div class="programmes-code-and-entry-description">02018 | Sept 2027 Entry</div>
    <div class="title">Management - Doctor - Doctor</div>
  </a>
</body></html>
"""


def test_polyu_adapter_extracts_master_programmes_and_deadlines() -> None:
    catalog = PolyUAdapter(minimum_expected_programmes=1).parse_catalog(POLYU_HTML)

    assert catalog.application_opens_at == "2026-07-02"
    assert len(catalog.programmes) == 1
    programme = catalog.programmes[0]
    assert programme.id == "polyu-information-technology-msc"
    assert programme.name == "MSc in Information Technology"
    assert programme.source_url.endswith("/study/pg/tpg/2027/61030-fit-pit")
    assert [
        (item.round, item.applicant_categories, item.closes_at)
        for item in programme.windows
    ] == [
        ("Early round", ["polyu-local"], "2026-10-20"),
        ("Main round", ["polyu-non-local"], "2027-02-25"),
    ]


MAIN_ONLY = POLYU_HTML.replace("20 Oct 2026 (Early Round)", "25 Feb 2027 (Main Round)")
DETAIL = f"""
<link rel="canonical" href="https://www.polyu.edu.hk/study/pg/tpg/2027/61030-fit-pit">
<main><article class="node--prog-detail-tpg">
  <div class="prog-application-deadline">
    <div class="local">
      <div class="local">Local - Mixed Mode</div>
      <div class="deadline">Sept 2027 Entry<br>Early Round: 2026-10-20<br>Main Round: 2027-02-25</div>
    </div>
    <div class="non-local">
      <div class="non-local">Non-local - Mixed Mode</div>
      <div class="deadline">Sept 2027 Entry<br>Early Round: 2026-10-20<br>Main Round: 2027-02-25</div>
    </div>
  </div>
  <a href="{APPLICATION_URL}">Apply Now</a>
  <div class="deadline-section">Local Application Deadline: 1 Dec 2026 (Early Round)</div>
</article></main>
"""


def discover(listing=MAIN_ONLY, detail=DETAIL):
    return PolyUAdapter(minimum_expected_programmes=1).parse_catalog_from_fetcher(
        lambda url: listing if url == CATALOG_URL else detail
    )


def test_detail_keeps_early_round_for_both_routes_when_listing_hides_it():
    course = discover().programmes[0]
    assert {
        (w.applicant_categories[0], w.round, w.closes_at) for w in course.windows
    } == {
        (category, round_name, close)
        for category in ["polyu-local", "polyu-non-local"]
        for round_name, close in [
            ("Early round", "2026-10-20"),
            ("Main round", "2027-02-25"),
        ]
    }
    for window in course.windows:
        assert window.intake == "September 2027"
        assert window.opens_at_basis == "official"
        assert window.opens_at == "2026-07-02"
        assert CATALOG_URL in window.opening_evidence
        assert window.closes_at in window.closing_evidence
        assert window.deadline_evidence.source_url == course.source_url


@pytest.mark.parametrize(
    "alteration",
    [
        ("SEPT 2027 Entry", "JAN 2027 Entry"),
        ('data-start-date="2026-07-02"', 'data-start-date="2026-07-04"'),
        ("2026-07-02", "2026-02-30"),
        ("2026-07-02", "2024-07-02"),
        ("Application Starts", "Early Application Starts"),
    ],
)
def test_unrelated_or_invalid_calendar_cannot_confirm_opening(alteration):
    catalog = discover(MAIN_ONLY.replace(*alteration))
    assert catalog.application_opens_at is None
    assert all(w.opens_at is None for w in catalog.programmes[0].windows)


def test_future_cycle_must_match_path_card_calendar_and_both_detail_routes():
    def shift(html):
        return html.replace("2027", "2028").replace("2026", "2027")

    course = discover(shift(MAIN_ONLY), shift(DETAIL)).programmes[0]
    assert {w.intake for w in course.windows} == {"September 2028"}
    assert {w.opens_at for w in course.windows} == {"2027-07-02"}
    assert not discover(shift(MAIN_ONLY), DETAIL).programmes[0].windows
    with pytest.raises(ValueError, match="catalog"):
        discover(MAIN_ONLY.replace("61030 | Sept", "61030 | Jan"))


@pytest.mark.parametrize(
    "new",
    [
        "Sept 2027 Entry Not inviting applications",
        "Sept 2027 Entry Refer to https://www.polyu.edu.hk/igds.",
        "Sept 2027 Entry Main Round: 2027-02-24",
        "Sept 2027 Entry Main Round: 2027-02-25 Main Round: 2027-02-24",
        "Jan 2027 Entry Main Round: 2027-02-25",
        "Sept 2027 Entry Early Round: 2027-03-01 Main Round: 2027-02-25",
    ],
)
def test_conflicting_or_special_route_never_gets_general_calendar(new):
    detail = DETAIL.replace(
        "Sept 2027 Entry<br>Early Round: 2026-10-20<br>Main Round: 2027-02-25", new
    )
    assert not discover(detail=detail).programmes[0].windows


def test_unlabelled_date_needs_explicit_matching_round_in_directory():
    detail = DETAIL.replace(
        "Early Round: 2026-10-20<br>Main Round: 2027-02-25", "25-Feb-2027"
    )
    course = discover(detail=detail).programmes[0]
    assert len(course.windows) == 2
    assert all(w.round == "Main round" for w in course.windows)
    assert all(w.deadline_evidence.date_text == "25-Feb-2027" for w in course.windows)
    assert (
        not discover(MAIN_ONLY.replace(" (Main Round)", ""), detail)
        .programmes[0]
        .windows
    )


def test_duplicate_identity_wrong_portal_and_malformed_categories_fail_closed():
    assert (
        not discover(detail=DETAIL.replace("61030-fit-pit", "61030-xxx"))
        .programmes[0]
        .windows
    )
    assert (
        not discover(detail=DETAIL.replace(APPLICATION_URL, "https://example.net/"))
        .programmes[0]
        .windows
    )
    course = discover(
        MAIN_ONLY.replace("Non-Local Application", "Not Local Application")
    ).programmes[0]
    assert {w.applicant_categories[0] for w in course.windows} == {"polyu-local"}
    swapped = DETAIL.replace("Non-local - Mixed Mode", "Local - Mixed Mode")
    rows = discover(detail=swapped).programmes[0].windows
    assert {w.applicant_categories[0] for w in rows} == {"polyu-local"}


@pytest.mark.parametrize("code", ["45080-efm-efd-eqm-eqp", "45080-sfm-sfp-sqm-sqp"])
def test_igds_application_link_needs_explicit_referral_on_both_routes(code):
    listing = MAIN_ONLY.replace("61030-fit-pit", code).replace("61030 |", "45080 |")
    detail = DETAIL.replace("61030-fit-pit", code)
    old = "Early Round: 2026-10-20<br>Main Round: 2027-02-25"
    referral = (
        "For applications and enquiries, please refer to https://www.polyu.edu.hk/igds."
    )
    course = discover(listing, detail.replace(old, referral)).programmes[0]
    assert course.application_url == "https://www.polyu.edu.hk/igds/application.html"
    assert not course.windows
    for ambiguous in (
        detail.replace(old, referral, 1),
        detail.replace(old, referral.replace("igds.", "igds.example.org.")),
        detail.replace(old, referral).replace("Sept 2027 Entry", "Jan 2027 Entry"),
    ):
        assert (
            discover(listing, ambiguous).programmes[0].application_url
            == APPLICATION_URL
        )


def test_conflicting_start_dates_cannot_be_used_to_confirm_a_window():
    event = '<div class="event"><img alt="Application Starts"><div data-start-date="2026-07-03"></div></div>'
    listing = MAIN_ONLY.replace(
        '<div class="swiper-slide event">', event + '<div class="swiper-slide event">'
    )
    catalog = discover(listing)
    assert catalog.application_opens_at is None
    assert not any(w.opens_at for w in catalog.programmes[0].windows)


def test_unavailable_detail_is_deferred_and_cannot_inherit_a_listing_date():
    def fetch(url):
        if url == CATALOG_URL:
            return MAIN_ONLY
        raise FetchFailure("not accessible", kind="blocked")

    catalog = PolyUAdapter(minimum_expected_programmes=1).parse_catalog_from_fetcher(
        fetch
    )
    assert not catalog.programmes[0].windows
    assert catalog.diagnostics["detailFailedProgrammeIds"] == [catalog.programmes[0].id]
