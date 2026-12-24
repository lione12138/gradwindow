from __future__ import annotations

import pytest

from gradwindow.programme_adapters.manchester import (
    AMBS_APPLICATION_URL,
    APPLICATION_URL,
    CATALOG_URL,
    POSTGRADUATE_URL,
    ManchesterAdapter,
)

CATALOGUE = """
<html><body>
  <a href="../21573/msc-advanced-computer-science/">Advanced Computer Science MSc</a>
  <a href="../08025/msc-aerospace-engineering/">Aerospace Engineering MSc</a>
  <a href="../21876/msc-applied-ai-for-medical-imaging/">Applied AI for Medical Imaging MSc</a>
  <a href="../10867/msc-accounting/">Accounting MSc</a>
  <a href="../09977/pgcert-approved-mental-health-professional-practice/">Approved Mental Health Professional Practice PGCert</a>
</body></html>
"""

STAGED = """
<html><head><title>MSc Advanced Computer Science (2026 entry)</title></head><body>
  <h1>MSc Advanced Computer Science</h1>
  <dl><dt>Department</dt><dd>Department of Computer Science</dd></dl>
  <p>Year of entry: 2026</p>
  <h2>Application and selection</h2>
  <h3>Staged admissions</h3>
  <p>Applications for 2026 entry:</p>
  <p>
    <strong>Stage 1</strong>: Application received by 7 November 2025;
    Decision by 9 January 2026.
    <strong>Stage 2</strong>: Application received by 2 January 2026;
    Decision by 6 March 2026.
    <strong>Stage 3</strong>: Application received by 1 May 2025;
    Decision by 1 June 2026.
  </p>
  <p>Offer conditions must be met by 31 July 2026.</p>
  <h2>Course details</h2><p>Assessment deadline 1 August 2026.</p>
</body></html>
"""

SINGLE = """
<html><body>
  <h1>MSc Aerospace Engineering</h1><p>Year of entry: 2026</p>
  <h2>Application and selection</h2>
  <p>The application deadline for this course is 31 March 2026.</p>
  <p>Offer conditions must be met by 31 July 2026.</p>
  <h2>Course details</h2>
</body></html>
"""

NO_DEADLINE = """
<html><body>
  <h1>MSc Applied AI for Medical Imaging</h1><p>Year of entry: 2026</p>
  <h2>Application and selection</h2>
  <p>Apply online. Applications are considered while places remain available.</p>
  <h2>Course details</h2>
</body></html>
"""

ACCOUNTING = """
<html><body>
  <h1>MSc Accounting</h1><p>Year of entry: 2026</p>
  <dl><dt>School/Faculty</dt><dd>Alliance Manchester Business School</dd></dl>
  <h2>Application and selection</h2>
  <p>See our <a href="https://www.alliancembs.manchester.ac.uk/study/masters/how-to-apply/">Staged Admissions Deadlines</a>.</p>
  <h2>Course details</h2>
</body></html>
"""

AMBS_DEADLINES = """
<html><body>
  <p>Applications for September 2026 entry will open on 13 October 2025.</p>
  <table>
    <tr><th>Stage</th><th>Application received by:</th><th>Application update by:</th></tr>
    <tr><td>1</td><td>7 December 2025</td><td>20 February 2026</td></tr>
    <tr><td>2</td><td>1 March 2026</td><td>1 May 2026</td></tr>
    <tr><td>3</td><td>3 May 2026</td><td>19 June 2026</td></tr>
    <tr><td>4</td><td>5 July 2026</td><td>31 July 2026</td></tr>
  </table>
</body></html>
"""

AMBS_2027_DEADLINES = """
<html><body>
  <p>Applications for September 2027 entry will open 10 October 2026.</p>
  <table><tr><td>1</td><td>10 January 2027</td></tr></table>
  <h2>Staged admissions process</h2>
  <table>
    <tr><th>Stage</th><th>Application received by</th><th>Application update by</th></tr>
    <tr><td>1</td><td>6 December 2026</td><td>19 February 2027</td></tr>
    <tr><td>2</td><td>1 March 2027</td><td>2 May 2027</td></tr>
    <tr><td>3</td><td>4 May 2027</td><td>18 June 2027</td></tr>
    <tr><td>4</td><td>4 July 2027</td><td>30 July 2027</td></tr>
    <tr><td>5</td><td>23 August 2027</td><td>31 August 2027</td></tr>
  </table>
</body></html>
"""


