from __future__ import annotations

import pytest

from gradwindow.programme_adapters.helsinki import (
    APPLICATION_URL,
    CATALOG_URL,
    INTERNATIONAL_PROGRAMMES_URL,
    HelsinkiAdapter,
)

SITEMAP_URL = "https://www.helsinki.fi/sitemap-degree-programmes.xml"
DATA_SCIENCE_URL = (
    "https://www.helsinki.fi/en/degree-programmes/data-science-masters-programme"
)
FINNISH_URL = (
    "https://www.helsinki.fi/en/degree-programmes/"
    "finnish-and-finno-ugrian-languages-and-cultures-masters-programme"
)
ESCAPED_DATA_SCIENCE_URL = DATA_SCIENCE_URL.replace("/", "\\/")
GREEN_URL = (
    "https://www.helsinki.fi/en/degree-programmes/green-business-dual-masters-programme"
)
PROOF = (
    "Application period Begins: 05 Jan 2027 at 08:00 (UTC+02:00) "
    "Ends: 19 Jan 2027 at 23:59 (UTC+02:00)"
)
DETAIL = f"""
<link rel="canonical" href="{DATA_SCIENCE_URL}">
<div class="degree-programme__factbox--date__item">
  <span class="degree-programme__factbox--item__label"> Application period </span>
  <span class="degree-programme__factbox--item__value">
    <span>Begins: 05 Jan 2027 at 08:00 (UTC+02:00)</span>
    <span>Ends: 19 Jan 2027 at 23:59 (UTC+02:00)</span>
  </span>
</div>
"""
ADMISSIONS = (
    "For applicants applying through the University of Helsinki*, "
    "the application period for studies starting in autumn 2027 is from "
    "5 January 2027 to 19 January 2027."
)

SITEMAP_INDEX = f"""
<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <sitemap><loc>{SITEMAP_URL}</loc></sitemap>
</sitemapindex>
"""
PROGRAMME_SITEMAP = f"""
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url><loc>{DATA_SCIENCE_URL}</loc></url>
  <url><loc>{FINNISH_URL}</loc></url>
</urlset>
"""
INTERNATIONAL_LIST = f"""
<html><body>
  <hy-link-list data-items='[{{&quot;heading&quot;:&quot;Learn more&quot;,
    &quot;url&quot;:&quot;{ESCAPED_DATA_SCIENCE_URL}&quot;}}]'>
  </hy-link-list>
</body></html>
"""
APPLICATION_PAGE = """
<html><body>
  <p>The application period for studies starting in autumn 2027 is from
  5 to 19 Jan 2027.</p>
  <p>International Master's Programmes only have one intake per academic year.</p>
</body></html>
"""


def _adapter() -> HelsinkiAdapter:
    adapter = HelsinkiAdapter()
    adapter.minimum_expected_programmes = 2
    adapter.minimum_expected_international_programmes = 1
    return adapter


def _fetcher(url: str) -> str:
    documents = {
        CATALOG_URL: SITEMAP_INDEX,
        SITEMAP_URL: PROGRAMME_SITEMAP,
        INTERNATIONAL_PROGRAMMES_URL: INTERNATIONAL_LIST,
        APPLICATION_URL: APPLICATION_PAGE,
        DATA_SCIENCE_URL: DETAIL,
    }
    return documents[url]


def test_helsinki_confirms_each_international_programme_on_its_own_page() -> None:
    catalog = _adapter().parse_catalog_from_fetcher(_fetcher)

    assert len(catalog.programmes) == 2
    data_science = next(
        item for item in catalog.programmes if "Data Science" in item.name
    )
    finnish = next(item for item in catalog.programmes if "Finnish" in item.name)

    assert data_science.admission_route == "direct-master"
    assert data_science.parse_status == "parsed"
    assert len(data_science.windows) == 1
    assert data_science.windows[0].opens_at == "2027-01-05"
    assert data_science.windows[0].closes_at == "2027-01-19"
    assert data_science.windows[0].intake == "Autumn 2027"
    assert data_science.application_url == APPLICATION_URL
    assert data_science.windows[0].source_url == DATA_SCIENCE_URL
    assert data_science.deadline_text == PROOF
    window = data_science.windows[0]
    assert f"{window.opening_evidence} {window.closing_evidence}" == PROOF
    assert data_science.windows[0].opens_at_basis == "official"
    assert finnish.windows == []
    assert finnish.parse_status == "no-deadline"


