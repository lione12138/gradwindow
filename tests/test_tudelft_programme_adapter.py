from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from gradwindow.io import read_json, write_json
from gradwindow.programme_adapters.base import InconsistentCatalogueError
from gradwindow.programme_adapters.tudelft import (
    APPLICATION_URL,
    CATALOG_URL,
    DATES_URL,
    TUDelftAdapter,
)
from gradwindow.programme_discovery import discover_programmes
from gradwindow.programme_windows import known_programme_window_candidates


def test_tudelft_adapter_extracts_msc_windows() -> None:
    catalog_html = """
    <html><body>
      <a href="/en/education/programmes/masters/ae/msc-aerospace-engineering">
        English | 2 years | Full-time MSc Aerospace Engineering
      </a>
      <a href="/en/education/programmes/masters/cie/msc-civil-engineering">
        English | 2 years | Full-time MSc Civil Engineering
      </a>
      <a href="/en/education/programmes/masters/dfi/msc-design-for-interaction">
        English | 2 years | Full-time MSc Design for Interaction
      </a>
      <a class="card" href="/en/education/programmes/masters/dfi/msc-design-for-interaction">
        <div class="card__contentWrapper">
          <section class="card__content">
            <p class="label label-keywords">English | 2 years | Full-time</p>
            <h3>MSc Design for Interaction | TU Delft</h3>
          </section>
        </div>
      </a>
      <a class="card" href="/en/education/programmes/masters/ae/msc-aerospace-engineering/master-tracks/space">
        <p class="label label-keywords">English | 2 years | Full-time</p>
        <h3>Track: Space</h3>
      </a>
      <a href="/en/education/programmes/masters/tm/msc-technical-medicine">
        Dutch | 3 years | Full-time MSc Technical Medicine
      </a>
    </body></html>
    """
    dates_html = """
    <html><body>
      <table>
        <tr>
          <td>15 October</td>
          <td>Intake of applications for MSc programmes</td>
        </tr>
        <tr>
          <td>15 January (23:59 CET)</td>
          <td>
            Application deadline for Non-EU/EFTA applicants for the MSc programmes
            <ul>
              <li>Aerospace Engineering</li>
              <li>Applied Mathematics</li>
              <li>Computer Science</li>
              <li>Design for Interaction</li>
            </ul>
          </td>
        </tr>
        <tr>
          <td>1 April (23:59 CEST)</td>
          <td>
            Application deadline non-EU/EFTA all other MSc programmes
            Application deadline EU/EFTA applicants all MSc programmes
          </td>
        </tr>
      </table>
    </body></html>
    """
    pages = {
        CATALOG_URL: catalog_html,
        DATES_URL: dates_html,
    }

    adapter = TUDelftAdapter(minimum_expected_programmes=2, intake_year=2027)
    catalog = adapter.parse_catalog_from_fetcher(pages.__getitem__)

    assert [programme.name for programme in catalog.programmes] == [
        "MSc Aerospace Engineering",
        "MSc Civil Engineering",
        "MSc Design for Interaction",
    ]
    assert [
        (
            window.round,
            window.applicant_categories,
            window.opens_at,
            window.closes_at,
            window.source_url,
        )
        for window in catalog.programmes[0].windows
    ] == [
        (
            "Non-EU/EFTA early MSc deadline",
            ["international-diploma-non-eu-efta"],
            "2026-10-15",
            "2027-01-15",
            DATES_URL,
        ),
        (
            "EU/EFTA MSc deadline",
            ["international-diploma-eu-efta"],
            "2026-10-15",
            "2027-04-01",
            DATES_URL,
        ),
    ]
    assert [
        (
            window.round,
            window.applicant_categories,
            window.opens_at,
            window.closes_at,
            window.source_url,
        )
        for window in catalog.programmes[1].windows
    ] == [
        (
            "Main MSc deadline",
            ["international-diploma"],
            "2026-10-15",
            "2027-04-01",
            DATES_URL,
        )
    ]
    design = catalog.programmes[2]
    assert design.id == "tu-delft-design-for-interaction-msc"
    assert [(item.applicant_categories, item.closes_at) for item in design.windows] == [
        (["international-diploma-non-eu-efta"], "2027-01-15"),
        (["international-diploma-eu-efta"], "2027-04-01"),
    ]
    assert design.parse_status == "incomplete"
    assert design.application_url == APPLICATION_URL
    assert "2027" not in design.deadline_text
    early, main = design.windows
    assert early.deadline_evidence.date_text == "15 January"
    assert "Design for Interaction" in early.deadline_evidence.excerpt
    assert main.deadline_evidence.date_text == "1 April"
    assert "Application deadline EU/EFTA" in main.deadline_evidence.excerpt