CENTRAL = (
    "Applications for our 2027/28 master’s programmes will open on 10 October 2026."
)
DIRECT = f"""
<h1>MSc Advanced Computer Science</h1><p>Year of entry: 2027</p>
<p>For entry in the academic year beginning September 2027</p>
<h2>Application and selection</h2>
<a href="{APPLICATION_URL}">Apply online</a>
<p>Applications for 2027 entry:</p>
<p>Stage 1: Application received by 6 November 2026; Decision by 8 January 2027.</p>
<p>Stage 2: Application received by 1 January 2027; Decision by 5 March 2027.</p>
"""


def _direct_programme(central, detail, chooser=""):
    pages = {
        CATALOG_URL: '<a href="../21573/msc-advanced-computer-science/">Advanced Computer Science MSc</a>',
        APPLICATION_URL: f"<p>{central}</p>",
        POSTGRADUATE_URL: chooser,
        "https://www.manchester.ac.uk/study/masters/courses/list/21573/msc-advanced-computer-science/": detail,
    }
    return (
        ManchesterAdapter(minimum_expected_programmes=1)
        .parse_catalog_from_fetcher(pages.__getitem__)
        .programmes[0]
    )


def test_manchester_postgraduate_chooser_must_link_to_masters():
    route = DIRECT.replace(APPLICATION_URL, POSTGRADUATE_URL)
    assert _direct_programme(CENTRAL, route).windows[0].opens_at is None
    chooser = f'<a href="{APPLICATION_URL}"><h2>Masters</h2><p>Apply now</p></a>'
    assert (
        _direct_programme(CENTRAL, route, chooser).windows[0].opens_at == "2026-10-10"
    )


def test_manchester_links_confirmed_opening_to_matching_staged_course():
    programme = _direct_programme(CENTRAL, DIRECT)
    assert [w.closes_at for w in programme.windows] == ["2026-11-06", "2027-01-01"]
    assert all(
        w.opens_at_basis == "official"
        and w.opens_at == "2026-10-10"
        and w.source_url == programme.source_url
        for w in programme.windows
    )
    assert programme.parse_status == "parsed"
    assert APPLICATION_URL in programme.deadline_text
    assert "10 October 2026" in programme.deadline_text


@pytest.mark.parametrize(
    ("central", "detail"),
    [
        ("", DIRECT),
        (CENTRAL.replace("2027/28", "2027/29"), DIRECT),
        (CENTRAL.replace("2027/28", "2026/27"), DIRECT),
        (CENTRAL.replace("10 October", "October"), DIRECT),
        (CENTRAL.replace("October", "December"), DIRECT),
        (CENTRAL + CENTRAL.replace("10 October", "12 October"), DIRECT),
        (CENTRAL, DIRECT.replace("September", "January")),
        (CENTRAL, DIRECT.replace(APPLICATION_URL, "https://example.org/apply")),
        (CENTRAL, DIRECT.replace("Stage 2", "Stage 3")),
        (CENTRAL, DIRECT.replace("6 November 2026", "6 November 2025")),
        (CENTRAL, DIRECT + "<p>Applications for this course open in November.</p>"),
        (CENTRAL, DIRECT + "<p>Stage 3: international applicants only.</p>"),
    ],
)
def test_manchester_central_date_requires_unambiguous_scope(central, detail):
    programme = _direct_programme(central, detail)
    assert programme.windows
    assert all(w.opens_at is None for w in programme.windows)


def test_manchester_adapter_reads_complete_catalogue_and_safe_deadlines() -> None:
    adapter = ManchesterAdapter(minimum_expected_programmes=4, detail_workers=1)

    def fetcher(url: str) -> str:
        if url == CATALOG_URL:
            return CATALOGUE
        if url == AMBS_APPLICATION_URL:
            return AMBS_DEADLINES
        if "/21573/" in url:
            return STAGED
        if "/08025/" in url:
            return SINGLE
        if "/21876/" in url:
            return NO_DEADLINE
        if "/10867/" in url:
            return ACCOUNTING
        raise AssertionError(url)

    catalog = adapter.parse_catalog_from_fetcher(fetcher)

    assert [programme.name for programme in catalog.programmes] == [
        "MSc Accounting",
        "MSc Advanced Computer Science",
        "MSc Aerospace Engineering",
        "MSc Applied AI for Medical Imaging",
    ]
    accounting = catalog.programmes[0]
    assert accounting.faculty == "Alliance Manchester Business School"
    assert accounting.parse_status == "parsed"
    assert [
        (window.round, window.opens_at, window.closes_at)
        for window in accounting.windows
    ] == [
        ("Stage 1", "2025-10-13", "2025-12-07"),
        ("Stage 2", "2025-10-13", "2026-03-01"),
        ("Stage 3", "2025-10-13", "2026-05-03"),
        ("Stage 4", "2025-10-13", "2026-07-05"),
    ]
    advanced = catalog.programmes[1]
    assert advanced.faculty == "Department of Computer Science"
    assert advanced.parse_status == "incomplete"
    assert [
        (window.round, window.opens_at, window.closes_at, window.intake)
        for window in advanced.windows
    ] == [
        ("Stage 1", None, "2025-11-07", "September 2026"),
        ("Stage 2", None, "2026-01-02", "September 2026"),
    ]
    aerospace = catalog.programmes[2]
    assert [(window.round, window.closes_at) for window in aerospace.windows] == [
        ("Application deadline", "2026-03-31")
    ]
    assert catalog.programmes[3].parse_status == "no-deadline"
    assert catalog.programmes[3].windows == []


