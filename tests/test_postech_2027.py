from __future__ import annotations

import pytest
from bs4 import BeautifulSoup

from gradwindow.programme_adapters import postech as p

INTERNATIONAL = """
2027–28 international graduate admissions. Applicants to the Master's or MS-Ph.D.
Applicants and both of their parents must hold non-Korean citizenship.
<table aria-label="2027–28 application dates">
<thead><tr><th>Round</th><th>Application period</th><th>Result</th>
<th>Deadline for authenticated originals</th><th>Final admission</th><th>Entry term</th></tr></thead>
<tbody>
<tr><th>Round 1</th><td>Application period <time datetime="2027-02-23">Feb 23</time>
– <time datetime="2027-04-02T18:00:00+09:00">Apr 2, 2027 (18:00)</time></td>
<td>June 3</td><td><time datetime="2027-07-01">July 1</time></td><td>July 14</td>
<td>Entry term Fall 2027 or Spring 2028</td></tr>
<tr><th>Round 2</th><td>Application period <time datetime="2027-07-05">July 5</time>
– <time datetime="2027-09-10T18:00:00+09:00">Sep 10, 2027 (18:00)</time></td>
<td>Nov 18</td><td>December 16</td><td>Dec 29</td><td>Entry term Spring 2028</td></tr>
</tbody></table>
"""
DOMESTIC = """
2027-28학년도 내국인 전형 특차전형 2027년 8월 또는 2028년 2월 학사학위 6학기 이상
<a href="/apply/?school=general">원서접수</a>
<table aria-label="전형별 일정 표">
<thead><tr><th>전형</th><th>원서 접수</th><th>최종 결과 발표 예정</th><th>입학 학기</th></tr></thead>
<tbody>
<tr><th>특차전형</th><td>2026. 12. 17.(목) ~ 12. 28.(월)</td><td>2027. 1. 21.</td>
<td>2027학년도 2학기 또는 2028학년도 1학기</td></tr>
<tr><th>일반전형 1차</th><td>2027. 2. 23.(화) ~ 4. 2.(금)</td><td>2027. 6. 3.</td>
<td>2027학년도 2학기 또는 2028학년도 1학기</td></tr>
<tr><th>일반전형 2차</th><td>2027. 7. 5.(월) ~ 9. 10.(금)</td><td>2027. 11. 18.</td>
<td>2028학년도 1학기</td></tr></tbody></table>
"""


def soup(html):
    return BeautifulSoup(html, "html.parser")


def test_postech_splits_intakes_without_treating_originals_as_deadlines():
    windows = p._international_windows(soup(INTERNATIONAL))
    assert [(w.intake, w.opens_at, w.closes_at) for w in windows] == [
        ("Fall 2027", "2027-02-23", "2027-04-02"),
        ("Spring 2028", "2027-02-23", "2027-04-02"),
        ("Spring 2028", "2027-07-05", "2027-09-10"),
    ]
    assert all(w.applicant_categories == ["international-students"] for w in windows)


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("2027-02-23", "2026-02-23"),
        ("2027-04-02", "2027-07-01"),
        ("Application period", "Final admission"),
        ("Round 2", "Round 1"),
        ("Spring 2028", "Spring 2027"),
        ("non-Korean", "Korean"),
    ],
)
def test_postech_rejects_changed_schedule(old, new):
    with pytest.raises(ValueError):
        p._international_windows(soup(INTERNATIONAL.replace(old, new)))


def test_postech_domestic_special_round_does_not_leak_into_international():
    windows = p._domestic_windows(soup(DOMESTIC), "general")
    assert [(w.opens_at, w.closes_at) for w in windows[::2]] == [
        ("2026-12-17", "2026-12-28"),
        ("2027-02-23", "2027-04-02"),
        ("2027-07-05", "2027-09-10"),
    ]
    assert len(windows) == 5
    assert all(w.applicant_categories == ["domestic-students"] for w in windows)
    with pytest.raises(ValueError):
        p._domestic_windows(soup(DOMESTIC), "gift")
    with pytest.raises(ValueError):
        p._domestic_windows(soup(DOMESTIC.replace("12. 28.", "12. 13.")), "general")
    with pytest.raises(ValueError):
        p._domestic_windows(soup(DOMESTIC.replace("12. 28.", "12. 29.")), "general")


