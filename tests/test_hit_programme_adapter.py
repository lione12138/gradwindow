from __future__ import annotations

import json

import pytest

from gradwindow.programme_adapters.hit import HITAdapter

_CATALOG = """
  <a href="/catalogue.xlsx">2027master major list.xlsx</a>
  <a href="/doctoral.xlsx">2027 doctoral major list.xlsx</a>
  <p>Self-financed Application: November 1<sup>st</sup>, 2026 - May 31<sup>st</sup>, 2027</p>
  <p>HIT International Students Scholarship: November 1st, 2026 - April 20th, 2027</p>
  <p>Chinese Government Scholarship: November 1st, 2026 - February 20th, 2027</p>
  <p>Type A: Subject to the home country's dispatch authority.</p>
  <table><tr><td>Type B</td><td>February 20<sup>th</sup>, 2027</td></tr></table>
"""
_COMPARISON = """
  <p>自费项目：2026年11月1日-2027年5月31日。</p>
  <p>哈尔滨工业大学国际学生奖学金 <span>项目</span>：2026 年 11 月 1 日-2027 年 4 月 20 日。</p>
  <p>中国政府奖学金 <span>项目</span>：2026年11月1日-2027年2月15日。</p>
"""
_SOURCE_URL = "https://studyathit.hit.edu.cn/catalogue.xlsx"
_ROWS = [
    ["硕士研究生招生专业目录\nMaster's Degree Programs", None, None, None],
    ["序号\nNo.", "学院\nSchool", "一级学科名称\nMajor", "授课语言\nTeaching Language"],
    [
        1,
        "人文社科学部\nFaculty of Humanities and Social Science",
        "应用经济学\nApplied Economics",
        "中文&英文\nChinese/English",
    ],
    [None, None, "社会学\nSociology", "中文\nChinese"],
    [
        2,
        "经济与管理学院\nSchool of Management",
        "应用经济学\nApplied Economics",
        "中文&英文\nChinese/English",
    ],
    [None, None, "公共管理学\nPublic Administration", "中文&英文\nChinese/English"],
]


def _parse(page: str = _CATALOG, comparison: str = _COMPARISON, rows: list = _ROWS):
    pages = {
        HITAdapter.catalog_url: page,
        "https://cie.hit.edu.cn/18284/list.htm": comparison,
        _SOURCE_URL: json.dumps({"worksheets": [{"name": "硕士", "rows": rows}]}),
    }
    adapter = HITAdapter(minimum_expected_programmes=5, minimum_expected_majors=3)
    return adapter.parse_catalog_from_fetcher(pages.__getitem__)


def test_hit_preserves_language_routes_and_deduplicates_the_shared_periods() -> None:
    catalog = _parse()
    rows = [row for row in catalog.programmes if not row.windows]
    assert {row.id for row in rows} == {
        "hit-faculty-of-humanities-and-social-science-applied-economics-chinese",
        "hit-faculty-of-humanities-and-social-science-applied-economics-english",
        "hit-faculty-of-humanities-and-social-science-sociology-chinese",
        "hit-school-of-management-applied-economics-chinese",
        "hit-school-of-management-applied-economics-english",
        "hit-school-of-management-public-management-chinese",
        "hit-school-of-management-public-management-english",
    }
    assert {row.source_url for row in rows} == {_SOURCE_URL}
    assert {row.application_url for row in catalog.programmes} == {
        "https://apply.hit.edu.cn/"
    }
    [scope] = [row for row in catalog.programmes if row.windows]
    assert scope.id == "hit-international-master-programmes"
    assert (
        HITAdapter.known_programme_window_scope_id
        == "hit-international-master-admissions"
    )
    assert {
        (window.round, window.opens_at, window.closes_at) for window in scope.windows
    } == {
        ("Self-financed application", "2026-11-01", "2027-05-31"),
        ("HIT International Students Scholarship", "2026-11-01", "2027-04-20"),
    }
    assert {window.intake for window in scope.windows} == {"2027 intake"}
    assert {window.opens_at_basis for window in scope.windows} == {"official"}
    assert [warning["reason"] for warning in catalog.warnings] == [
        "application-period-source-conflict"
    ]
    assert catalog.warnings[0]["round"] == "Chinese Government Scholarship Type B"


def test_hit_emits_type_b_only_after_the_two_guides_agree() -> None:
    catalog = _parse(comparison=_COMPARISON.replace("2月15日", "2月20日"))
    [scope] = [row for row in catalog.programmes if row.windows]
    [window] = [window for window in scope.windows if window.round.endswith("Type B")]
    assert (window.opens_at, window.closes_at) == ("2026-11-01", "2027-02-20")
    assert window.applicant_categories == ["chinese-government-scholarship"]
    assert not catalog.warnings


def test_hit_leaves_previous_catalogue_years_periods_unassigned() -> None:
    catalog = _parse(page=_CATALOG.replace("2027master", "2028master"))
    assert {row.available_intakes[0] for row in catalog.programmes} == {"2028 intake"}
    assert all(not row.windows for row in catalog.programmes)


def test_hit_requires_the_explicit_type_b_date_in_the_funding_table() -> None:
    catalog = _parse(
        page=_CATALOG.replace("Type B", "Type A"),
        comparison=_COMPARISON.replace("2月15日", "2月20日"),
    )
    [scope] = [row for row in catalog.programmes if row.windows]
    assert len(scope.windows) == 2
    assert catalog.warnings[0]["reason"] == "type-b-deadline-not-confirmed"


def test_hit_rejects_a_doctoral_sheet_even_with_a_masters_link() -> None:
    with pytest.raises(ValueError, match="master's columns"):
        _parse(rows=[["Doctoral Degree Programs"], *_ROWS[1:]])


def test_hit_rejects_truncated_bilingual_workbook_before_attaching_group_windows() -> (
    None
):
    rows = [*_ROWS[:4], _ROWS[2]]
    with pytest.raises(ValueError, match="master's majors"):
        _parse(rows=rows)