def test_manchester_adapter_reads_current_business_school_stages() -> None:
    catalogue = '<a href="../10867/msc-accounting/">Accounting MSc</a>'
    adapter = ManchesterAdapter(minimum_expected_programmes=1, detail_workers=1)
    official_pages = {
        CATALOG_URL: catalogue,
        AMBS_APPLICATION_URL: AMBS_2027_DEADLINES,
        "https://www.manchester.ac.uk/study/masters/courses/list/10867/msc-accounting/": (
            ACCOUNTING.replace("entry: 2026", "entry: 2027")
        ),
    }

    catalog = adapter.parse_catalog_from_fetcher(official_pages.__getitem__)
    (accounting,) = catalog.programmes

    assert catalog.application_opens_at is None
    assert accounting.parse_status == "parsed"
    assert [window.closes_at for window in accounting.windows] == [
        "2026-12-06",
        "2027-03-01",
        "2027-05-04",
        "2027-07-04",
        "2027-08-23",
    ]
    assert all(
        window.opens_at == "2026-10-10"
        and window.opens_at_basis == "official"
        and window.intake == "September 2027"
        and window.source_url == AMBS_APPLICATION_URL
        for window in accounting.windows
    )
    assert "September 2027 entry will open 10 October 2026" in accounting.deadline_text
    assert "Stage 5: application received by 23 August 2027" in accounting.deadline_text
    assert "Application update by" not in accounting.deadline_text


@pytest.mark.parametrize(
    ("detail", "expected_deadlines"),
    [
        (ACCOUNTING, []),
        (ACCOUNTING.replace("<p>Year of entry: 2026</p>", ""), []),
        (
            ACCOUNTING.replace("entry: 2026", "entry: 2027").replace(
                "Staged Admissions Deadlines", "General application guidance"
            ),
            [],
        ),
        (
            ACCOUNTING.replace("entry: 2026", "entry: 2027").replace(
                "<h2>Course details</h2>",
                "<p>The application deadline for this course is 31 March 2027.</p>"
                "<h2>Course details</h2>",
            ),
            ["2027-03-31"],
        ),
        (
            ACCOUNTING.replace("entry: 2026", "entry: 2027").replace(
                "<h2>Course details</h2>",
                "<p>Stage 1:Application received by31 March 2027; "
                "Application update by15 April 2027.</p><h2>Course details</h2>",
            ),
            ["2027-03-31"],
        ),
    ],
    ids=[
        "other-cycle",
        "unknown-cycle",
        "no-deadline-link",
        "course-specific",
        "course-specific-stage-without-space",
    ],
)
def test_manchester_adapter_limits_shared_stages_to_confirmed_courses(
    detail: str, expected_deadlines: list[str]
) -> None:
    adapter = ManchesterAdapter(minimum_expected_programmes=1, detail_workers=1)
    programme_url = (
        "https://www.manchester.ac.uk/study/masters/courses/list/10867/msc-accounting/"
    )
    official_pages = {
        CATALOG_URL: '<a href="../10867/msc-accounting/">Accounting MSc</a>',
        AMBS_APPLICATION_URL: AMBS_2027_DEADLINES,
        programme_url: detail,
    }

    (accounting,) = adapter.parse_catalog_from_fetcher(
        official_pages.__getitem__
    ).programmes

    assert [window.closes_at for window in accounting.windows] == expected_deadlines
    assert all(
        window.opens_at is None and window.source_url == programme_url
        for window in accounting.windows
    )


def _course_result(section: str, *, entry: str = "2027"):
    url = "https://www.manchester.ac.uk/study/masters/courses/list/20641/ma-digital-media-culture-and-society/"
    pages = {
        CATALOG_URL: f'<a href="{url}">Digital Media, Culture and Society MA</a>',
        AMBS_APPLICATION_URL: AMBS_2027_DEADLINES,
        url: (
            "<h1>MA Digital Media, Culture and Society</h1>"
            f"<p>Year of entry: {entry}</p>"
            f"<h2>Application and selection</h2>{section}<h2>Course details</h2>"
        ),
    }
    adapter = ManchesterAdapter(minimum_expected_programmes=1, detail_workers=1)
    return adapter.parse_catalog_from_fetcher(pages.__getitem__).programmes[0]


