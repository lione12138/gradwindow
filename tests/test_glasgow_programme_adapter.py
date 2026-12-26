from __future__ import annotations

import pytest

from gradwindow.programme_adapters.glasgow import GlasgowAdapter
from gradwindow.programme_windows import known_programme_window_candidates

GLASGOW_HTML = """
<html><body><ul class="programme-list">
  <li><a href="/postgraduate/taught/computingscience/">Computing Science [MSc]</a></li>
  <li><a href="/postgraduate/taught/advanced-statistics/">Advanced Statistics [MSc]</a></li>
  <li><a href="/postgraduate/taught/ai-law-the-creative-economy/">AI Law &amp; the Creative Economy [PgCert]</a></li>
  <li><a href="/postgraduate/taught/art-history/">Art History [MLitt]</a></li>
</ul></body></html>
"""

GLASGOW_DETAIL = """
<html><body>
  <h2>Application deadlines</h2>
  <p>International &amp; EU applicants</p>
  <p>Round 1 application dates: 1 October 2025 to 5 November 2025</p>
  <p>Round 2 application dates: 6 November 2025 to 17 December 2025</p>
  <p>Home applicants 21 August 2026</p>
</body></html>
"""


def test_glasgow_adapter_extracts_master_programmes() -> None:
    catalog = GlasgowAdapter(minimum_expected_programmes=1).parse_catalog(GLASGOW_HTML)

    assert [item.id for item in catalog.programmes] == [
        "glasgow-advanced-statistics-msc",
        "glasgow-art-history-mlitt",
        "glasgow-computing-science-msc",
    ]
    computing = next(
        item for item in catalog.programmes if item.id.endswith("science-msc")
    )
    assert computing.name == "MSc Computing Science"
    assert computing.windows == []
    assert computing.parse_status == "no-deadline"


def test_glasgow_adapter_extracts_detail_page_rounds() -> None:
    def fetcher(url: str) -> str:
        return GLASGOW_DETAIL if url.endswith("/computingscience/") else GLASGOW_HTML

    catalog = GlasgowAdapter(minimum_expected_programmes=1).parse_catalog_from_fetcher(
        fetcher
    )

    computing = next(
        item
        for item in catalog.programmes
        if item.id == "glasgow-computing-science-msc"
    )
    assert [
        (window.round, window.applicant_categories, window.opens_at, window.closes_at)
        for window in computing.windows
    ] == [
        (
            "International and EU round 1",
            ["international-and-eu"],
            "2025-10-01",
            "2025-11-05",
        ),
        (
            "International and EU round 2",
            ["international-and-eu"],
            "2025-11-06",
            "2025-12-17",
        ),
        ("Home applicants", ["domestic-students"], None, "2026-08-21"),
    ]
    assert computing.parse_status == "incomplete"
    # No explicit intake in the old layout. Do not promote it for any year.
    assert computing.windows[0].opens_at_basis != "official"
    assert not _candidates(computing)


def _candidates(programme):
    return known_programme_window_candidates(
        GlasgowAdapter(), programme, {}, None, {}, set(), "2026-12-26T00:00:00Z"
    )


CURRENT = """
<h2>Application deadlines</h2>
<h3><strong>For entry in September 2027</strong></h3>
<h4>International &amp; EU applicants</h4><p>+++</p>
<h3>International&nbsp;application rounds</h3>
<h5>Round 1: 1 October 2026 to 5 November 2026</h5>
<p>We will decide by 18 December 2026.</p>
<h5>Round 2: 6 November 2026 to 17 December 2026</h5>
<h5>Round 3: 18 December 2026 to 4 February 2027</h5>
<h4>UK&nbsp;applicants</h4><ul><li><strong>24 August 2027</strong></li></ul>
<a href="https://uogapply.mycampus.gla.ac.uk/apply?course=cs">Apply now</a>
<h2>Fees</h2><h5>Round 4: 1 June 2027 to 3 July 2027</h5>
"""


def _detail(html):
    adapter = GlasgowAdapter(minimum_expected_programmes=1)
    return adapter._parse_detail(
        adapter.parse_catalog(GLASGOW_HTML).programmes[0], html
    )


