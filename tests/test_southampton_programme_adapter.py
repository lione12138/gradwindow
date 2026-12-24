from __future__ import annotations

import pytest

from gradwindow.programme_adapters.southampton import (
    CATALOG_URL,
    SouthamptonAdapter,
)

CATALOGUE_HTML = """
<html><body><ul>
  <li class="course-list-item" data-study-level="pg_course">
    <a href="/courses/data-science-masters-msc">
      <div class="leading-none text-black font-semibold">MSc</div>
      <h3 class="card-title">Data Science</h3>
    </a>
  </li>
  <li class="course-list-item" data-study-level="pg_course">
    <a href="/courses/cultural-studies-masters-ma">
      <div class="leading-none text-black font-semibold">MA</div>
      <h3 class="card-title">Cultural Studies</h3>
    </a>
  </li>
  <li class="course-list-item" data-study-level="pg_course">
    <a href="/courses/nursing-adult-masters-msc">
      <div class="leading-none text-black font-semibold">MSc</div>
      <h3 class="card-title">Nursing (Adult)</h3>
    </a>
  </li>
  <li class="course-list-item" data-study-level="pg_course">
    <a href="/courses/online-teaching-masters-pgcert">
      <div class="leading-none text-black font-semibold">PGCert</div>
      <h3 class="card-title">Online Teaching</h3>
    </a>
  </li>
  <li class="course-list-item" data-study-level="ug_course_v1">
    <a href="/courses/biology-degree-msci">
      <div class="leading-none text-black font-semibold">MSci</div>
      <h3 class="card-title">Biology</h3>
    </a>
  </li>
</ul></body></html>
"""

DATA_SCIENCE_HTML = """
<html><body>
  <h1>Data Science (MSc)</h1>
  <div>Next course starts <strong>September 2026</strong></div>
  <div class="copy">
    <h3>Application deadlines</h3>
    <section><h4>UK students</h4>
      <p>The deadline to apply for this course is Wednesday 2 September 2026,
      midday UK time.</p>
    </section>
    <section><h4>International students</h4>
      <p>The deadline to apply for this course is Wednesday 19 August 2026,
      midday UK time.</p>
    </section>
  </div>
</body></html>
"""

CULTURAL_STUDIES_HTML = """
<html><body>
  <h1>Cultural Studies (MA)</h1>
  <div>Next course starts September 2026</div>
  <div class="copy">
    <h3>Application deadlines</h3>
    <p>There are different application deadlines for this course.</p>
    <ul>
      <li>International applicants: Wednesday 26 August 2026, midday UK time</li>
      <li>UK applicants: Wednesday 9 September 2026, midday UK time</li>
    </ul>
    <p>Applications for this course are open, so you can apply now.</p>
  </div>
</body></html>
"""

NURSING_HTML = """
<html><body>
  <h1>Nursing (Adult) (MSc)</h1>
  <div>Next course starts September 2026</div>
  <div class="copy">
    <h3>Application deadlines</h3>
    <p>All applications submitted by Tuesday 30th June 2026 are guaranteed
    consideration.</p>
  </div>
</body></html>
"""


def _fetcher(url: str) -> str:
    if url == CATALOG_URL:
        return CATALOGUE_HTML
    if url.endswith("/data-science-masters-msc"):
        return DATA_SCIENCE_HTML
    if url.endswith("/cultural-studies-masters-ma"):
        return CULTURAL_STUDIES_HTML
    if url.endswith("/nursing-adult-masters-msc"):
        return NURSING_HTML
    raise AssertionError(url)


UK_ONLY = "This course is not available to EU and international students."
UK_REGISTRATION = "current registration with a relevant UK professional body"
NMC = "current professional registration with the Nursing &amp; Midwifery Council"
CRITICAL_CARE = (
    "a current job contract in an advanced critical care practitioner trainee role"
)
NEONATAL = "a current job contract in a clinical or clinically related area"
NURSING = "a current job contract in an advanced clinical practice trainee role"