def test_tudelft_keeps_stable_ids_for_catalogue_title_variants() -> None:
    catalogue = """
      <a href="/en/education/programmes/masters/agp/msc-applied-geophysics">
        English | 2 years | Full-time MSc Applied Geophysics | Explore the Earth’s Subsurface | TU Delft
      </a>
      <a href="/en/education/programmes/masters/gm/msc-geomatics">
        English | 2 years | Full-time MSc Geomatics
      </a>
      <a href="/en/education/programmes/masters/til/msc-transport-infrastructure-and-logistics">
        English | 2 years | Full-time MSc Transport, Infrastructure and Logistcs | TU Delft
      </a>
    """
    dates = """
      <table>
        <tr><td>15 October</td><td>Intake of applications for MSc programmes</td></tr>
        <tr><td>15 January</td><td>Application deadline for Non-EU/EFTA applicants
          <ul><li>Computer Science</li></ul></td></tr>
        <tr><td>1 April</td><td>Application deadline EU/EFTA applicants</td></tr>
      </table>
    """
    pages = {CATALOG_URL: catalogue, DATES_URL: dates}

    catalog = TUDelftAdapter(minimum_expected_programmes=3).parse_catalog_from_fetcher(
        pages.__getitem__
    )

    assert [programme.id for programme in catalog.programmes] == [
        "tu-delft-applied-geophysics-msc",
        "tu-delft-geomatics-for-the-built-environment-msc",
        "tu-delft-transport-infrastructure-and-logistics-msc",
    ]
    assert catalog.programmes[0].windows[0].applicant_categories == ["all"]


def test_tudelft_partners_and_dutch_teacher_route_skip_general_calendar():
    routes = {
        "sgim/msc-geographical-information-management-and-applications": (
            "Geographical Information Management and Applications",
            "Utrecht",
        ),
        "ie/msc-industrial-ecology": ("Industrial Ecology", "Leiden"),
        "made/msc-metropolitan-analysis-design-and-engineering": (
            "Metropolitan Analysis, Design and Engineering",
            "Wageningen",
        ),
        "lo/msc-science-education": ("Science Education", "Dutch"),
    }
    pages = {
        CATALOG_URL: "".join(
            f'<a href="{CATALOG_URL}/{path}">English | 2 years | Full-time MSc {title}</a>'
            for path, (title, _) in routes.items()
        ),
        DATES_URL: CALENDAR,
    }
    catalog = TUDelftAdapter(minimum_expected_programmes=4).parse_catalog_from_fetcher(
        pages.__getitem__
    )
    for programme in catalog.programmes:
        path = programme.source_url.removeprefix(CATALOG_URL + "/")
        assert programme.application_url == programme.source_url
        assert programme.windows == []
        assert programme.parse_status == "no-deadline"
        assert routes[path][1] in programme.deadline_text


CALENDAR = """
    <table>
      <tr><td>16 October</td><td>Intake of applications for MSc programmes</td></tr>
      <tr><td>14 January (23:59 CET)</td>
          <td>Application deadline for Non-EU/EFTA applicants
              <ul><li>Civil Engineering</li></ul></td></tr>
      <tr><td>2 April</td><td>Application deadline non-EU/EFTA all other MSc programmes
          Application deadline EU/EFTA applicants all MSc programmes</td></tr>
    </table>
"""


