from __future__ import annotations

import pytest

from gradwindow.http_client import FetchFailure
from gradwindow.programme_adapters import utah


def _card(name, degree="Master of Science"):
    return f'<div class="c-grid-layout__cell"><h3>{name}</h3><p class="h6">{degree}</p></div>'


KAHLERT = """
    The deadline for Fall 2027 applications is December 15, 2026.
    Applications for Fall 2028 will have to be submitted between August and December 15, 2027.
    Official tests scores must be received by December 15th.
"""

OPTIONS = [
    (
        "advanced-standing-slc",
        "Advanced Standing MSW",
        "Salt Lake City",
        "September 1, 2026",
        "Summer 2027 (May)",
    ),
    (
        "two-year-online",
        "2-Year Full-Time MSW Online",
        "Online",
        "October 15, 2026",
        "Fall 2027 (August)",
    ),
    (
        "child-welfare-distance",
        "3-Year Child Welfare Title IV-E Distance",
        "Various",
        "March 1, 2027",
        "Fall 2027 (August)",
    ),
    (
        "advanced-standing-online",
        "Advanced Standing MSW Online",
        "Online",
        "September 1, 2026",
        "Summer 2027 (May)",
    ),
    (
        "two-year",
        "2-Year Full-Time MSW",
        "Salt Lake City",
        "October 15, 2026",
        "Fall 2027 (August)",
    ),
    (
        "child-welfare-online",
        "3-Year Child Welfare Title IV-E Online",
        "Online",
        "March 1, 2028",
        "Fall 2028 (August)",
    ),
    (
        "three-year-online",
        "3-Year MSW Online Program",
        "Online",
        "March 1, 2029",
        "Fall 2029 (August)",
    ),
    (
        "child-welfare-slc",
        "3-Year Title IV-E Salt Lake City Evening",
        "Salt Lake City",
        "March 1, 2029",
        "Fall 2029 (August)",
    ),
]


def _msw(options=OPTIONS):
    data = ""
    for slug, name, location, closes, start in options:
        year = int(start.split()[1])
        data += f"""<tr><td><a href="/msw/programs/{slug}.php">{name}</a> (every year)</td>
        <td>{location}</td><td>45 credits</td><td>August 1, {year - 1}</td><td>{closes}</td>
        <td>May 1, {year}</td><td>May 15, {year}</td><td>{start}</td></tr>"""
    return f"""<h1>MSW Program Deadlines</h1><table><tr>
    <th>Program Option</th><th>Program Location</th><th>Program Length</th>
    <th>Application Opens</th><th>Application Deadline</th><th>Admission Decision Date*</th>
    <th>Deadline to Accept Offer of Admission</th><th>Program Start Date</th>
    </tr>{data}</table>"""


def _catalog(kahlert=KAHLERT, msw=None):
    def fetch(url):
        if url == utah.DIRECTORY_DATA_URL:
            return "".join(
                [
                    _card("Computing MS"),
                    _card("Computer Science MS"),
                    _card("Computing MS"),
                    _card("Social Work MSW", "Master of Social Work"),
                    _card("Physics MS"),
                ]
            )
        if url == utah.APPLICATION_URL:
            return "Each graduate program sets its own application deadlines. Online application system."
        if url == utah.KAHLERT_DEADLINE_URL:
            return kahlert
        if url == utah.MSW_DEADLINE_URL:
            if isinstance(msw, Exception):
                raise msw
            return msw if msw is not None else _msw()
        raise AssertionError(url)

    return utah.UtahAdapter(minimum_expected_programmes=4).parse_catalog_from_fetcher(
        fetch
    )


