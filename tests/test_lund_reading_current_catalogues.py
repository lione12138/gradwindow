from __future__ import annotations

import pytest

from gradwindow.programme_adapters import lund, reading

LUND_SOURCE = (
    "https://www.lunduniversity.lu.se/study/public-health-masters-programme-VAPHE"
)
LUND_INDEX = f"""
<span aria-live="polite">Showing 2 of 2 hits</span>
<li class="hit--educations"><h3><a href="{LUND_SOURCE}">Public Health</a></h3>
<span class="education-course-points">Master's programme • 2 years</span></li>
<li class="hit--educations"><h3><a href="/study/economy-EGESO">Economy</a></h3>
<span class="education-course-points">Bachelor's programme</span></li>
"""
GUIDE = """<a href="https://www.universityadmissions.se/en/key-dates-and-deadlines/">
Key dates and deadlines</a>"""
NATIONAL = """
<h2>First admissions round</h2><div><table>
<tr><td>16 October 2026</td><td>Application round opens</td></tr>
<tr><td>15 January 2027</td><td>Application deadline + last day to rank your courses*</td></tr>
<tr><td>1 February</td><td>Application fee deadline</td></tr>
</table></div>
<h2>Second admissions round</h2><table>
<tr><td>15 March 2027</td><td>Application round opens</td></tr></table>
"""
DETAIL = """
<div class="tabs-bar__wide"><div class="tabs-bar__wide__header">
<h3>Autumn Semester 2027</h3><p>Apply by 15 January.</p></div>
<a href="https://www.universityadmissions.se/intl/addtobasket?id=LU-18935&amp;period=HT_2027">Apply now</a></div>
"""


def _lund(detail=DETAIL, dates=NATIONAL, guide=GUIDE):
    pages = {
        lund.CATALOG_URL: LUND_INDEX,
        lund.APPLICATION_URL: guide,
        lund.AUTUMN_DATES_URL: dates,
        LUND_SOURCE: detail,
    }
    return (
        lund.LundAdapter(1).parse_catalog_from_fetcher(pages.__getitem__).programmes[0]
    )


def test_lund_pairs_course_with_first_round_only():
    row = _lund()
    [window] = row.windows
    assert window.intake == "Autumn 2027"
    assert (window.opens_at, window.closes_at) == ("2026-10-16", "2027-01-15")
    assert window.opens_at_basis == "official"
    assert window.applicant_categories == ["international-students"]
    assert window.source_url == LUND_SOURCE
    assert lund.AUTUMN_DATES_URL in row.deadline_text


@pytest.mark.parametrize(
    "detail",
    [
        DETAIL.replace("HT_2027", "HT_2026"),
        DETAIL.replace(
            "Apply by 15 January.", "Will open for applications 20 January."
        ),
        DETAIL.replace("15 January", "22 January"),
        DETAIL.replace("www.universityadmissions.se", "example.org"),
    ],
)
def test_lund_excludes_other_application_routes(detail):
    assert not _lund(detail).windows


def test_lund_never_guesses_a_mid_october_opening():
    assert not _lund(dates=NATIONAL.replace("16 October 2026", "Mid-October")).windows
    assert not _lund(dates=NATIONAL.replace("First admissions round", "Other")).windows
    assert not _lund(guide="Mid-October to 15 January").windows


def test_lund_validates_mixed_search_total_and_rejects_repeated_pages():
    with pytest.raises(ValueError, match="incomplete"):
        lund.LundAdapter(1).parse_pages([LUND_INDEX.replace("2 of 2", "2 of 3")])
    with pytest.raises(ValueError, match="incomplete"):
        lund.LundAdapter(1).parse_pages([LUND_INDEX.replace("2 of 2", "2 of 4")] * 2)


ROOT = "https://www.reading.ac.uk/ready-to-study/study/"
SUBJECT = ROOT + "subject-area/computer-science-pg"
MBA = ROOT + "subject-area/business-post-experience-pg/henley-executive-mba"
MBA_DETAIL = """
<table><tr><th>Executive MBA - Global (October 2027) cohort</th></tr>
<tr><td>Scholarships application deadline</td><td>3 August 2027</td></tr>
<tr><td>Final application deadline</td><td>6 September 2027</td></tr></table>"""


def test_reading_current_index_supersedes_legacy_links_and_rejects_external_hosts():
    old = ROOT + "2026/engineering-pg"
    assert reading.ReadingAdapter().extract_subject_urls(
        f'<a href="{old}">2026</a><a href="{SUBJECT}?x=1">Computer Science</a>'
        f'<a href="{SUBJECT}/">Computing</a>'
        '<a href="https://example.org/ready-to-study/study/subject-area/foo-pg">Foo</a>'
    ) == [SUBJECT]


def test_reading_checks_courses_once_and_keeps_only_actual_mba_deadline():
    adapter = reading.ReadingAdapter()
    adapter.minimum_expected_programmes = 2
    data = SUBJECT + "/msc-data-science"
    pages = {
        adapter.catalog_url: f'<a href="{SUBJECT}">Computer Science</a>',
        adapter.application_url: "Most master’s programmes do not formally close.",
        SUBJECT: f"""
        <a href="{data}">MSc Data Science</a>
        <a href="{data}#fees">MSc Data Science</a>
        <a href="{MBA}">The Henley Executive MBA - Global</a>
        <a href="{SUBJECT}/pgcert-test">PGCert Data Science</a>
        <a href="{SUBJECT}/msc-wait">MSc Test (awaiting approval)</a>
        <a href="https://example.org/ready-to-study/study/subject-area/a-pg/msc-fake">MSc Test</a>
        """,
        data: "There is no specific deadline. We recommend that you apply by 1 May 2027.",
        MBA: MBA_DETAIL,
    }
    rows = adapter.parse_catalog_from_fetcher(pages.pop).programmes
    assert not pages
    assert len(rows) == 2
    assert rows[0].id == "reading-msc-data-science-msc" and not rows[0].windows
    assert rows[1].degree_type == "MBA"
    [window] = rows[1].windows
    assert window.opens_at is None and window.closes_at == "2027-09-06"
    assert window.intake == "October 2027"


def test_reading_separates_guaranteed_consideration_from_month_only_deadlines():
    adapter = reading.ReadingAdapter()
    adapter.minimum_expected_programmes = 1
    course = SUBJECT + "/msc-speech-and-language-therapy"

    def parse(text):
        pages = {
            adapter.catalog_url: f'<a href="{SUBJECT}">Subjects</a>',
            SUBJECT: f'<a href="{course}">MSc Speech and Language Therapy</a>',
            adapter.application_url: "Master's application information",
            course: text,
        }
        return adapter.parse_catalog_from_fetcher(pages.__getitem__).programmes[0]

    row = parse(
        "In order to guarantee consideration for entry in September 2027, a complete application must be received by 23:59pm on 01 February 2027."
    )
    [window] = row.windows
    assert window.opens_at is None and window.closes_at == "2027-02-01"
    assert "guaranteed consideration" in window.round.lower()
    assert not parse(
        "Application deadline February 2027 (exact date to be confirmed)."
    ).windows
    assert not parse("Applications for entry in 2027 are not yet open.").windows