def test_delft_fetches_public_html_and_retries_only_empty_catalogue(
    tmp_path, monkeypatch
):
    calls = []

    def fetch(url, **options):
        calls.append(url)
        assert options["user_agent"].startswith("GradWindow/")
        assert options["accept"] == "text/html,application/xhtml+xml"
        body = CALENDAR if url == DATES_URL else "<title>Loading</title>"
        return SimpleNamespace(body=body, final_url=url, truncated=False)

    monkeypatch.setattr("gradwindow.programme_adapters.tudelft.fetch_page", fetch)
    browser = Mock(
        return_value=f'<a href="{CATALOG_URL}/cs/msc-computer-science">'
        "English | 2 years | Full-time MSc Computer Science</a>"
    )
    write_json(tmp_path / "programs.json", {"programs": []})
    report = discover_programmes(
        TUDelftAdapter(minimum_expected_programmes=1),
        programs_path=tmp_path / "programs.json",
        state_path=tmp_path / "state.json",
        candidates_path=tmp_path / "candidates.json",
        browser_fetcher=browser,
        dry_run=True,
    )
    assert calls == [DATES_URL, CATALOG_URL]
    browser.assert_called_once_with(CATALOG_URL)
    assert report["programmesNeedingReview"] == 1
    assert report["exactWindowCount"] == 0


def test_delft_drops_partial_catalogue_cache_and_keeps_state(tmp_path):
    browser = Mock()
    state = tmp_path / "state.json"
    previous = {"universities": {TUDelftAdapter.university_id: {"count": 37}}}
    write_json(state, previous)
    with pytest.raises(InconsistentCatalogueError, match="expected at least 30"):
        discover_programmes(
            TUDelftAdapter(),
            state_path=state,
            fetcher={DATES_URL: CALENDAR, CATALOG_URL: "<html></html>"}.__getitem__,
            browser_fetcher=browser,
        )
    browser.assert_not_called()
    browser.invalidate.assert_called_once_with((CATALOG_URL,))
    assert read_json(state) == previous


def test_tudelft_yearless_observations_are_not_publishable(tmp_path):
    pages = {
        CATALOG_URL: f"""
          <a href="{CATALOG_URL}/cie/msc-civil-engineering">
            English | 2 years | Full-time MSc Civil Engineering
          </a>
          <a href="{CATALOG_URL}/cs/msc-computer-science">
            English | 2 years | Full-time MSc Computer Science
          </a>
        """,
        DATES_URL: CALENDAR,
    }
    programmes = tmp_path / "programs.json"
    candidates = tmp_path / "candidates.json"
    write_json(programmes, {"programs": []})
    report = discover_programmes(
        TUDelftAdapter(minimum_expected_programmes=2, intake_year=2028),
        programs_path=programmes,
        candidates_path=candidates,
        state_path=tmp_path / "state.json",
        fetcher=pages.__getitem__,
    )
    assert report["exactWindowCount"] == 0
    assert report["programmesNeedingReview"] == 2
    observed = {
        c["programme"]["id"]: c["windows"] for c in read_json(candidates)["items"]
    }
    early, main = observed["tu-delft-civil-engineering-msc"]
    (other,) = observed["tu-delft-computer-science-msc"]
    assert early["closesAt"] == "2028-01-14"
    assert main["closesAt"] == other["closesAt"] == "2028-04-02"
    assert other["applicantCategories"] == ["international-diploma"]
    for window in [early, main, other]:
        assert window["intake"] == "2028 (estimated cycle)"
        assert window["opensAt"] == "2027-10-16"
        assert window["opensAtBasis"] == "inferred-cycle-year"
        proof = window["deadlineEvidence"]
        assert proof["basis"] == "missing-year"
        assert proof["sourceUrl"] == DATES_URL
        assert proof["dateText"] in proof["excerpt"]
        assert "2028" not in proof["excerpt"]


@pytest.mark.parametrize(
    "dates, error",
    [
        (CALENDAR.replace("<li>Civil Engineering</li>", ""), "list is missing"),
        (CALENDAR.replace("14 January", "14 January 2028"), "day/month"),
        (CALENDAR + CALENDAR, "Expected one"),
    ],
)
def test_tudelft_does_not_assume_the_calendar_layout(dates, error):
    with pytest.raises(ValueError, match=error):
        TUDelftAdapter().parse_catalog_from_fetcher(lambda url: dates)


ARCH = CATALOG_URL + "/aubs/msc-architecture-urbanism-and-building-sciences"
GEO = CATALOG_URL + "/gm/msc-geomatics"
ROUTE = "/admission-and-application/non-dutch-bsc-degree"
ARCH_TITLE = "MSc Architecture, Urbanism and Building Sciences"
GEO_TITLE = "MSc Geomatics for the Built Environment"