def test_kahlert_preserves_each_cycle_and_msw_dates_are_programme_specific():
    catalog = _catalog()
    rows = {p.name: p for p in catalog.programmes}
    assert len(rows) == 4 and not catalog.warnings
    for name in utah.KAHLERT_PROGRAMMES:
        p = rows[name]
        assert [(w.intake, w.closes_at) for w in p.windows] == [
            ("Fall 2027", "2026-12-15"),
            ("Fall 2028", "2027-12-15"),
        ]
        assert all(
            w.opens_at is None and w.opens_at_basis == "missing" for w in p.windows
        )
        assert p.parse_status == "incomplete"
    assert not rows["Physics MS"].windows
    social = rows["Social Work MSW"]
    assert social.application_url == utah.MSW_APPLICATION_URL
    assert len(social.windows) == 8
    assert [(w.round, w.intake, w.closes_at) for w in social.windows[:3]] == [
        ("Advanced Standing MSW", "Summer 2027 (May)", "2026-09-01"),
        ("2-Year Full-Time MSW Online", "Fall 2027 (August)", "2026-10-15"),
        (
            "3-Year Child Welfare Title IV-E Distance",
            "Fall 2027 (August)",
            "2027-03-01",
        ),
    ]
    assert social.windows[-1].opens_at == "2028-08-01"
    assert social.windows[-1].closes_at == "2029-03-01"
    assert social.windows[0].opens_at == "2026-08-01"
    assert all(
        w.opens_at_basis == "official" and w.source_url == utah.MSW_DEADLINE_URL
        for w in social.windows
    )


@pytest.mark.parametrize(
    "source",
    [
        "Official test scores are due by December 15, 2027.",
        KAHLERT.replace("December 15, 2026", "December 15, 2027"),
        KAHLERT + " The deadline for Fall 2027 applications is December 16, 2026.",
    ],
)
def test_bad_department_does_not_clear_other_windows(source):
    catalog = _catalog(kahlert=source)
    assert set(catalog.diagnostics["detailFailedProgrammeIds"]) == {
        "utah-computer-science-ms-master-of-science",
        "utah-computing-ms-master-of-science",
    }
    assert len([p for p in catalog.programmes if p.windows]) == 1
    assert catalog.warnings[0]["sourceUrl"] == utah.KAHLERT_DEADLINE_URL


@pytest.mark.parametrize(
    "msw",
    [
        _msw().replace("Application Deadline", "Acceptance Deadline"),
        _msw().replace("August 1, 2026", "August 2026"),
        _msw().replace("March 1, 2027", "March 1, 2028"),
        _msw().replace("/msw/programs/", "https://other.example/msw/programs/"),
        _msw().replace("Fall 2027", "Fall 2031"),
        _msw(OPTIONS[:-1]),
        _msw().replace("two-year-online.php", "two-year.php"),
        _msw().replace("child-welfare-online.php", "other.php"),
        FetchFailure("HTTP 503", kind="server"),
    ],
)
def test_msw_invalid_column_dates_or_links_defer_only_social_work(msw):
    catalog = _catalog(msw=msw)
    assert catalog.diagnostics["detailFailedProgrammeIds"] == [
        "utah-social-work-msw-master-of-social-work"
    ]
    assert {p.name for p in catalog.programmes if p.windows} == utah.KAHLERT_PROGRAMMES


def test_eccles_separates_international_deadline_from_scholarships_and_offer_dates():
    url = utah.ECCLES["Finance MS"]
    page = """<title>Admissions | Master of Science in Finance | David Eccles School of Business</title>
    <table><tr><th colspan="2">Fall 2027 Entry</th></tr>
    <tr><td>Priority Deadline</td><td>February 1, 2027</td></tr>
    <tr><td>International Deadline</td><td>April 1, 2027</td></tr>
    <tr><td>Scholarship Deadline</td><td>June 1, 2027</td></tr>
    <tr><td>Final Deadline</td><td>August 1, 2027</td></tr></table>"""
    windows = utah._eccles_windows(page, url, "Finance MS")
    assert [(w.closes_at, w.applicant_categories) for w in windows] == [
        ("2027-02-01", ["all"]),
        ("2027-04-01", ["international-students"]),
    ]
    assert all(w.opens_at is None and w.opens_at_basis == "missing" for w in windows)
    with pytest.raises(ValueError):
        utah._eccles_windows(page, url, "Business Analytics MS")
