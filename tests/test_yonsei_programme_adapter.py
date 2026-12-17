from __future__ import annotations

import json

import pytest

from gradwindow.programme_adapters.yonsei import (
    APPLICATION_URL,
    GUIDE_INDEX_URL,
    MIRAE_GUIDE_URL,
    SCHEDULE_URL,
    SEOUL_GUIDE_URL,
    YonseiAdapter,
    _campus_for_table,
    _guide_period,
)

GUIDE_INDEX_HTML = f"""
<html><body>
  <a href="{APPLICATION_URL}">바로가기</a>
  <a href="{SEOUL_GUIDE_URL}">(Seoul Campus) Spring 2027 Guideline (English, PDF)</a>
  <a href="{MIRAE_GUIDE_URL}">(Mirae Campus) Spring 2027 Guideline (English, PDF)</a>
</body></html>
"""

SCHEDULE_HTML = """
<html><body><table>
  <tr><th>입학시기</th><th>전형별</th><th>원서접수</th></tr>
  <tr><td>2027년 전기</td><td>일반전형 (2027년 3월 신입학)</td>
      <td>2026. 10. 7.(수) 10:00 ~ 10. 14.(수) 17:00 마감</td></tr>
  <tr><td></td><td>외국인전형 (2027년 3월 신입학)</td>
      <td>2026. 10. 7.(수) 10:00 ~ 10. 14.(수) 17:00 마감</td></tr>
</table></body></html>
"""

SEOUL_PAYLOAD = json.dumps(
    {
        "guideYear": 2027,
        "applicationPeriod": ["2026-10-07", "2026-10-14"],
        "rows": [
            {
                "campus": "Sinchon Campus",
                "college": "College of Computing",
                "department": "Computer Science",
                "master": True,
            },
            {
                "campus": "Sinchon Campus",
                "college": "College of Engineering",
                "department": "Mechanical Engineering",
                "master": True,
            },
            {
                "campus": "Sinchon Campus",
                "college": "College of Engineering",
                "department": "Science and Technology Policy",
                "master": False,
            },
        ],
    }
)

MIRAE_PAYLOAD = json.dumps(
    {
        "guideYear": 2027,
        "applicationPeriod": ["2026-10-07", "2026-10-14"],
        "rows": [
            {
                "campus": "Mirae Campus",
                "college": "Software and Digital Healthcare Convergence",
                "department": "Computer Science",
                "master": True,
            },
            {
                "campus": "Mirae Campus",
                "college": "Nursing (Wonju)",
                "department": "Nursing",
                "master": True,
            },
        ],
    }
)


def _fetcher(url: str) -> str:
    pages = {
        GUIDE_INDEX_URL: GUIDE_INDEX_HTML,
        SCHEDULE_URL: SCHEDULE_HTML,
    }
    return pages[url]


def _pdf_fetcher(url: str) -> str:
    return {SEOUL_GUIDE_URL: SEOUL_PAYLOAD, MIRAE_GUIDE_URL: MIRAE_PAYLOAD}[url]


def _adapter(*, target_intake_year: int = 2027) -> YonseiAdapter:
    return YonseiAdapter(
        minimum_expected_programmes=4,
        target_intake_year=target_intake_year,
        pdf_payload_fetcher=_pdf_fetcher,
    )


def test_yonsei_adapter_discovers_only_master_eligible_programmes() -> None:
    catalog = _adapter().parse_catalog_from_fetcher(_fetcher)

    assert len(catalog.programmes) == 4
    assert len({item.id for item in catalog.programmes}) == 4
    assert not any("Technology Policy" in item.name for item in catalog.programmes)
    assert {item.faculty for item in catalog.programmes} >= {
        "Sinchon Campus | College of Computing",
        "Mirae Campus | Nursing (Wonju)",
    }


def test_yonsei_adapter_preserves_existing_seoul_computer_science_identity() -> None:
    catalog = _adapter().parse_catalog_from_fetcher(_fetcher)
    programme = next(
        item
        for item in catalog.programmes
        if item.id == "yonsei-computer-science-master"
    )

    assert programme.name == "Master's in Computer Science"
    assert programme.application_url == APPLICATION_URL
    assert programme.source_url == SEOUL_GUIDE_URL


def test_yonsei_adapter_keeps_same_named_mirae_programme_distinct() -> None:
    catalog = _adapter().parse_catalog_from_fetcher(_fetcher)
    computer_science = [
        item
        for item in catalog.programmes
        if item.name == "Master's in Computer Science"
    ]

    assert len(computer_science) == 2
    assert {item.id for item in computer_science} == {
        "yonsei-computer-science-master",
        "yonsei-mirae-campus-computer-science-master",
    }


def test_yonsei_adapter_parses_exact_spring_2027_international_window() -> None:
    catalog = _adapter().parse_catalog_from_fetcher(_fetcher)

    assert all(
        [
            (
                window.round,
                window.applicant_categories,
                window.opens_at,
                window.closes_at,
                window.intake,
                window.source_url,
            )
            for window in programme.windows
        ]
        == [
            (
                "International student track",
                ["international-students"],
                "2026-10-07",
                "2026-10-14",
                "Spring (March) 2027",
                SCHEDULE_URL,
            )
        ]
        for programme in catalog.programmes
    )


