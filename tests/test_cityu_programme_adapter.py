import pytest

from gradwindow.programme_adapters.base import InconsistentCatalogueError
from gradwindow.programme_adapters.cityu import (
    APPLICATION_URL,
    CATALOG_URL,
    CityUAdapter,
)

HEADING = '<h1>Programme List <span class="programme-year">2027/28</span></h1>'
NOTICE = (
    "<p>Admissions to Master's Programmes in 2027/28 begin on 15 September 2026.</p>"
)
COMPUTING = """
<table><caption>Department of Computer Science</caption>
<tr><td>p53</td><td><a href="https://www.cityu.edu.hk/en/pg/programme/program-list/2027/college-of-computing/department-of-computer-science/p53">MSc Computer Science<br/>理學碩士(電腦科學)</a></td>
<td><div app_start_date="2026/09/15 10:00:00" app_deadline="2027/05/31 23:59:00"
app_deadline_nl="2027/05/31 23:59:00" custom-status="Closed"></div></td></tr>
</table>"""
BUSINESS = """
<table><caption>College of Business</caption>
<tr><td>P01A</td><td><a href="https://www.cityu.edu.hk/en/pg/programme/program-list/2027/college-of-business/college-of-business/p01a">Executive Master of Business Administration (Taught in Chinese)<br/>行政人員工商管理碩士</a></td>
<td><div app_start_date="2026/09/15 10:00:00" app_deadline="2027/08/20 23:59:00"
app_deadline_nl="2027/07/14 23:59:00"></div></td></tr>
</table>"""
DIGITAL_HEALTH = """
<table><caption>College of Biomedicine</caption>
<tr><td>P87</td><td><a href="https://www.cityu.edu.hk/en/pg/programme/program-list/2027/college-of-biomedicine/college-of-biomedicine/p87">Master of Digital Health</a></td>
<td><div app_start_date="2026/11/06 10:00:00" app_deadline="2027/04/30 23:59:00"
app_deadline_nl="2027/04/30 23:59:00"></div></td></tr>
</table>"""
HTML = HEADING + NOTICE + COMPUTING


def test_cityu_parses_official_local_and_nonlocal_windows() -> None:
    catalog = CityUAdapter(minimum_expected_programmes=3).parse_catalog(
        HTML + BUSINESS + DIGITAL_HEALTH
    )
    programmes = {p.id: p for p in catalog.programmes}
    programme = programmes["cityu-computer-science-msc"]
    assert programme.name == "MSc Computer Science"
    assert programme.source_url.endswith("/department-of-computer-science/p53")
    assert programme.application_url == APPLICATION_URL
    assert len(programme.windows) == 2
    assert all(w.intake == "2027/28" for w in programme.windows)
    assert all(w.opens_at_basis == "official" for w in programme.windows)
    assert all(w.source_url == CATALOG_URL for w in programme.windows)
    business = programmes[
        "cityu-p01a-executive-master-of-business-administration-taught-in-chinese"
    ]
    assert [
        (window.opens_at, window.closes_at, window.applicant_categories)
        for window in business.windows
    ] == [
        ("2026-09-15", "2027-08-20", ["cityu-local"]),
        ("2026-09-15", "2027-07-14", ["cityu-non-local"]),
    ]
    proof = business.windows[1]
    assert "P01A" in proof.opening_evidence
    assert "2027/28" in proof.opening_evidence
    assert "Non-Local" in proof.closing_evidence
    assert "app_deadline_nl" in proof.closing_evidence
    assert proof.deadline_evidence.date_text == "2027/07/14 23:59:00"
    assert proof.deadline_evidence.date_text in proof.deadline_evidence.excerpt
    health = programmes["cityu-p87-master-of-digital-health"]
    assert all(w.opens_at == "2026-11-06" for w in health.windows)
    assert "2026/11/06" in health.windows[0].opening_evidence