def _faculty_pages():
    heading = "<h1>Non-Dutch BSc degree</h1><h3>Application procedure (2027–2029)</h3>"
    early = (
        "<dt><button>Non-EU/EFTA nationals</button></dt>"
        "<dd><p>Deadline is 15 January 2027 (23:59 CEST).</p></dd>"
    )
    main = "Deadline is <strong>1 April 2027 (23:59 CEST)</strong>."
    opening = (
        f'Our <a href="{APPLICATION_URL}">online application system</a> '
        "will be available as from 15 October 2026."
    )
    return {
        CATALOG_URL: "".join(
            f'<a href="{url}">English | 2 years | Full-time {title}</a>'
            for url, title in ((ARCH, ARCH_TITLE), (GEO, GEO_TITLE))
        ),
        DATES_URL: CALENDAR.replace("16 October", "15 October")
        .replace("14 January", "15 January")
        .replace("Civil Engineering", ARCH_TITLE.removeprefix("MSc "))
        .replace("2 April", "1 April (23:59 CEST)"),
        ARCH: f"<h1>{ARCH_TITLE}</h1>"
        "<p>Start: New students can only enrol in September.</p>",
        GEO: f"<h1>{GEO_TITLE}</h1><p>Start: September</p>",
        ARCH + ROUTE: f"{heading}<dl>{early}<dt>EU/EFTA nationals</dt>"
        f"<dd><p>{main} Rolling admission applies.</p></dd></dl><p>{opening}</p>",
        GEO + ROUTE: f"{heading}<p>{main} Rolling admission applies. {opening}</p>"
        "<h3>Scholarships</h3><p>Deadline is 1 December 2026.</p>",
    }


def test_faculty_calendar_supplies_only_its_international_diploma_windows():
    adapter = TUDelftAdapter(minimum_expected_programmes=2, intake_year=2027)
    catalog = adapter.parse_catalog_from_fetcher(_faculty_pages().__getitem__)
    arch, geo = catalog.programmes
    assert arch.parse_status == "incomplete" and geo.parse_status == "parsed"
    early, arch_main = arch.windows
    assert early.applicant_categories == ["international-diploma-non-eu-efta"]
    assert early.opens_at_basis == "inferred-cycle-year"
    assert early.deadline_evidence.basis == "missing-year"
    assert early.source_url == DATES_URL
    for programme, window, category, label in (
        (arch, arch_main, "international-diploma-eu-efta", "EU/EFTA MSc deadline"),
        (geo, geo.windows[0], "international-diploma", "Main MSc deadline"),
    ):
        assert window.intake == "September 2027"
        assert window.round == label and window.applicant_categories == [category]
        assert window.opens_at_basis == "official"
        assert (window.opens_at, window.closes_at) == ("2026-10-15", "2027-04-01")
        assert window.deadline_semantics == "on"
        assert window.source_url == programme.source_url + ROUTE
        assert window.deadline_evidence.basis == "exact"
        (candidate,) = known_programme_window_candidates(
            adapter, programme, {}, None, {}, set(), "2026-12-26T00:00:00+00:00"
        )
        record = candidate["record"]
        assert record["applicationUrl"] == APPLICATION_URL
        assert record["sourceUrl"] == window.source_url
        assert "15 October 2026" in candidate["evidenceExcerpt"]
        assert "Deadline is 1 April 2027 (23:59 CEST)." in record["evidence"]
        assert (" EU/EFTA nationals." in record["evidence"]) is (programme is arch)
        assert "15 January" not in record["evidence"]
        assert "December" not in record["evidence"]


