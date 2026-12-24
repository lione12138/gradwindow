from __future__ import annotations

import pytest

from gradwindow.http_client import FetchFailure
from gradwindow.programme_adapters.edinburgh import (
    CATALOG_URL,
    EdinburghAdapter,
    _catalogue_programmes,
    _detail_failure_warnings,
    _parse_detail,
)

CATALOGUE = """
<html><body>
  <div id="psw-search-result-count">4</div>
  <div class="result"><h3><a href="/programmes/postgraduate-taught/129-applied-psychology-healthcare-for-children-and-young-people">Applied Psychology (Healthcare) for Children and Young People MSc</a></h3></div>
  <div class="result"><h3><a href="/programmes/postgraduate-taught/98-education">Education MSc</a></h3></div>
  <div class="result"><h3><a href="/programmes/postgraduate-taught/272-economics-econometrics-finance">Economics / Economics (Econometrics) / Economics (Finance) MSc</a></h3></div>
  <div class="result"><h3><a href="/programmes/postgraduate-taught/634-social-work-certificate">Advanced Social Work Studies PgCert</a></h3></div>
</body></html>
"""

EXACT = """
<html><body>
  <div class="pgt-programme-metadata__study-options"><ul><li>MSc | 2 years | Start date: February 2027</li></ul></div>
  <div class="pgt-programme-metadata__key-facts">
    <div class="pgt-programme-metadata__item"><b>School</b><p>School of Health in Social Science</p></div>
    <div class="pgt-programme-metadata__item"><b>College</b><p>College of Arts, Humanities and Social Sciences</p></div>
  </div>
  <div class="pgt-programme-applying__when">
    <h3>When to apply</h3>
    <table><thead><tr><th>Applications open</th><th>Application deadline</th></tr></thead>
      <tbody><tr><td>17 June 2026</td><td>8 July 2026</td></tr></tbody>
    </table>
  </div>
</body></html>
"""

STANDARD = """
<html><body>
  <div class="pgt-programme-metadata__study-options"><p>Start date: multiple dates</p></div>
  <div class="pgt-programme-applying__when">
    <table><thead><tr><th>Programme start date</th><th>Application deadline</th></tr></thead>
      <tbody><tr><td>14 September 2026</td><td>30 July 2026</td></tr></tbody>
    </table>
  </div>
</body></html>
"""

ROUNDS = """
<html><body>
  <div class="pgt-programme-metadata__study-options"><p>MSc | 1 year | Start date: September 2026</p></div>
  <div class="pgt-programme-applying__when">
    <p>This programme is not currently open. Applications for the next intake usually open in October.</p>
    <table><tbody>
      <tr><td><strong>Round</strong></td><td><strong>Application deadline</strong></td><td><strong>Decisions made</strong></td></tr>
      <tr><td>1</td><td>15 December</td><td>1 March</td></tr>
      <tr><td>2</td><td>31 March</td><td>31 May</td></tr>
    </tbody></table>
    <p>The Round 2 application deadline has been extended to 1 June 2026.</p>
  </div>
</body></html>
"""


def test_edinburgh_adapter_reads_catalogue_and_deadline_table_variants() -> None:
    adapter = EdinburghAdapter(
        minimum_expected_programmes=3,
        detail_workers=1,
        detail_interval_seconds=0,
    )

    def fetcher(url: str) -> str:
        if url == CATALOG_URL:
            return CATALOGUE
        if "/129-" in url:
            return EXACT
        if "/98-" in url:
            return STANDARD
        if "/272-" in url:
            return ROUNDS
        raise AssertionError(url)

    catalog = adapter.parse_catalog_from_fetcher(fetcher)

    assert [programme.id for programme in catalog.programmes] == [
        "edinburgh-applied-psychology-healthcare-for-children-and-young-people-msc",
        "edinburgh-economics-economics-econometrics-economics-finance-msc",
        "edinburgh-education-msc",
    ]
    exact = catalog.programmes[0]
    assert exact.parse_status == "parsed"
    assert exact.faculty == "College of Arts, Humanities and Social Sciences"
    assert exact.department == "School of Health in Social Science"
    assert [
        (window.opens_at, window.closes_at, window.intake) for window in exact.windows
    ] == [("2026-06-17", "2026-07-08", "February 2027")]

    rounds = catalog.programmes[1]
    assert rounds.parse_status == "incomplete"
    assert [(window.round, window.closes_at) for window in rounds.windows] == [
        ("Extended application deadline", "2026-06-01"),
    ]
    standard = catalog.programmes[2]
    assert standard.parse_status == "incomplete"
    assert [(window.closes_at, window.intake) for window in standard.windows] == [
        ("2026-07-30", "September 2026")
    ]


