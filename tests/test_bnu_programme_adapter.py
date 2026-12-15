from __future__ import annotations

import json

import pytest

from gradwindow.programme_adapters.bnu import CATALOG_URL, GUIDE_URL, BNUAdapter

_XLSX = (
    "https://admission-is.bnu.edu.cn/docs/2026-11/cb561e76f6c2481ebfdc24764dbecee6.xlsx"
)
_TITLE = "2027 Majors Catalog of Master's Program for International Students"
_LANDING = f"""
<a href="/docs/old.xlsx">{_TITLE.replace("2027", "2026")}</a>
<a href="/docs/doctoral.xlsx">2027 Majors Catalog of Doctoral Programs</a>
<a href="{_XLSX.removeprefix("https://admission-is.bnu.edu.cn")}">{_TITLE}</a>
"""
_GUIDE = """
<h1>2027 BNU Master/Ph.D. Admission Brochure</h1>
<p>Housing reservations from July 3, 2026 to July 13, 2026.</p>
<p>III. Online Application Period</p>
<p>From November 15, 2026 to March 10, 2027</p>
<p>Applicants for Chinese Government Scholarships are required to submit
the online application by January 25, 2027.</p>
<p>IV. Application Fee</p>
"""
_ROWS = [
    ["2027年外国留学生硕士研究生招生专业目录\n" + _TITLE],
    [None, "School, Majors, and Research Direction", "Teaching Language"],
    [None, "004 Faculty of Education"],
    [None, "0401Z2 The Internet and Education"],
    [None, "01 Education", "中文"],
    [None, "0401Z2 The Internet and Education"],
    [None, "02 Education", "中文"],
    [None, "029 School of Arts & Communication"],
    [None, "130100 Arts Studies", "中文"],
    [None, "041 Belt and Road School"],
    [None, "125100 Business Administration"],
    [
        None,
        "01 No specific research fields",
        "英文",
        None,
        None,
        None,
        "Cultivated at the Zhuhai Campus",
    ],
]


def _parse(*, landing=_LANDING, guide=_GUIDE, rows=_ROWS):
    pages = {
        CATALOG_URL: landing,
        GUIDE_URL: guide,
        _XLSX: json.dumps({"worksheets": [{"name": "Sheet1", "rows": rows}]}),
    }
    return BNUAdapter(3, 3).parse_catalog_from_fetcher(pages.__getitem__)


def test_bnu_matches_the_current_workbook_and_records_two_online_deadlines_once():
    catalog = _parse()
    *majors, admissions = catalog.programmes
    assert {row.id for row in majors} == {
        "bnu-faculty-of-education-the-internet-and-education-master",
        "bnu-school-of-arts-and-communication-arts-studies-master",
        "bnu-belt-and-road-school-business-administration-master",
    }
    assert {row.source_url for row in majors} == {_XLSX}
    assert all(not row.windows for row in majors)
    arts = next(row for row in majors if row.name == "Arts Studies")
    assert "Chinese" in arts.deadline_text
    mba = next(row for row in majors if row.name == "Business Administration")
    assert "Zhuhai" in mba.deadline_text and "English" in mba.deadline_text
    assert admissions.id == BNUAdapter.known_programme_window_scope_id
    assert {window.source_url for window in admissions.windows} == {GUIDE_URL}
    assert {window.opens_at for window in admissions.windows} == {"2026-11-15"}
    assert {window.intake for window in admissions.windows} == {"2027 intake"}
    assert [(w.applicant_categories, w.closes_at) for w in admissions.windows] == [
        (["international-students"], "2027-03-10"),
        (["chinese-government-scholarship"], "2027-01-25"),
    ]


def test_bnu_requires_matching_master_catalogue_brochure_and_workbook_years():
    with pytest.raises(ValueError, match="catalogue link"):
        _parse(landing=_LANDING.replace("2027", "2026"))
    with pytest.raises(ValueError, match="workbook title"):
        _parse(rows=[[_TITLE.replace("2027", "2026")], *_ROWS[1:]])
    with pytest.raises(ValueError, match="catalogue link"):
        _parse(
            landing=_LANDING.replace(
                'href="/docs/2026-', 'href="https://fakebnu.edu.cn/docs/2026-'
            )
        )


def test_bnu_rejects_conflicting_or_out_of_cycle_submission_dates():
    with pytest.raises(ValueError, match="intake"):
        _parse(guide=_GUIDE.replace("March 10, 2027", "March 10, 2026"))
    with pytest.raises(ValueError, match="scholarship"):
        _parse(guide=_GUIDE.replace("January 25, 2027", "April 1, 2027"))
    with pytest.raises(ValueError, match="application period"):
        _parse(guide=_GUIDE.replace("November 15, 2026", "November 2026"))
