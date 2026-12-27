from __future__ import annotations

import pytest

from gradwindow.programme_adapters.imperial import ImperialAdapter
from gradwindow.programme_windows import known_programme_window_candidates

CATALOG_PAGE_1 = """
<html><body>
  <div class="course-card">
    <ul class="course-tags-list">
      <li class="course-tags-list__type">Postgraduate taught</li>
      <li class="course-tags-list__qualification">MSc</li>
    </ul>
    <h4 class="course-card__title">
      <a href="/study/courses/postgraduate-taught/2026/advanced-chemical-engineering/">
        Advanced Chemical Engineering
      </a>
    </h4>
  </div>
  <nav class="pagination">
    <a href="/study/courses/postgraduate-taught/?page=2">2</a>
  </nav>
</body></html>
"""

CATALOG_PAGE_2 = """
<html><body>
  <div class="course-card">
    <ul class="course-tags-list">
      <li class="course-tags-list__qualification">MSc</li>
    </ul>
    <h4 class="course-card__title">
      <a href="/study/courses/postgraduate-taught/2026/advanced-computing/">
        Advanced Computing
      </a>
    </h4>
  </div>
</body></html>
"""

ROUNDS_DETAIL = """
<html><body>
  <section class="course-key-facts__data">
    <ul class="course-key-facts__items">
      <li><h3>Qualification</h3><h4>MSc</h4></li>
      <li><h3>Start date</h3><h4>September 2026</h4></li>
      <li><h3>Delivered by</h3>
        <ul><li><h4>Department of Chemical Engineering</h4></li></ul>
      </li>
    </ul>
  </section>
  <h2>How to apply</h2>
  <h3>Apply online</h3>
  <p>You can submit one application form per year of entry.</p>
  <a href="https://myimperial.powerappsportals.com/">Apply now</a>
  <h3>Application rounds</h3>
  <div>
    <p>We operate a staged admissions process.</p>
    <h4>Round 1</h4>
    <p>Business School courses only.</p>
    <h4>Round 2</h4>
    <ul><li>Applications open on Monday 29 September 2025</li>
      <li>Applications close on Wednesday 7 January 2026</li></ul>
    <h4>Round 3</h4>
    <ul><li>Applications open on Thursday 8 January 2026</li>
      <li>Applications close on Wednesday 11 March 2026</li></ul>
  </div>
</body></html>
"""

NO_ROUNDS_DETAIL = """
<html><body>
  <section class="course-key-facts__data">
    <ul class="course-key-facts__items">
      <li><h3>Start date</h3><h4>September 2026</h4></li>
      <li><h3>Delivered by</h3><h4>Department of Computing</h4></li>
    </ul>
  </section>
  <h2>How to apply</h2>
  <p>You can choose up to two courses.</p>
  <a href="https://myimperial.powerappsportals.com/">Apply now</a>
</body></html>
"""


def test_postgraduate_filter_survives_pagination_and_rejects_undergraduate_cards():
    requested = []

    def fetch(url):
        requested.append(url)
        if "&page=2" in url:
            undergraduate = CATALOG_PAGE_1.replace(
                "Postgraduate taught", "Undergraduate"
            ).replace("MSc", "MEng")
            unlabelled = CATALOG_PAGE_2.replace(
                "postgraduate-taught/2026", "undergraduate/2027"
            ).replace("MSc", "MSci")
            return undergraduate + unlabelled + CATALOG_PAGE_2
        if "courseType=" in url:
            return CATALOG_PAGE_1
        return ROUNDS_DETAIL

    adapter = ImperialAdapter(minimum_expected_programmes=2, detail_workers=1)
    catalog = adapter.parse_catalog_from_fetcher(fetch)
    assert requested[:2] == [adapter.catalog_url, adapter.catalog_url + "&page=2"]
    assert "courseType=Postgraduate+taught" in adapter.catalog_url
    assert len(requested) == 4
    assert [p.degree_type for p in catalog.programmes] == ["MSc", "MSc"]