def test_yonsei_adapter_filters_stale_target_cycle() -> None:
    catalog = _adapter(target_intake_year=2028).parse_catalog_from_fetcher(_fetcher)

    assert all(programme.windows == [] for programme in catalog.programmes)
    assert all(
        programme.parse_status == "no-deadline" for programme in catalog.programmes
    )


def test_yonsei_adapter_rejects_a_truncated_catalogue() -> None:
    with pytest.raises(ValueError, match="only contained 4 master's programmes"):
        YonseiAdapter(
            minimum_expected_programmes=5,
            pdf_payload_fetcher=_pdf_fetcher,
        ).parse_catalog_from_fetcher(_fetcher)


def test_yonsei_requires_current_guides_for_both_campuses() -> None:
    assert (
        GUIDE_INDEX_URL
        == "https://graduate.yonsei.ac.kr/graduate/admission/forein_schedule.do"
    )
    assert APPLICATION_URL == "https://gradnet.co.kr/yonsei/"
    stale = GUIDE_INDEX_HTML.replace("m_f_guide_2027", "m_f_guide_2026")
    stale += GUIDE_INDEX_HTML.replace("_guide_2027", "_guide_2026")
    with pytest.raises(ValueError, match="both English campus guides"):
        _adapter().parse_catalog_from_fetcher(
            lambda url: stale if url == GUIDE_INDEX_URL else SCHEDULE_HTML
        )


@pytest.mark.parametrize(
    "bad",
    [
        MIRAE_PAYLOAD.replace("2027", "2026"),
        MIRAE_PAYLOAD.replace("2026-10-07", "2026-10-08"),
        MIRAE_PAYLOAD.replace("Mirae Campus", "International Campus"),
        MIRAE_PAYLOAD.replace('"master": true', '"master": false'),
    ],
)
def test_yonsei_rejects_mislabeled_or_empty_pdf(bad: str) -> None:
    with pytest.raises(ValueError, match="guide"):
        YonseiAdapter(
            minimum_expected_programmes=2,
            pdf_payload_fetcher=lambda u: (
                bad if u == MIRAE_GUIDE_URL else SEOUL_PAYLOAD
            ),
        ).parse_catalog_from_fetcher(_fetcher)


def test_yonsei_does_not_take_fall_dates_from_same_schedule() -> None:
    fall = SCHEDULE_HTML.replace("2027년 전기", "2027년 후기").replace("3월", "9월")
    mixed = SCHEDULE_HTML.split("외국인전형")[0] + "</td></tr></table>" + fall
    result = _adapter().parse_catalog_from_fetcher(
        lambda url: mixed if url == SCHEDULE_URL else GUIDE_INDEX_HTML
    )
    assert all(not item.windows for item in result.programmes)


def test_yonsei_pdf_switches_campus_between_tables_on_the_same_page() -> None:
    current = _campus_for_table("1. Sinchon Campus", "", mirae=False)
    assert _campus_for_table("", current, mirae=False) == "Sinchon Campus"
    assert (
        _campus_for_table("2. International Campus_Songdo", current, mirae=False)
        == "International Campus"
    )
    with pytest.raises(ValueError, match="campus"):
        _campus_for_table("1. Mirae Campus_Wonju", current, mirae=False)


def test_yonsei_reads_year_and_dates_from_mirae_pdf_not_just_filename() -> None:
    cover = "SSpprriinngg SSeemmeesstteerr ooff 22002277\n- Mirae(Wonju) Campus -"
    period = "October\x007,\x002026\x00(Wed)\n10:00\x00~\x00October\x0014,\x002026\x00\n(Wed)\x0017:00"
    tables = [[["Step", "Schedule", "Notice"], [None, period, None]]]
    assert _guide_period(cover, tables, 2027, True) == ["2026-10-07", "2026-10-14"]
    with pytest.raises(ValueError, match="guide cover"):
        _guide_period(cover, tables, 2026, True)
    with pytest.raises(ValueError, match="guide cover"):
        _guide_period(cover, tables, 2027, False)
    with pytest.raises(ValueError, match="guide application"):
        _guide_period(cover, [[tables[0][0], [None, "October 2026", None]]], 2027, True)


def test_yonsei_application_range_cannot_come_from_an_interview_column() -> None:
    schedule = """
    <table>
      <tr><th>입학시기</th><th>전형별</th><th>상세내역</th><th>원서접수</th><th>구술시험</th></tr>
      <tr><td rowspan="2">2027년 전기</td><td>일반전형</td><td></td><td></td><td></td></tr>
      <tr><td>외국인전형 (2027년 3월 신입학)</td><td></td>
          <td>TBA</td><td>2026. 11. 7.(수) 10:00 ~ 11. 14.(수) 17:00</td></tr>
    </table>
    """
    with pytest.raises(ValueError, match="exact date range"):
        _adapter().parse_catalog_from_fetcher(
            lambda url: schedule if url == SCHEDULE_URL else GUIDE_INDEX_HTML
        )


def test_yonsei_rejects_foreign_pdf_or_portal() -> None:
    for html in (
        GUIDE_INDEX_HTML.replace(
            "https://graduate.yonsei.ac.kr/", "https://example.com/"
        ),
        GUIDE_INDEX_HTML.replace(APPLICATION_URL, "https://example.com/"),
    ):
        with pytest.raises(ValueError, match="Yonsei"):
            _adapter().parse_catalog_from_fetcher({GUIDE_INDEX_URL: html}.__getitem__)