@pytest.mark.parametrize(
    "detail",
    [
        DETAIL.replace("05 Jan", "06 Jan"),
        DETAIL.replace("19 Jan", "20 Jan"),
        DETAIL.replace("19 Jan", "32 Jan"),
        DETAIL.replace("23:59", "24:00"),
        DETAIL.replace("UTC+02:00", "UTC+03:00"),
        DETAIL.replace(" (UTC+02:00)", ""),
        DETAIL.replace("2027", "2026"),
        DETAIL.replace(DATA_SCIENCE_URL, FINNISH_URL),
        DETAIL.replace("Application period", "Attachment deadline"),
        DETAIL + DETAIL.replace("19 Jan", "20 Jan"),
        "<p>Dates to be announced</p>",
        None,
    ],
)
def test_helsinki_never_uses_central_dates_alone(detail) -> None:
    def fetcher(url: str) -> str:
        if url == DATA_SCIENCE_URL:
            if detail is None:
                raise TimeoutError
            return detail
        return _fetcher(url)

    catalog = _adapter().parse_catalog_from_fetcher(fetcher)
    assert all(not p.windows for p in catalog.programmes)
    assert catalog.warnings[0]["sourceUrl"] == DATA_SCIENCE_URL
    assert len(catalog.diagnostics["detailFailedProgrammeIds"]) == 1


@pytest.mark.parametrize(
    "route",
    [
        ADMISSIONS,
        ADMISSIONS.replace("19 Jan", "18 Jan"),
        ADMISSIONS.replace("University of Helsinki", "University of British Columbia"),
        "",
    ],
)
def test_helsinki_checks_a_separately_routed_programme(route: str) -> None:
    def fetcher(url: str) -> str:
        if url == SITEMAP_URL:
            return PROGRAMME_SITEMAP.replace(
                "</urlset>", f"<url><loc>{GREEN_URL}</loc></url></urlset>"
            )
        if url == INTERNATIONAL_PROGRAMMES_URL:
            return f"""
            <script>var unrelated = "{FINNISH_URL}";</script>
            <footer><ds-link-with-arrow ds-href="{FINNISH_URL}"></ds-link-with-arrow></footer>
            <ds-link-with-arrow ds-href="{FINNISH_URL}/news"></ds-link-with-arrow>
            <ds-link-with-arrow ds-href="{DATA_SCIENCE_URL}"></ds-link-with-arrow>
            <ds-link-with-arrow ds-href="{GREEN_URL}/admissions"></ds-link-with-arrow>
            """
        if url == GREEN_URL:
            return DETAIL.replace(DATA_SCIENCE_URL, GREEN_URL)
        if url == GREEN_URL + "/admissions":
            return route
        return _fetcher(url)

    catalog = _adapter().parse_catalog_from_fetcher(fetcher)
    by_url = {p.source_url: p for p in catalog.programmes}
    assert not by_url[FINNISH_URL].windows
    assert by_url[DATA_SCIENCE_URL].windows
    assert bool(by_url[GREEN_URL].windows) is (route == ADMISSIONS)
    assert len(catalog.warnings) == int(route != ADMISSIONS)


def test_helsinki_allows_an_explicit_change_of_time() -> None:
    def fetcher(url: str) -> str:
        return _fetcher(url).replace("23:59", "15:00")

    catalog = _adapter().parse_catalog_from_fetcher(fetcher)
    item = next(p for p in catalog.programmes if p.windows)
    assert item.deadline_text == PROOF.replace("23:59", "15:00")


def test_helsinki_rejects_conflicting_intake_calendars() -> None:
    def fetcher(url: str) -> str:
        if url == INTERNATIONAL_PROGRAMMES_URL:
            return INTERNATIONAL_LIST + APPLICATION_PAGE.replace("19 Jan", "20 Jan")
        return _fetcher(url)

    with pytest.raises(ValueError, match="inconsistent"):
        _adapter().parse_catalog_from_fetcher(fetcher)


def test_helsinki_rejects_a_truncated_international_programme_list() -> None:
    adapter = _adapter()
    adapter.minimum_expected_international_programmes = 2

    with pytest.raises(ValueError, match="only contained 1 International"):
        adapter.parse_catalog_from_fetcher(_fetcher)


def test_helsinki_requires_exact_central_application_dates() -> None:
    def fetcher(url: str) -> str:
        if url == APPLICATION_URL:
            return APPLICATION_PAGE.replace("5 to 19 Jan 2027", "January 2027")
        return _fetcher(url)

    with pytest.raises(ValueError, match="exact application period"):
        _adapter().parse_catalog_from_fetcher(fetcher)


def test_helsinki_rejects_international_urls_outside_the_catalogue() -> None:
    def fetcher(url: str) -> str:
        if url == INTERNATIONAL_PROGRAMMES_URL:
            return INTERNATIONAL_LIST.replace(
                "data-science-masters-programme",
                "missing-masters-programme",
            )
        return _fetcher(url)

    with pytest.raises(ValueError, match="did not match the sitemap catalogue"):
        _adapter().parse_catalog_from_fetcher(fetcher)
