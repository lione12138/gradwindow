import pytest

from gradwindow.programme_adapters.um import CATALOG_URL, DEADLINES_URL, UMAdapter
from gradwindow.programme_windows import known_programme_window_candidates

ROOT = '<a href="pg-faculty-of-dentistry">DENTISTRY</a>'
FACULTY = """
<div class="course-card coursework" data-mode="fulltime" data-category="coursework">
<a href="master-of-community-oral-health-coursework">Master of Community Oral Health</a></div>
<div class="course-card clinical" data-mode="fulltime" data-category="clinical">
<a href="master-of-oral-science-clinical">Master of Oral Science</a></div>
<div class="course-card research" data-mode="fulltime" data-category="research">
<a href="master-of-dental-science-research">Master of Dental Science</a></div>
"""
HEAD = """<tr><td>CHANNELS</td><td>INTAKE</td><td>OPEN APPLICATION</td>
<td>APPLICATION DEADLINE</td><td>PROGRAMMES SEARCH</td></tr>"""
DENTAL = """<tr><td>POSTGRADUATE - FOR MALAYSIAN AND INTERNATIONAL</td>
<td>S<span>emester I (October) Inta</span>ke, Academic Session 2027/2028</td>
<td>11 Nov 2026</td><td>3 Jan 2027</td>
<td>Mode of Delivery: Conventional Faculty: Dentistry
<br>- Master of Community Oral Health* <br>- Master of Oral Science**
<br>Mode of Study: Full-Time Level of Study: * Master Mode of Programme: *Coursework **Clinical</td></tr>"""
GENERAL = """<tr><td>POSTGRADUATE - FOR MALAYSIAN</td>
<td>Semester I (October) Intake, Academic Session 2026/2027 Note: Open for all Programmes without Interview only</td>
<td>09 Feb 2026</td><td>30 Sept 2026</td>
<td>Mode of Delivery: Conventional Faculty: Selection based on the Programme Selection
Mode of Study: Full-Time Level of Study: * Master Mode of Programme: * Coursework * Mixed Mode</td></tr>
<tr><td rowspan="2">POSTGRADUATE - FOR MALAYSIAN AND INTERNATIONAL</td>
<td rowspan="2">Semester II (March) Intake, Academic Session 2026/2027</td>
<td>7 Sept 2026</td><td>30 Jan 2027</td><td>Faculty: Selection based on the Programme Selection
Mode of Programme: * Coursework * Mixed Mode</td></tr>
<tr><td>23 Nov 2026</td><td>18 April 2027</td><td>Mode of Programme: * Research</td></tr>"""


def catalogue(rows=DENTAL, faculty=FACULTY, root=ROOT):
    pages = {
        CATALOG_URL: root,
        DEADLINES_URL: f"<table>{HEAD}{rows}</table>",
        "https://study.um.edu.my/pg-faculty-of-dentistry": faculty,
    }
    catalog = UMAdapter(minimum_expected_programmes=2).parse_catalog_from_fetcher(
        lambda url: pages[url]
    )
    return {p.id: p for p in catalog.programmes}


def test_um_named_rounds_use_own_mode_and_proof():
    items = catalogue(GENERAL + DENTAL)
    assert not items["um-master-of-dental-science"].windows
    for suffix, mode in [
        ("community-oral-health", "Coursework"),
        ("oral-science", "Clinical"),
    ]:
        p = items["um-master-of-" + suffix]
        (candidate,) = known_programme_window_candidates(
            UMAdapter(), p, {}, None, {}, set(), "2026-12-26T00:00:00Z"
        )
        record = candidate["record"]
        assert record["applicantCategories"] == ["all"]
        assert record["intake"] == "October 2027"
        assert record["round"] == mode
        assert record["opensAt"] == "2026-11-11" and record["closesAt"] == "2027-01-03"
        assert record["sourceUrl"] == DEADLINES_URL
        assert p.name in record["evidence"] and mode in record["evidence"]
        assert "MALAYSIAN AND INTERNATIONAL" in record["evidence"]
        assert "3 Jan 2027" in record["evidence"] and "30 Jan" not in record["evidence"]


def test_um_rejects_selected_programme_calendar_and_keeps_legacy_catalogue_id():
    extra = '<div class="course-card coursework"><a href="research-ethics">Master of Computer Science (Applied Computing)</a></div>'
    items = catalogue(GENERAL, FACULTY + extra)
    assert "um-computer-science-applied-computing-master" in items
    assert all(not p.windows for p in items.values())


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("2027/2028", "2027/2029"),
        ("2027/2028", ""),
        ("3 Jan 2027", "31 Feb 2027"),
        ("3 Jan 2027", "3 Jan 2025"),
        ("3 Jan 2027", "3 Jan 2028"),
        ("3 Jan 2027", "3 Jan 2027 except for some applicants"),
        ("2027/2028", "2027/2028 Note: Open for all Programmes without Interview only"),
        ("FOR MALAYSIAN AND INTERNATIONAL", "FOR SELECTED APPLICANTS"),
        ("Dentistry", "Pharmacy"),
        ("Full-Time", "Part-Time"),
        ("Level of Study: * Master", "Level of Study: * Doctorate"),
        ("*Coursework **Clinical", "**Coursework *Clinical"),
    ],
)
def test_um_incomplete_or_ambiguous_calendar_is_not_a_window(before, after):
    assert not any(p.windows for p in catalogue(DENTAL.replace(before, after)).values())


