from __future__ import annotations

import pytest

from gradwindow.programme_adapters.bristol import (
    CATALOG_URL,
    BristolAdapter,
    _catalogue_programmes,
    _parse_detail,
)

CATALOGUE = """
<html><body>
  <article class="search-result search-result--course">
    <a href="/study/postgraduate/taught/msc-management/">
      <div class="badge">Taught postgraduate programme</div>
      <h1>MSc Management</h1>
      <dl><dt>Awards available</dt><dd>MSc</dd></dl>
    </a>
  </article>
  <article class="search-result search-result--course">
    <a href="/study/postgraduate/taught/msc-clinical-neuropsychology/">
      <div class="badge">Taught postgraduate programme</div>
      <h1>MSc Clinical Neuropsychology</h1>
      <dl><dt>Awards available</dt><dd>MSc</dd></dl>
    </a>
  </article>
  <article class="search-result search-result--course">
    <a href="/study/postgraduate/taught/msc-health-economics/">
      <div class="badge">Taught postgraduate programme</div>
      <h1>MSc Health Economics</h1>
      <dl><dt>Awards available</dt><dd>MSc, PG Diploma</dd></dl>
    </a>
  </article>
  <article class="search-result search-result--course">
    <a href="/study/postgraduate/taught/pg-diploma-neuropsychology/">
      <div class="badge">Taught postgraduate programme</div>
      <h1>PG Diploma Neuropsychology</h1>
      <dl><dt>Awards available</dt><dd>PG Diploma</dd></dl>
    </a>
  </article>
  <article class="search-result search-result--course">
    <a href="/study/postgraduate/taught-2025/msc-management/">
      <div class="badge">Taught postgraduate programme</div>
      <h1>MSc Management</h1>
      <dl><dt>Awards available</dt><dd>MSc</dd></dl>
    </a>
  </article>
</body></html>
"""

MANAGEMENT = """
<html><head>
  <meta name="faculty" content="Arts Law and Social Sciences">
  <meta name="schools" content="University of Bristol Business School">
</head><body>
  <dl>
    <dt>Start date</dt><dd>September 2026</dd>
    <dt>Application deadline</dt><dd>
      Overseas applicants: 13 August 2026.<br>
      Home applicants: 10 September 2026.<br>
      Places are allocated continuously from September 2025.
    </dd>
  </dl>
</body></html>
"""

MULTIPLE_INTAKES = """
<html><body><dl>
  <dt>Start date</dt><dd>January 2026 September 2026 January 2027</dd>
  <dt>Application deadline</dt><dd>
    For January 2026 start: 11 December 2025.
    For September 2026 start: 10 September 2026.
    For January 2027 start: 5 January 2027.
  </dd>
</dl></body></html>
"""

AWARD_SPECIFIC = """
<html><body><dl>
  <dt>Start date</dt><dd>September 2026</dd>
  <dt>Application deadline</dt><dd>
    For MSc One year full-time on campus:
    Overseas applicants: 13 August 2026. Home applicants: 10 September 2026.
    For all other awards: Application deadline: 31 July 2026.
  </dd>
</dl></body></html>
"""

# Current course pages, checked 2026-12-23. The January and September
# deadlines on the same page do not necessarily use the same applicant scope.
CLINICAL_2027 = """
<dl>
  <dt>Start date</dt><dd>January 2027<br>September 2027<br>January 2028</dd>
  <dt>Application deadline</dt><dd>
    January 2027 start: 5 January 2027.<br>
    September 2027 start, Overseas applicants: 12 August 2027.<br>
    September 2027 start, Home applicants: 9 September 2027.
  </dd>
</dl>
"""

ORAL_MEDICINE_2027 = """
<dl>
  <dt>Start date</dt><dd>February 2027 / September 2027</dd>
  <dt>Application deadline</dt><dd>
    For February 2027 start date: Friday 18th December<br>
    For September 2027 start date:<br>
    Overseas applicants: 15 July 2027.<br>Home applicants: 5 August 2027.
  </dd>
</dl>
"""


@pytest.mark.parametrize(
    ("page", "slug", "expected"),
    [
        (
            CLINICAL_2027,
            "clinical-neuropsychology",
            [
                ("January 2027", ["all"], "2027-01-05"),
                ("September 2027", ["international"], "2027-08-12"),
                ("September 2027", ["home"], "2027-09-09"),
            ],
        ),
        (
            ORAL_MEDICINE_2027,
            "oral-medicine",
            [
                ("September 2027", ["international"], "2027-07-15"),
                ("September 2027", ["home"], "2027-08-05"),
            ],
        ),
    ],
    ids=["clinical-neuropsychology", "oral-medicine"],
)
def test_bristol_scopes_each_deadline_to_its_own_start(page, slug, expected):
    catalogue = CATALOGUE.replace("clinical-neuropsychology", slug).replace(
        "Clinical Neuropsychology", slug.replace("-", " ").title()
    )
    course = next(p for p in _catalogue_programmes(catalogue) if p.id.endswith(slug))
    result = _parse_detail(course, page)
    assert result.parse_status == "incomplete"
    assert [
        (w.intake, w.applicant_categories, w.closes_at) for w in result.windows
    ] == expected
    assert all(
        w.opens_at is None and w.source_url == course.source_url for w in result.windows
    )