@pytest.mark.parametrize(
    ("registration", "contract", "restriction", "restricted"),
    [
        (UK_REGISTRATION, CRITICAL_CARE, UK_ONLY, True),
        (NMC, NEONATAL, UK_ONLY, True),
        (NMC, NURSING, UK_ONLY, True),
        (NMC, NURSING, "UK students pay fees.", False),
        ("", NURSING, UK_ONLY, False),
        (UK_REGISTRATION, "", UK_ONLY, False),
    ],
    ids=["critical-care", "neonatal", "nursing", "fee-only", "no-register", "no-job"],
)
def test_clinical_deadline_needs_course_restriction_and_registered_role(
    registration, contract, restriction, restricted
):
    html = f"""
    <h1>Advanced Clinical Practice (MSc)</h1>
    <div>Next course starts September 2027</div>
    <h2>Entry requirements</h2>
    <ul><li>{registration}</li><li>{contract}</li></ul>
    <h3>Tuition fees</h3><ul><li>{restriction}</li></ul>
    <div><h3>Application deadlines</h3>
      <p>The deadline to apply for this course is Wednesday 28 July 2027, midday UK time.</p>
    </div>"""
    catalog = SouthamptonAdapter(
        minimum_expected_programmes=3
    ).parse_catalog_from_fetcher(
        lambda url: (
            html if url.endswith("/nursing-adult-masters-msc") else _fetcher(url)
        )
    )
    (window,) = catalog.programmes[2].windows
    assert window.round == (
        "UK clinical practitioners only" if restricted else "Main deadline"
    )
    assert window.applicant_categories == (
        ["domestic-students"] if restricted else ["all"]
    )
    assert window.closes_at == "2027-07-28"
    assert window.opens_at is None


def test_clinical_fallback_does_not_replace_explicit_applicant_deadlines():
    html = DATA_SCIENCE_HTML.replace(
        "</body>", f"<p>{UK_ONLY} {UK_REGISTRATION} {CRITICAL_CARE}</p></body>"
    )
    catalog = SouthamptonAdapter(
        minimum_expected_programmes=3
    ).parse_catalog_from_fetcher(
        lambda url: html if url.endswith("/data-science-masters-msc") else _fetcher(url)
    )
    assert [w.round for w in catalog.programmes[1].windows] == [
        "UK students",
        "International students",
    ]


@pytest.mark.parametrize("other", [True, False])
def test_atas_deadlines_are_never_all_international(other):
    alternate = (
        "Other nationalities need to apply by Wednesday 18 August 2027, midday UK time."
    )
    html = f"""
    <h1>Nursing (Adult) (MSc)</h1>
    <div>Next course starts September 2027</div>
    <div><h3>Application deadlines</h3>
    UK students The deadline to apply for this course is Wednesday 1 September 2027.
    International students The deadline for nationals of countries requiring Academic
    Technology Approval Scheme (ATAS) to apply for this course is Wednesday 28 July 2027, midday UK time.
    {alternate if other else ""}
    </div>"""
    catalog = SouthamptonAdapter(
        minimum_expected_programmes=3
    ).parse_catalog_from_fetcher(
        lambda url: (
            html if url.endswith("/nursing-adult-masters-msc") else _fetcher(url)
        )
    )
    windows = catalog.programmes[2].windows
    expected = [(["domestic-students"], "2027-09-01")]
    if other:
        expected.extend(
            [
                (["international-atas-required"], "2027-07-28"),
                (["international-atas-exempt"], "2027-08-18"),
            ]
        )
    assert [(w.applicant_categories, w.closes_at) for w in windows] == expected