def _details(fragment, options="MSc | 1 year | Start date: September 2027"):
    return _parse_detail(
        _catalogue_programmes(CATALOGUE)[1],
        f"""
        <div class="pgt-programme-metadata__study-options">{options}</div>
        <div class="pgt-programme-applying__when">{fragment}</div>
        """,
    ).windows


def test_edinburgh_uses_only_unrestricted_fee_rounds():
    result = _details("""
        <p>When you are able to apply depends upon your fee status.</p>
        <h6>Deadlines for all fee statuses</h6>
        <table><tr><th>Round</th><th>Application deadline</th></tr>
        <tr><td>4</td><td>9 July 2027</td></tr></table>
        <h6>Deadlines for UK/Scotland fee status</h6>
        <p>This round is only open to applicants eligible for the UK/Scotland rate.</p>
        <table><tr><th>Round</th><th>Application deadline</th></tr>
        <tr><td>5</td><td>20 August 2027</td></tr></table>
    """)
    assert [(w.round, w.closes_at) for w in result] == [("Round 4", "2027-07-09")]


@pytest.mark.parametrize(
    "prefix",
    [
        "<h4>Full-time applicants</h4><h5>Selection deadlines</h5>",
        "<p>When you are able to apply depends upon your fee status.</p>",
    ],
)
def test_edinburgh_withholds_ambiguous_applicant_scope(prefix):
    table = """
        <table><tr><th>Round</th><th>Apply by</th></tr>
        <tr><td>1</td><td>7 January 2027</td></tr></table>
    """
    assert not _details(prefix + table)


def test_edinburgh_does_not_turn_ucas_consideration_into_a_deadline():
    assert not _details("""
        <table><tr><th>Year of entry</th><th>Equal consideration deadline</th></tr>
        <tr><td>2027</td><td>13 January 2027</td></tr></table>
    """)


def test_edinburgh_does_not_guess_intake_or_year():
    table = """
        <table><tr><th>Applications open</th><th>Apply by</th></tr>
        <tr><td>15 October</td><td>31 March 2027</td></tr>
        <tr><td>15 October 2026</td><td>31 May</td></tr></table>
    """
    assert not _details(table, "Start date: multiple dates")
    assert [(w.opens_at, w.closes_at) for w in _details(table)] == [
        (None, "2027-03-31")
    ]


def test_edinburgh_limits_row_dates_to_degree_and_intake():
    result = _details(
        """
        <table><tr><th>Programme start date</th><th>Application deadline</th></tr>
        <tr><td>1 April 2027</td><td>1 March 2027</td></tr>
        <tr><td>13 September 2027</td><td>20 August 2027</td></tr>
        <tr><td>13 September 2027</td><td>17th September 2027</td></tr>
        <tr><td>13 September</td><td>1 June 2027</td></tr></table>
        """,
        "<li>PgProfDev | Start date: multiple dates</li>"
        "<li>MSc | 3 years | Start date: September 2027</li>",
    )
    assert [(w.intake, w.closes_at) for w in result] == [
        ("September 2027", "2027-08-20")
    ]


def test_edinburgh_keeps_later_start_for_a_flexible_masters_route():
    result = _details(
        """
        <table><tr><th>Programme start date</th><th>Application deadline</th></tr>
        <tr><td>13 September 2027</td><td>30 June 2027</td></tr>
        <tr><td>12 January 2028</td><td>3 November 2027</td></tr></table>
        """,
        "<li>LLM | 1 year | Start date: September 2027</li>"
        "<li>LLM | up to 32 months | Start date: multiple dates</li>",
    )
    assert [w.intake for w in result] == ["September 2027", "January 2028"]