def test_um_requires_matching_card_metadata_not_url_or_name_fragment():
    bad = FACULTY.replace(
        'data-category="clinical"', 'data-category="research"'
    ).replace("Health</a>", "Health Studies</a>")
    assert not any(p.windows for p in catalogue(faculty=bad).values())


def test_um_duplicate_and_conflicting_schedules():
    assert len(catalogue(DENTAL * 2)["um-master-of-oral-science"].windows) == 1
    assert not any(
        p.windows for p in catalogue(DENTAL + DENTAL.replace("3 Jan", "6 Jan")).values()
    )


def test_um_session_rollover_and_explicit_category():
    row = (
        DENTAL.replace("2027/2028", "2028/2029")
        .replace("11 Nov 2026", "11 November 2027")
        .replace("3 Jan 2027", "3 January 2028")
        .replace("MALAYSIAN AND INTERNATIONAL", "INTERNATIONAL")
    )
    (w,) = catalogue(row)["um-master-of-oral-science"].windows
    assert (w.intake, w.opens_at, w.closes_at) == (
        "October 2028",
        "2027-11-11",
        "2028-01-03",
    )
    assert w.applicant_categories == ["international-students"]


def test_um_clinical_medicine_needs_separate_entry_assessment_review():
    row = """<tr><td>POSTGRADUATE - FOR MALAYSIAN AND INTERNATIONAL</td>
    <td>Term I (June) Intake, Academic Session 2027</td><td>20 July 2026</td><td>31 Jan 2027</td>
    <td>Mode of Delivery: Conventional Faculty: Medicine - Master of Surgery
    Mode of Study: Full-Time Level of Study: Master Mode of Programme: * Clinical</td></tr>"""
    p = catalogue(
        row,
        FACULTY.replace("Oral Science", "Surgery"),
        ROOT.replace("DENTISTRY", "MEDICINE"),
    )["um-master-of-surgery"]
    assert not p.windows
    assert "June" in p.deadline_text and "assessment" in p.deadline_text


def test_um_does_not_discard_restrictions_after_a_named_course():
    row = DENTAL.replace(
        "Master of Community Oral Health*",
        "Master of Community Oral Health* - by invitation only",
    )
    courses = catalogue(row)
    assert not courses["um-master-of-community-oral-health"].windows
    assert len(courses["um-master-of-oral-science"].windows) == 1


def test_um_separate_named_channels_and_ambiguous_overlap():
    domestic = DENTAL.replace("MALAYSIAN AND INTERNATIONAL", "MALAYSIAN")
    foreign = DENTAL.replace("MALAYSIAN AND INTERNATIONAL", "INTERNATIONAL").replace(
        "3 Jan", "5 Jan"
    )
    rows = catalogue(domestic + foreign)["um-master-of-oral-science"].windows
    assert [(w.applicant_categories, w.closes_at) for w in rows] == [
        (["domestic-students"], "2027-01-03"),
        (["international-students"], "2027-01-05"),
    ]
    assert not catalogue(domestic + DENTAL)["um-master-of-oral-science"].windows


def test_um_distinct_master_of_arts_entries_retain_existing_identity():
    pages = {
        CATALOG_URL: '<a href="pg-creative">CREATIVE ARTS</a><a href="pg-arts">ARTS AND SOCIAL SCIENCES</a>',
        DEADLINES_URL: f"<table>{HEAD}{GENERAL}</table>",
        "https://study.um.edu.my/pg-creative": '<div class="course-card"><a href="master-of-arts-creative-arts">Master of Arts</a></div>',
        "https://study.um.edu.my/pg-arts": '<div class="course-card"><a href="master-of-arts">Master of Arts</a></div>',
    }
    cat = UMAdapter(minimum_expected_programmes=2).parse_catalog_from_fetcher(
        pages.__getitem__
    )
    assert {p.id: p.faculty for p in cat.programmes} == {
        "um-master-of-arts": "Creative Arts",
        "um-master-of-arts-arts-and-social-sciences": "Arts And Social Sciences",
    }


def test_um_only_explicitly_named_semester_two_programme_gets_later_year():
    row = DENTAL.replace("I (October)", "II (March)").replace("2027/2028", "2026/2027")
    p = catalogue(row)["um-master-of-oral-science"]
    assert p.windows[0].intake == "March 2027"