def test_manchester_parses_joined_ordinals_without_counting_updates() -> None:
    course = _course_result(
        "<p>Applications for 2027 entry:</p>"
        "<p>Stage 1: Application received by6th December 2026; Application update by19th February 2027</p>"
        "<p>Stage 2: Application received by1st March 2027; Application update by2nd May 2027</p>"
        "<p>Stage 3: Application received by4th May 2027; Application update by18th June 2027</p>"
        "<p>Stage 4: Application received by4th July 2027; Application update by30th July 2027</p>"
        "<p>Stage 5: Application received by 23rd August 2027; Application update by30th August 2027</p>"
    )
    assert [(w.round, w.closes_at) for w in course.windows] == [
        ("Stage 1", "2026-12-06"),
        ("Stage 2", "2027-03-01"),
        ("Stage 3", "2027-05-04"),
        ("Stage 4", "2027-07-04"),
        ("Stage 5", "2027-08-23"),
    ]
    assert all(w.opens_at is None for w in course.windows)
    assert "Application update" not in course.deadline_text


def test_manchester_keeps_only_confirmed_rounds_in_the_entry_cycle() -> None:
    course = _course_result(
        "<p>Stage 1: Application received by 6th December 2025</p>"
        "<p>Stage 2: Application received by 31 February 2027</p>"
        "<p>Stage 3: Application update by 18 June 2027</p>"
        "<p>Stage 4: Application received by4th July 2027</p>"
        "<p>Stage 5: Application received by 23rd August 2028</p>"
    )
    assert [(w.round, w.closes_at) for w in course.windows] == [
        ("Stage 4", "2027-07-04")
    ]
    assert "2025" not in course.deadline_text
    assert "2028" not in course.deadline_text


@pytest.mark.parametrize(
    "notice",
    [
        "Application deadlines for 2027 entry are to be confirmed.",
        "Application deadline: TBC",
        "Applications for 2026 entry:",
    ],
)
def test_manchester_rejects_conflicting_course_or_shared_dates(notice: str) -> None:
    course = _course_result(
        "<dl><dt>School/Faculty</dt><dd>Alliance Manchester Business School</dd></dl>"
        f'<p>See <a href="{AMBS_APPLICATION_URL}">Staged Admissions Deadlines</a>.</p>'
        f"<p>{notice}</p>"
        "<p>Stage 2 : Complete application received by 01 March 2027.</p>"
        "<p>Decision (including interview invite) by 12 April 2027.</p>"
    )
    assert course.windows == []
    assert course.parse_status == "no-deadline"
    assert notice in course.deadline_text


def test_manchester_requires_a_cycle_and_keeps_unrelated_tbc_separate() -> None:
    section = "<p>Interview dates TBC. Applications close on 1 March 2027.</p>"
    assert not _course_result(section, entry="").windows
    assert not _course_result(section, entry="2028").windows
    assert _course_result(section).windows[0].closes_at == "2027-03-01"


def test_manchester_cannot_choose_between_conflicting_dates_in_one_stage() -> None:
    course = _course_result(
        "<p>Stage 2: Application received by 01 March 2027.</p>"
        "<p>Stage 2: Application received by 04 May 2027.</p>"
    )
    assert course.windows == []
    assert "Conflicting course deadlines for Stage 2" in course.deadline_text


def test_manchester_adapter_keeps_temporarily_failed_detail_page() -> None:
    adapter = ManchesterAdapter(minimum_expected_programmes=4, detail_workers=1)

    def fetcher(url: str) -> str:
        if url == CATALOG_URL:
            return CATALOGUE
        raise RuntimeError("temporary block")

    catalog = adapter.parse_catalog_from_fetcher(fetcher)

    assert len(catalog.programmes) == 4
    assert all(
        programme.parse_status == "no-deadline" for programme in catalog.programmes
    )
    assert all(
        "temporary block" in programme.deadline_text for programme in catalog.programmes
    )


def test_manchester_adapter_rejects_implausibly_small_catalogue() -> None:
    adapter = ManchesterAdapter(minimum_expected_programmes=5, detail_workers=1)

    with pytest.raises(ValueError, match="only contained 4 master's programmes"):
        adapter.parse_catalog_from_fetcher(lambda url: CATALOGUE)