def test_imperial_adapter_extracts_paginated_catalog_and_rounds() -> None:
    def fetcher(url: str) -> str:
        if "page=2" in url:
            return CATALOG_PAGE_2
        if url.endswith("/advanced-chemical-engineering/"):
            return ROUNDS_DETAIL
        if url.endswith("/advanced-computing/"):
            return NO_ROUNDS_DETAIL
        return CATALOG_PAGE_1

    catalog = ImperialAdapter(
        minimum_expected_programmes=2,
        detail_workers=1,
    ).parse_catalog_from_fetcher(fetcher)

    assert [item.id for item in catalog.programmes] == [
        "imperial-advanced-chemical-engineering-msc",
        "imperial-advanced-computing-msc",
    ]
    chemical = catalog.programmes[0]
    assert chemical.name == "MSc Advanced Chemical Engineering"
    assert chemical.department == "Department of Chemical Engineering"
    assert chemical.application_url == "https://myimperial.powerappsportals.com/"
    assert [
        (window.round, window.opens_at, window.closes_at, window.intake)
        for window in chemical.windows
    ] == [
        ("Round 2", "2025-09-29", "2026-01-07", "September 2026"),
        ("Round 3", "2026-01-08", "2026-03-11", "September 2026"),
    ]
    assert chemical.parse_status == "parsed"

    computing = catalog.programmes[1]
    assert computing.department == "Department of Computing"
    assert computing.windows == []
    assert computing.parse_status == "no-deadline"


@pytest.mark.parametrize(
    ("route", "title", "slug"),
    [
        ("finance", "MSc Finance", "finance"),
        ("finance-accounting", "MSc Finance & Accounting", "finance-and-accounting"),
        ("management", "MSc in Management (MiM)", "msc-in-management"),
        ("strategic-marketing", "MSc Strategic Marketing", "strategic-marketing"),
        (
            "strategic-marketing-online",
            "MSc Strategic Marketing (online, part-time)",
            "strategic-marketing-online",
        ),
    ],
)
def test_business_school_preserves_course_identity(route, title, slug):
    source = f"/business-school/study/masters/{route}/"
    html = CATALOG_PAGE_1.replace(
        "/study/courses/postgraduate-taught/2026/advanced-chemical-engineering/", source
    ).replace("Advanced Chemical Engineering", title)
    (course,) = ImperialAdapter().parse_catalog(html).programmes
    assert course.id == f"imperial-{slug}-msc"
    assert course.name == title
    assert course.source_url == f"https://www.imperial.ac.uk{source}"


@pytest.mark.parametrize(
    "title", ["Executive MBA", "Full-Time MBA", "Global Online MBA", "Weekend MBA"]
)
def test_business_school_mba_corrects_only_display_name(title):
    slug = title.lower().replace(" ", "-")
    html = (
        CATALOG_PAGE_1.replace(
            "/study/courses/postgraduate-taught/2026/advanced-chemical-engineering/",
            f"/business-school/study/mba/{slug}/",
        )
        .replace("Advanced Chemical Engineering", title)
        .replace("MSc", "MBA")
    )
    (course,) = ImperialAdapter().parse_catalog(html).programmes
    assert course.id == f"imperial-{slug}-mba"
    assert course.name == title


def test_imperial_adapter_rejects_missing_cards() -> None:
    with pytest.raises(ValueError, match="course cards were not found"):
        ImperialAdapter(minimum_expected_programmes=1).parse_catalog("<html></html>")


def _detail(html):
    adapter = ImperialAdapter()
    programme = adapter.parse_catalog(CATALOG_PAGE_1).programmes[0]
    return adapter._parse_detail(programme, html)


@pytest.mark.parametrize(
    "start",
    [
        "",
        "September",
        "September 2027",
        "September 2025",
        "Februari 2026",
        "September 2026 or January 2027",
        "September 2026</h4></li><li><h3>Start date</h3><h4>October 2026",
    ],
)
def test_rounds_require_one_matching_explicit_intake_even_for_a_dated_url(start):
    assert not _detail(ROUNDS_DETAIL.replace("September 2026", start)).windows


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("Wednesday 7 January", "Tuesday 7 January"),
        ("Thursday 8 January", "Monday 8 January"),
        ("7 January 2026", "31 February 2026"),
        ("7 January 2026", "7 Janury 2026"),
        ("Monday 29 September 2025", "Sunday 29 September 2024"),
        ("Monday 29 September 2025", "Thursday 8 January 2026"),
        ("Wednesday 11 March 2026", "Thursday 11 March 2027"),
        ("Thursday 8 January 2026", "Wednesday 7 January 2026"),
        ("Wednesday 11 March 2026", "Tuesday 1 September 2026"),
        ("<h4>Round 3</h4>", "<h4>Round 4</h4>"),
        ("<h4>Round 3</h4>", "<h4>Round 2</h4>"),
        ("Applications close on Wednesday 7", "Decision by Wednesday 7"),
    ],
)
def test_broken_schedules_never_create_partial_or_cross_round_dates(before, after):
    assert not _detail(ROUNDS_DETAIL.replace(before, after)).windows