def test_mba_retains_the_existing_id_when_heading_changes():
    def fetcher(url):
        if url == CATALOG_URL:
            return '<li class="course-list-item" data-study-level="pg_course"><a href="/courses/master-of-business-administration-masters-mba"><div>MBA</div><h3 class="card-title">Master of Business Administration</h3></a></li>'
        return "<h1>Master of Business Administration (MBA)</h1>"

    (course,) = (
        SouthamptonAdapter(minimum_expected_programmes=1)
        .parse_catalog_from_fetcher(fetcher)
        .programmes
    )
    assert course.id == "southampton-mba-master-of-business-administration-mba"


def test_southampton_adapter_parses_catalogue_and_applicant_deadlines() -> None:
    catalog = SouthamptonAdapter(
        minimum_expected_programmes=3,
        detail_workers=2,
    ).parse_catalog_from_fetcher(_fetcher)

    assert catalog.application_opens_at is None
    assert [programme.id for programme in catalog.programmes] == [
        "southampton-cultural-studies-ma",
        "southampton-data-science-msc",
        "southampton-nursing-adult-msc",
    ]
    data_science = catalog.programmes[1]
    assert data_science.name == "Data Science (MSc)"
    assert data_science.parse_status == "incomplete"
    assert [
        (
            window.applicant_categories,
            window.opens_at,
            window.closes_at,
            window.intake,
        )
        for window in data_science.windows
    ] == [
        (["domestic-students"], None, "2026-09-02", "September 2026"),
        (["international-students"], None, "2026-08-19", "September 2026"),
    ]
    cultural_studies = catalog.programmes[0]
    assert [window.closes_at for window in cultural_studies.windows] == [
        "2026-09-09",
        "2026-08-26",
    ]
    assert "Applications for this course are open" in cultural_studies.deadline_text
    nursing = catalog.programmes[2]
    assert [
        (window.closes_at, window.applicant_categories) for window in nursing.windows
    ] == [("2026-06-30", ["all"])]


def test_southampton_adapter_rejects_incomplete_catalogue() -> None:
    adapter = SouthamptonAdapter(minimum_expected_programmes=4)

    try:
        adapter.parse_catalog_from_fetcher(_fetcher)
    except ValueError as exc:
        assert "only contained 3" in str(exc)
    else:
        raise AssertionError("Incomplete Southampton catalogue was accepted")


@pytest.mark.parametrize(
    ("course_start", "deadline", "expected"),
    [
        (
            "September 2027",
            "<p>The deadline to apply is Wednesday 18 August 2027.</p>",
            [("September 2027", "2027-08-18")],
        ),
        (
            "Closed",
            "<p>The deadline to apply is Wednesday 18 August 2027.</p>",
            [],
        ),
        (
            "September 2027",
            "<p>All applications submitted by Tuesday 30th June 2026 are guaranteed "
            "consideration.</p>",
            [],
        ),
        (
            "September 2027",
            "<p>For September 2027 entry, the deadline to apply is "
            "Wednesday 16 December 2026.</p>",
            [("September 2027", "2026-12-16")],
        ),
    ],
    ids=["current-cycle", "closed", "prior-cycle-copy", "explicit-cross-year"],
)
def test_southampton_adapter_checks_intake_before_using_deadlines(
    course_start: str, deadline: str, expected: list[tuple[str, str]]
) -> None:
    course_html = f"""
      <h1>Nursing (Adult) (MSc)</h1>
      <dl><dt>Next course starts</dt><dd><p><strong>{course_start}</strong></p></dd></dl>
      <div class="copy"><h3>Application deadlines</h3>{deadline}</div>
    """

    def fetcher(url: str) -> str:
        if url.endswith("/nursing-adult-masters-msc"):
            return course_html
        return _fetcher(url)

    catalog = SouthamptonAdapter(
        minimum_expected_programmes=3
    ).parse_catalog_from_fetcher(fetcher)
    nursing = catalog.programmes[2]

    assert [(window.intake, window.closes_at) for window in nursing.windows] == expected
    assert all(window.opens_at is None for window in nursing.windows)
    if not expected:
        assert "intake" in nursing.deadline_text.lower()