@pytest.mark.parametrize(
    "url,original,replacement",
    [
        (GEO, "Start: September", "Start: February"),
        (GEO + ROUTE, "Non-Dutch BSc", "Dutch BSc"),
        (GEO + ROUTE, "2027–2029", "2026–2028"),
        (GEO + ROUTE, "15 October 2026", "15 October"),
        (GEO + ROUTE, "1 April 2027", "2 April 2027"),
        (GEO + ROUTE, "CEST", "CET"),
        (GEO + ROUTE, APPLICATION_URL, "https://example.org"),
        (GEO + ROUTE, "Deadline is", "For EU/EFTA nationals only. Deadline is"),
        (GEO + ROUTE, "Rolling", "Deadline is 2 April 2027. Rolling"),
        (GEO + ROUTE, "Our", "Our online application system is closed. Our"),
        (ARCH + ROUTE, "<dt>EU/EFTA nationals", "<dt>Non-EU/EFTA nationals"),
        (ARCH + ROUTE, "<p>Our", "<p>Only for non-EU/EFTA applicants. Our"),
        (ARCH + ROUTE, "1 April 2027", "1 April 2026"),
    ],
)
def test_conflicting_or_missing_faculty_scope_keeps_estimates(
    url, original, replacement
):
    pages = _faculty_pages()
    pages[url] = pages[url].replace(original, replacement)
    adapter = TUDelftAdapter(minimum_expected_programmes=2, intake_year=2027)
    catalog = adapter.parse_catalog_from_fetcher(pages.__getitem__)
    programme = next(p for p in catalog.programmes if url.startswith(p.source_url))
    assert all(w.opens_at_basis == "inferred-cycle-year" for w in programme.windows)
    assert catalog.diagnostics["detailFailedProgrammeIds"] == [programme.id]
    assert len(catalog.warnings) == 1


def test_delft_faculty_outage_is_local_and_does_not_erase_estimates():
    pages = _faculty_pages()
    del pages[ARCH + ROUTE]
    adapter = TUDelftAdapter(minimum_expected_programmes=2, intake_year=2027)
    catalog = adapter.parse_catalog_from_fetcher(pages.__getitem__)
    arch, geo = catalog.programmes
    assert catalog.diagnostics["detailFailedProgrammeIds"] == [arch.id]
    assert len(arch.windows) == 2
    assert all(w.deadline_evidence.basis == "missing-year" for w in arch.windows)
    assert geo.windows[0].opens_at_basis == "official"


def test_early_architecture_panel_confirms_the_day_but_no_clock():
    from gradwindow.frontend import _official_cutoff

    pages = _faculty_pages()
    days = "15 January 2027 (23:59 CEST)."
    reviewed = (
        days + " The programme aims for a diverse and balanced student population, "
        "which will be considered in the admission process."
    )
    pages[ARCH + ROUTE] = pages[ARCH + ROUTE].replace(days, reviewed)
    adapter = TUDelftAdapter(minimum_expected_programmes=2, intake_year=2027)
    arch, _ = adapter.parse_catalog_from_fetcher(pages.__getitem__).programmes
    assert arch.parse_status == "parsed"
    early, main = arch.windows
    assert early.applicant_categories == ["international-diploma-non-eu-efta"]
    assert early.opens_at_basis == "official" and early.intake == "September 2027"
    assert early.opens_at == "2026-10-15" and early.closes_at == "2027-01-15"
    assert early.source_url == ARCH + ROUTE
    assert main.opens_at_basis == "official"
    observed = known_programme_window_candidates(
        adapter, arch, {}, None, {}, set(), "2026-12-27T00:00:00+00:00"
    )
    assert len(observed) == 2
    by_day = {item["record"]["closesAt"]: item["record"] for item in observed}
    candidate = by_day["2027-01-15"]
    assert "Non-EU/EFTA nationals" in candidate["evidence"]
    assert (
        "23:59 CET" in candidate["evidence"] and "23:59 CEST" in candidate["evidence"]
    )
    assert "1 April" not in candidate["evidence"]
    assert _official_cutoff(dict(candidate, dataStatus="official")) is None
    assert (
        _official_cutoff(dict(by_day["2027-04-01"], dataStatus="official"))
        == "23:59+02:00"
    )

    for page, old, new in [
        (ARCH + ROUTE, "15 January 2027", "16 January 2027"),
        (ARCH + ROUTE, "15 January 2027", "15 January"),
        (ARCH + ROUTE, "15 January 2027", "15 January 2028"),
        (ARCH + ROUTE, "23:59 CEST", "18:00 CEST"),
        (ARCH + ROUTE, reviewed, reviewed + " Applications closed."),
        (DATES_URL, "15 January", "14 January"),
        (DATES_URL, "23:59 CET", "18:00 CET"),
    ]:
        edited = {**pages, page: pages[page].replace(old, new, 1)}
        arch, _ = adapter.parse_catalog_from_fetcher(edited.__getitem__).programmes
        assert arch.parse_status == "incomplete"
        assert arch.windows[0].opens_at_basis == "inferred-cycle-year"
        assert arch.windows[1].opens_at_basis == "official"