MATRIX = """
    2027-28학년도 모집요강
    <table aria-label="일반대학원 표"><tbody>
    <tr><th>수학과 · 컴퓨터공학과</th><td>석사 · 석박사통합 · 박사</td></tr>
    <tr><th>물리학과</th><td>석박사통합 · 박사</td></tr>
    </tbody></table>
    <table aria-label="융합대학원 표"><tbody><tr><th>의과학</th><td>석사</td></tr></tbody></table>"""
DIRECTORY = """
    <a href="#univer1"><img alt="수학과 로고"><p class="depart-title">Wrong</p></a>
    <a href="#graduate1"><img alt="수학과 로고"><p class="depart-title">Mathematics</p></a>
    <a href="#graduate9"><img alt="컴퓨터공학과 로고"><p class="depart-title">Computer Science &amp; Engineering</p></a>
    <a href="#graduate23"><img alt="의과학전공 로고"><p class="depart-title">Major in Medical Science and Engineering</p></a>"""


def test_postech_matches_korean_degree_rows_to_graduate_names_only():
    matrix, directory = soup(MATRIX), soup(DIRECTORY)
    assert [r.id for r in p._general_programmes(matrix, directory)] == [
        "postech-mathematics-ms",
        "postech-computer-science-and-engineering-ms",
        "postech-major-in-medical-science-and-engineering-ms",
    ]
    with pytest.raises(ValueError):
        p._general_programmes(matrix, soup(""))


def test_postech_separates_gift_and_general_applications():
    gift = """
    GIFT follows the same <a href="/eng/admission/guide/#application-dates">Round 1 and Round 2 schedule</a>
    as the General Graduate School.
    <a href="/admission-guides/international-gift-2027-28.pdf">Download</a>
    <table aria-label="GIFT departments"><tbody>
    <tr><th>Ferrous &amp; Eco Materials Technology (Steel)</th><td>Alloys</td><td>Master's · Integrated · Ph.D.</td></tr>
    <tr><th>Battery Engineering</th><td>Materials</td><td>Master's · Integrated · Ph.D.</td></tr>
    </tbody></table>"""
    korean = (
        DOMESTIC.replace("school=general", "school=gift")
        + """
    <table aria-label="모집 학과와 학위과정 표"><tbody>
    <tr><th>친환경소재학과 철강전공</th><td>석사 · 석박사통합</td><td>석사 · 석박사통합 · 박사</td></tr>
    <tr><th>배터리공학과</th><td>석사 · 석박사통합</td><td>석사 · 석박사통합 · 박사</td></tr>
    </tbody></table>"""
    )
    pages = {
        p.CATALOG_URL: MATRIX,
        p.DIRECTORY_URL: DIRECTORY,
        p.GUIDE_URL: INTERNATIONAL,
        p.DOMESTIC["general"]: DOMESTIC,
        p.DOMESTIC["gift"]: korean,
        p.GIFT_URL: gift,
        p.APPLICATION_URL: '<a href="https://www.studyinkorea.go.kr/">Study in Korea</a>',
    }
    adapter = p.POSTECHAdapter()
    with pytest.raises(ValueError, match="degree matrix"):
        adapter.parse_catalog_from_fetcher(pages.__getitem__)
    adapter.expected_general_programmes = 3
    rows = adapter.parse_catalog_from_fetcher(pages.__getitem__).programmes
    assert len(rows) == 8
    assert {row.id: len(row.windows) for row in rows if row.windows} == {
        "postech-graduate-general-admissions": 5,
        "postech-gift-domestic-admissions": 5,
        "postech-international-graduate-admissions": 3,
    }
    assert all(
        w.source_url == row.source_url and w.opens_at_basis == "official"
        for row in rows
        for w in row.windows
    )
    for bad in (
        gift.replace("Master's · ", ""),
        gift.replace("same", "different"),
        gift.replace("2027-28", "2026-27"),
    ):
        pages[p.GIFT_URL] = bad
        with pytest.raises(ValueError, match="GIFT"):
            adapter.parse_catalog_from_fetcher(pages.__getitem__)