def test_cityu_keeps_nonstandard_deadline_times() -> None:
    chemistry = """
    <table><tr><td>p67</td><td>
    <a href="https://www.cityu.edu.hk/en/pg/programme/program-list/2027/college-of-science/department-of-chemistry/p67">MSc Chemistry</a></td>
    <td><div app_start_date="2026/09/15 10:00:00" app_deadline="2027/03/31 23:59:00"
    app_deadline_nl="2027/03/31 11:59:00"></div></td></tr></table>
    """
    catalog = CityUAdapter(minimum_expected_programmes=1).parse_catalog(
        HEADING + chemistry
    )
    local, nonlocal_ = catalog.programmes[0].windows
    assert "2027/03/31 23:59:00 HKT" in local.closing_evidence
    assert "2027/03/31 11:59:00 HKT" in nonlocal_.closing_evidence


def test_cityu_uses_catalogue_intake_for_previous_year_deadlines() -> None:
    adapter = CityUAdapter(minimum_expected_programmes=1)
    early = HTML.replace("2027/05/31", "2026/12/30")
    previous = (
        early.replace("2026", "2025")
        .replace("2027/28", "2026/27")
        .replace("/2027/", "/2026/")
    )
    for html, intake in [(previous, "2026/27"), (early, "2027/28")]:
        programme = adapter.parse_catalog(html).programmes[0]
        assert [w.intake for w in programme.windows] == [intake, intake]
        assert intake in programme.deadline_text


@pytest.mark.parametrize(
    "html",
    [
        COMPUTING,
        HTML + HEADING.replace("2027/28", "2026/27"),
        HTML.replace("2027/28", "2027/29"),
        HTML.replace("in 2027/28", "in 2026/27"),
        HTML + "<p>Admissions to Master's Programmes in 2026/27</p>",
        HTML.replace("/2027/", "/2026/"),
        HTML.replace("www.cityu.edu.hk", "www.cityu.edu.hk.example.com"),
        HTML.replace("/p53", "/p60"),
        HTML + COMPUTING.replace("2027/05/31", "2027/04/30"),
    ],
    ids=[
        "missing-heading",
        "mixed-headings",
        "invalid-cycle",
        "stale-notice",
        "conflicting-notices",
        "stale-link",
        "unofficial-host",
        "different-code",
        "conflicting-duplicate",
    ],
)
def test_cityu_rejects_unverified_or_conflicting_catalogues(html) -> None:
    with pytest.raises(InconsistentCatalogueError):
        CityUAdapter(minimum_expected_programmes=1).parse_catalog(html)


@pytest.mark.parametrize("opening", ["", "2025/09/15", "2026/09/14", "2026/02/30"])
def test_cityu_never_substitutes_the_general_opening_for_a_row(opening) -> None:
    html = HTML.replace("2026/09/15", opening)
    programme = (
        CityUAdapter(minimum_expected_programmes=1).parse_catalog(html).programmes[0]
    )
    assert not programme.windows
    assert programme.parse_status == "no-deadline"


@pytest.mark.parametrize("deadline", ["", "2026/09/14", "2028/05/31", "2027/02/29"])
def test_cityu_skips_only_the_unsupported_applicant_deadline(deadline) -> None:
    html = HEADING + BUSINESS.replace("2027/08/20", deadline)
    programme = (
        CityUAdapter(minimum_expected_programmes=1).parse_catalog(html).programmes[0]
    )
    assert [w.applicant_categories for w in programme.windows] == [["cityu-non-local"]]


def test_cityu_counts_cross_listed_programmes_once_and_omits_certificates() -> None:
    html = (
        HTML
        + '<table><tr><td></td><td><a href="/en/pg/programme/p87">P87 Master of Digital Health</a></td></tr></table>'
        + COMPUTING
        + BUSINESS.replace(
            "Executive Master of Business Administration", "Postgraduate Certificate"
        )
    )
    catalog = CityUAdapter(minimum_expected_programmes=1).parse_catalog(html)
    assert len(catalog.programmes) == 1
    assert len(catalog.programmes[0].windows) == 2
    with pytest.raises(ValueError, match="expected at least 2"):
        CityUAdapter(minimum_expected_programmes=2).parse_catalog(html)