def test_missing_round_details_do_not_borrow_the_next_round_list():
    left, rest = ROUNDS_DETAIL.split("<h4>Round 2</h4>")
    _, right = rest.split("<h4>Round 3</h4>")
    html = left + "<h4>Round 2</h4><h4>Round 3</h4>" + right
    assert not _detail(html).windows


def test_shared_calendar_requires_consistent_starts_for_all_awards():
    other = """
    <ul class="course-key-facts__items">
      <li><h3>Qualification</h3><h4>PG Cert</h4></li>
      <li><h3>Start date</h3><h4>September 2026</h4></li>
    </ul>"""
    mixed = ROUNDS_DETAIL.replace("</section>", other + "</section>")
    assert _detail(mixed).windows == _detail(ROUNDS_DETAIL).windows
    assert not _detail(mixed.replace("Start date", "No start date", 1)).windows
    assert not _detail(mixed.replace("September 2026", "October 2026", 1)).windows


def test_round_button_does_not_borrow_a_different_accordion_panel():
    page = ROUNDS_DETAIL.replace(
        "Application rounds",
        '<button aria-controls="calendar">Application rounds</button>',
    ).replace("<div>", '<div id="calendar">')
    assert _detail(page).windows == _detail(ROUNDS_DETAIL).windows
    assert not _detail(page.replace('id="calendar"', 'id="other"')).windows


def test_identical_calendars_collapse_but_different_ones_need_review():
    heading = "<h3>Application rounds</h3>"
    calendar = heading + ROUNDS_DETAIL.split(heading)[1].split("</body>")[0]
    duplicate = ROUNDS_DETAIL.replace("</body>", calendar + "</body>")
    assert _detail(duplicate).windows == _detail(ROUNDS_DETAIL).windows
    changed = calendar.replace("Wednesday 11 March", "Thursday 12 March")
    assert not _detail(ROUNDS_DETAIL.replace("</body>", changed + "</body>")).windows


def test_conflicting_summary_does_not_override_the_calendar():
    summary = (
        "<p>Application deadlines – Round 2 closes on Thursday 8 January 2026.</p>"
    )
    assert not _detail(ROUNDS_DETAIL.replace("</body>", summary + "</body>")).windows


def test_candidate_evidence_keeps_only_its_round_and_the_course_conditions():
    page = (
        ROUNDS_DETAIL.replace("September 2026", "October 2026")
        .replace(
            "<h4>Round 1",
            "<p>Apply by 23.59 (UK time) on the closing date of an application round.</p>"
            "<h4>Round 1",
        )
        .replace(
            "</div>",
            "<p>We recommend applying as early as you can – we cannot guarantee "
            "that places will be available in later rounds.</p>"
            "<p>Students who require a student visa to study at Imperial should apply "
            "no later than 18 June 2025 to allow for CAS processing.</p></div>"
            "<p>Unless you are from an exempt nationality, you will need an ATAS "
            "certificate to obtain your visa and study this course.</p>",
        )
    )
    programme = _detail(page)
    first, second = known_programme_window_candidates(
        ImperialAdapter(), programme, {}, None, {}, set(), "2026-01-01T00:00:00Z"
    )
    assert first["record"]["intake"] == "October 2026"
    evidence = first["record"]["evidence"]
    assert (
        "Start date October 2026 Round 2 Applications open on Monday 29 September 2025"
        in evidence
    )
    assert "Applications close on Wednesday 7 January 2026" in evidence
    assert "Round 3" not in evidence and "Business School" not in evidence
    assert "Round 2" not in second["record"]["evidence"]
    for note in (
        "23.59 (UK time)",
        "one application form",
        "ATAS",
        "18 June 2025",
        "later rounds",
    ):
        assert note in evidence
    assert first["record"]["closesAt"] == "2026-01-07"