@pytest.mark.parametrize(
    "start",
    [
        "",
        "To be confirmed",
        "January 2027 / September 2027",
        "January or September 2027",
        "September 2026",
    ],
)
def test_bristol_keeps_unmatched_deadline_for_review(start):
    deadline = "Overseas applicants: 12 August 2027."
    html = (
        f"<dl><dt>Start date</dt><dd>{start}</dd>"
        f"<dt>Application deadline</dt><dd>{deadline}</dd></dl>"
    )
    result = _parse_detail(_catalogue_programmes(CATALOGUE)[0], html)
    assert result.windows == []
    assert result.parse_status == "needs-review"
    assert result.deadline_text == deadline


def test_bristol_withholds_conflicting_dates_only_for_the_affected_route():
    html = CLINICAL_2027.replace(
        "September 2027 start, Home",
        "September 2027 start, Overseas applicants: 10 August 2027.<br>"
        "September 2027 start, Home",
    )
    result = _parse_detail(_catalogue_programmes(CATALOGUE)[0], html)
    assert [(w.intake, w.round) for w in result.windows] == [
        ("January 2027", "Final application deadline"),
        ("September 2027", "Home applicants"),
    ]


def test_bristol_adapter_reads_current_masters_and_deadline_variants() -> None:
    adapter = BristolAdapter(minimum_expected_programmes=3, detail_workers=1)

    def fetcher(url: str) -> str:
        if url == CATALOG_URL:
            return CATALOGUE
        if url.endswith("/msc-management/"):
            return MANAGEMENT
        if url.endswith("/msc-clinical-neuropsychology/"):
            return MULTIPLE_INTAKES
        if url.endswith("/msc-health-economics/"):
            return AWARD_SPECIFIC
        raise AssertionError(url)

    catalog = adapter.parse_catalog_from_fetcher(fetcher)

    assert catalog.application_opens_at is None
    assert [programme.id for programme in catalog.programmes] == [
        "bristol-msc-clinical-neuropsychology",
        "bristol-msc-health-economics",
        "bristol-msc-management",
    ]
    management = catalog.programmes[2]
    assert management.faculty == "Arts Law and Social Sciences"
    assert management.department == "University of Bristol Business School"
    assert management.parse_status == "incomplete"
    assert [
        (
            window.round,
            window.applicant_categories,
            window.opens_at,
            window.closes_at,
            window.intake,
        )
        for window in management.windows
    ] == [
        (
            "Overseas applicants",
            ["international"],
            None,
            "2026-08-13",
            "September 2026",
        ),
        (
            "Home applicants",
            ["home"],
            None,
            "2026-09-10",
            "September 2026",
        ),
    ]

    clinical = catalog.programmes[0]
    assert [(window.intake, window.closes_at) for window in clinical.windows] == [
        ("January 2026", "2025-12-11"),
        ("September 2026", "2026-09-10"),
        ("January 2027", "2027-01-05"),
    ]

    health = catalog.programmes[1]
    assert [window.closes_at for window in health.windows] == [
        "2026-08-13",
        "2026-09-10",
    ]


def test_bristol_adapter_keeps_failed_detail_page_without_guessing_dates() -> None:
    adapter = BristolAdapter(minimum_expected_programmes=3, detail_workers=1)

    def fetcher(url: str) -> str:
        if url == CATALOG_URL:
            return CATALOGUE
        if url.endswith("/msc-management/"):
            return MANAGEMENT
        if url.endswith("/msc-clinical-neuropsychology/"):
            raise RuntimeError("temporary block")
        if url.endswith("/msc-health-economics/"):
            return "<html><body><p>Applications open in autumn.</p></body></html>"
        raise AssertionError(url)

    catalog = adapter.parse_catalog_from_fetcher(fetcher)
    failed = catalog.programmes[0]
    no_deadline = catalog.programmes[1]

    assert failed.windows == []
    assert failed.parse_status == "no-deadline"
    assert "temporary block" in failed.deadline_text
    assert no_deadline.windows == []
    assert no_deadline.parse_status == "no-deadline"


def test_bristol_adapter_rejects_implausibly_small_catalogue() -> None:
    adapter = BristolAdapter(minimum_expected_programmes=4, detail_workers=1)

    try:
        adapter.parse_catalog_from_fetcher(lambda _: CATALOGUE)
    except ValueError as exc:
        assert "only contained 3" in str(exc)
    else:
        raise AssertionError("Expected the incomplete catalogue to be rejected")


def test_bristol_catalogue_preserves_existing_conversion_programme_id() -> None:
    catalogue = """
    <article class="search-result search-result--course">
      <a href="/study/postgraduate/taught/msc-computer-science-conversion/">
        <div class="badge">Taught postgraduate programme</div>
        <h1>MSc Computer Science (Conversion)</h1>
        <dl><dt>Awards available</dt><dd>MSc</dd></dl>
      </a>
    </article>
    """

    assert _catalogue_programmes(catalogue)[0].id == (
        "bristol-computer-science-conversion-msc"
    )