def test_glasgow_binds_intake_scope_and_own_round_to_each_window():
    programme = _detail(CURRENT)
    assert len(programme.windows) == 4
    uk = programme.windows[-1]
    assert uk.opens_at is None and uk.closes_at == "2027-08-24"
    assert uk.applicant_categories == ["domestic-students"]
    assert uk.deadline_evidence.source_url == programme.source_url
    assert uk.deadline_evidence.excerpt == (
        "For entry in September 2027 | UK applicants | 24 August 2027"
    )
    assert uk.deadline_evidence.date_text == "24 August 2027"
    candidates = _candidates(programme)
    assert len(candidates) == 3
    record = candidates[-1]["record"]
    assert record["intake"] == "September 2027"
    assert record["opensAt"] == "2026-12-18" and record["closesAt"] == "2027-02-04"
    assert record["applicantCategories"] == ["international-and-eu"]
    assert record["applicationUrl"].endswith("apply?course=cs")
    assert "Round 3: 18 December 2026 to 4 February 2027" in record["evidence"]
    assert "International & EU" in record["evidence"]
    assert "Round 2" not in record["evidence"]


def test_glasgow_all_applicant_calendar_and_future_year():
    page = """
    <h2>Application deadlines</h2>
    <h3>For entry in September 2028</h3>
    <h3>All applicant round dates</h3>
    <h4>Round 1: 1st October 2027 to 5 November 2027</h4>
    <h4>Round 2: 6 November 2027 to 17 December 2027</h4>
    """
    first, second = _candidates(_detail(page))
    assert first["record"]["applicantCategories"] == ["all"]
    assert first["record"]["intake"] == "September 2028"
    assert first["record"]["opensAt"] == "2027-10-01"
    assert second["record"]["round"] == "All applicants round 2"


def test_glasgow_language_requirements_are_outside_the_calendar():
    html = CURRENT.replace(
        "<a href",
        "<h3>Accepted English Language Tests</h3><h4>IELTS Academic</h4><a href",
    )
    observed = _detail(html)
    expected = _detail(CURRENT)
    assert observed.windows == expected.windows
    assert observed.application_url == expected.application_url


def test_offer_condition_takes_priority_over_general_visa_advice():
    page = (
        "<p>Apply now. You must apply for an ATAS certificate before commencing "
        "your programme of study and applying for your visa or extension of stay.</p>"
        + CURRENT.replace(
            "<h4>UK",
            "<p>On offer, apply for an ATAS certificate immediately, unless exempt.</p><h4>UK",
        )
    )
    assert all(
        "immediately" in c["record"]["evidence"] for c in _candidates(_detail(page))
    )


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("For entry in September 2027", "For entry in September 2026"),
        ("For entry in September 2027", "See admissions"),
        ("International &amp; EU applicants", "Sponsored applicants"),
        ("4 February 2027", "4 February 2026"),
        ("4 February 2027", "31 February 2027"),
        ("24 August 2027", "31 June 2027"),
        ("UK&nbsp;applicants", "All applicants"),
        ("<h4>UK", "<h3>For entry in January 2027</h3><h4>UK"),
        ("Round 3:", "Round 2:"),
        ("Round 2:", "Round 2 decision:"),
        ("6 November 2026", "5 November 2026"),
        ("UK&nbsp;applicants", "For entry in September 2027</h4><h4>All applicants"),
    ],
)
def test_glasgow_broken_calendar_does_not_produce_candidates(before, after):
    assert not _candidates(_detail(CURRENT.replace(before, after)))


def test_glasgow_no_dates_from_suspension_or_other_sections():
    assert not _candidates(
        _detail("<p>Applications are now closed for September 2027.</p>" + CURRENT)
    )
    assert (
        _detail(
            CURRENT.replace("<a href", "<h2>Other programmes</h2><a href")
        ).application_url
        == GlasgowAdapter.application_url
    )
    assert not _detail(GLASGOW_DETAIL.replace("5 November", "31 November")).windows
    assert not _candidates(
        _detail("This programme will not be running for 2027 entry." + CURRENT)
    )
    assert not _candidates(
        _detail(CURRENT.replace("Application deadlines", "Decisions"))
    )
    assert (
        _detail(
            CURRENT.replace("uogapply.mycampus.gla.ac.uk", "example.org")
        ).application_url
        == GlasgowAdapter.application_url
    )


def test_glasgow_single_deadline_includes_intake_scope_and_no_opening():
    programme = _detail("""
        <h2>Application deadlines</h2>
        <h3>For entry in September 2027</h3>
        <h4>All applicants</h4><ul><li>31 July 2027</li></ul>
        """)
    (window,) = programme.windows
    assert window.opens_at is None and not _candidates(programme)
    assert window.deadline_evidence.excerpt == (
        "For entry in September 2027 | All applicants | 31 July 2027"
    )
    assert window.deadline_evidence.basis == "exact"