def test_edinburgh_adapter_checkpoints_blocked_details_without_erasing_candidates() -> (
    None
):
    adapter = EdinburghAdapter(
        minimum_expected_programmes=3,
        detail_workers=1,
        detail_interval_seconds=0,
    )

    def fetcher(url: str) -> str:
        if url == CATALOG_URL:
            return CATALOGUE
        raise FetchFailure("temporary block", kind="blocked")

    catalog = adapter.parse_catalog_from_fetcher(fetcher)
    assert adapter.catalogue_status == "degraded"
    assert catalog.diagnostics["detailQueue"]["attemptedThisRun"] == 1
    assert catalog.diagnostics["detailQueue"]["deferredThisRun"] == 2
    assert len(catalog.diagnostics["detailFailedProgrammeIds"]) == 1
    assert all(not p.windows for p in catalog.programmes)


def test_edinburgh_adapter_rejects_implausibly_small_catalogue() -> None:
    adapter = EdinburghAdapter(
        minimum_expected_programmes=4,
        detail_workers=1,
        detail_interval_seconds=0,
    )

    with pytest.raises(ValueError, match="only contained 3 master's programmes"):
        adapter.parse_catalog_from_fetcher(lambda url: CATALOGUE)


def test_edinburgh_rejects_partial_directory_before_detail_requests() -> None:
    adapter = EdinburghAdapter(minimum_expected_programmes=3)
    partial = CATALOGUE.replace(
        'id="psw-search-result-count">4', 'id="psw-search-result-count">5'
    )
    with pytest.raises(ValueError, match="result count"):
        adapter.parse_catalog_from_fetcher(lambda url: partial)


def test_edinburgh_catalogue_keeps_online_variant_and_edition_path() -> None:
    html = """
    <h3 class="field-content"><a href="/programmes/postgraduate-taught/267-business-administration-master-of">Business Administration, Master of MBA</a></h3>
    <h3 class="field-content"><a href="/programmes/postgraduate-taught/1076-business-administration-master-of-online-learning">Business Administration, Master of MBA</a></h3>
    <h3 class="field-content"><a href="/programmes/postgraduate-taught/2027/1045-comparative-education-and-international-development-ceid">Comparative Education and International Development (CEID) MSc</a></h3>
    """

    programmes = _catalogue_programmes(html)

    assert [programme.id for programme in programmes] == [
        "edinburgh-business-administration-master",
        "edinburgh-business-administration-online-learning-master",
        "edinburgh-comparative-education-and-international-development-ceid-msc",
    ]


def test_edinburgh_adapter_refreshes_only_a_bounded_cache_slice() -> None:
    first = EdinburghAdapter(
        minimum_expected_programmes=3,
        detail_workers=1,
        detail_interval_seconds=0,
    ).parse_catalog_from_fetcher(
        lambda url: (
            CATALOGUE
            if url == CATALOG_URL
            else EXACT
            if "/129-" in url
            else STANDARD
            if "/98-" in url
            else ROUNDS
        )
    )
    adapter = EdinburghAdapter(
        minimum_expected_programmes=3,
        detail_workers=1,
        detail_refresh_budget=1,
        detail_interval_seconds=0,
    )
    adapter.prepare_discovery({"adapterState": first.adapter_state})
    for entry in first.adapter_state["detailQueue"].values():
        entry["nextAttemptAt"] = "2020-01-01T00:00:00+00:00"
    detail_calls = []

    def fetcher(url: str) -> str:
        if url == CATALOG_URL:
            return CATALOGUE
        detail_calls.append(url)
        return EXACT

    second = adapter.parse_catalog_from_fetcher(fetcher)

    assert len(second.programmes) == 3
    assert len(detail_calls) == 1
    assert second.diagnostics["detailCacheHits"] == 3
    assert second.diagnostics["detailPagesFetched"] == 1


def test_edinburgh_detail_failure_warnings_distinguish_partial_and_degraded() -> None:
    assert _detail_failure_warnings(1, 25)[0]["code"] == "DETAIL_REFRESH_PARTIAL"
    assert _detail_failure_warnings(1, 10)[0]["code"] == "DETAIL_REFRESH_DEGRADED"
