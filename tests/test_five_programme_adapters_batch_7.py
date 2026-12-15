from __future__ import annotations

import json

import pytest

from gradwindow.programme_adapters.khalifa import KhalifaAdapter
from gradwindow.programme_adapters.nanjing import NanjingAdapter
from gradwindow.programme_adapters.osaka import OsakaAdapter
from gradwindow.programme_adapters.tohoku import TohokuAdapter
from gradwindow.programme_adapters.tongji import CATALOG_URL as TONGJI_TIMELINE_URL
from gradwindow.programme_adapters.tongji import TongjiAdapter


def test_nanjing_requires_masters_evidence_from_official_detail_page() -> None:
    adapter = NanjingAdapter()
    adapter.minimum_expected_programmes = 1
    items = [
        {
            "title": "085404 Master's Program in Computer Technology",
            "url": "https://hwxy.nju.edu.cn/English/program-1.html",
        },
        {
            "title": "Doctoral-only listing",
            "url": "https://hwxy.nju.edu.cn/English/program-2.html",
        },
    ]
    index = f"<script>var dataList={json.dumps([{'infolist': items}])};</script>"
    programmes = adapter.parse_catalog(
        index,
        {
            items[0]["url"]: "<p>This is a two-year master's degree.</p>",
            items[1]["url"]: "<p>This is a doctoral degree.</p>",
        },
    ).programmes

    assert [item.name for item in programmes] == [
        "Master's Program in Computer Technology"
    ]


def test_osaka_expands_each_official_masters_degree_cell() -> None:
    adapter = OsakaAdapter()
    adapter.minimum_expected_programmes = 1
    catalog = adapter.parse_catalog(
        """<table><tr><th>Graduate School</th><th>Master's Degree</th></tr>
        <tr><td>Economics</td><td>Economics | Applied Economics |
        Business Administration</td></tr></table>"""
    )

    assert len(catalog.programmes) == 3
    assert all(
        item.faculty == "Graduate School of Economics" for item in catalog.programmes
    )


def test_tohoku_keeps_master_and_master_doctor_courses_only() -> None:
    adapter = TohokuAdapter()
    adapter.minimum_expected_programmes = 1
    programmes = adapter.parse_catalog(
        """<ul>
        <li><a href="/master"><h4>International Master Course</h4></a>
        Degree: Master</li>
        <li><a href="/both"><h4>Combined Course</h4></a>
        Degree: Master / Doctor</li>
        <li><a href="/doctor"><h4>Doctor Course</h4></a>
        Degree: Doctor</li></ul>"""
    ).programmes

    assert [item.name for item in programmes] == [
        "Combined Course",
        "International Master Course",
    ]


TONGJI_TIMELINE_HTML = """<h1>Application Information Updates</h1>
<p><strong>Spring 2027 (February/March) admission</strong></p>
<p>【Self-funded Pre-university Program】: Due by December 20, 2026</p>
<p><strong>Fall 202</strong><strong>7</strong><strong>(August/September) admission</strong></p>
<p><strong>【Bachelor's Degree Programs】</strong></p>
<p>Shanghai Municipal Government Scholarship / Self-funded:December10, 2026- March 31, 2027</p>
<p><strong>【Master's and Doctoral Program】</strong></p>
<p>Chinese Government Scholarship（High-Level Postgraduate Program）and self-funded:
October 25, 2026- December 20, 2026</p>
<p>Tongji University International Student Excellence Scholarship ,Shanghai Municipal
Government Scholarship and Self-funded: January 10, 2027-March 20, 2027</p>
<p><strong>Graduate Programs:</strong></p>"""


def test_tongji_parses_two_official_fall_2027_rounds_at_the_existing_scope() -> None:
    adapter = TongjiAdapter()
    catalog = adapter.parse_catalog(TONGJI_TIMELINE_HTML)

    (programme,) = catalog.programmes
    assert programme.id == "tongji-international-masters-admissions"
    assert adapter.catalogue_granularity == "admissions-route-level"
    assert catalog.application_opens_at == "2026-10-25"
    assert [(window.opens_at, window.closes_at) for window in programme.windows] == [
        ("2026-10-25", "2026-12-20"),
        ("2027-01-10", "2027-03-20"),
    ]
    assert "Tongji Excellence Scholarship" in programme.windows[1].round
    assert all(
        window.applicant_categories == ["international-students"]
        and window.intake == "Fall 2027"
        and window.source_url == TONGJI_TIMELINE_URL
        and window.opens_at_basis == "official"
        for window in programme.windows
    )


@pytest.mark.parametrize(
    ("old_text", "new_text", "message"),
    [
        (
            "【Master's and Doctoral Program】",
            "【Doctoral Programs】",
            "graduate timeline is missing",
        ),
        ("January 10, 2027", "January 2027", "lacks both official application rounds"),
        ("March 20, 2027", "March 20, 2028", "outside Fall 2027"),
        (
            "<p>Tongji University International Student Excellence Scholarship",
            "<p>【Bachelor's Degree Programs】</p>"
            "<p>Tongji University International Student Excellence Scholarship",
            "lacks both official application rounds",
        ),
    ],
)
def test_tongji_rejects_unverified_graduate_rounds(old_text, new_text, message) -> None:
    html = TONGJI_TIMELINE_HTML.replace(old_text, new_text)

    with pytest.raises(ValueError, match=message):
        TongjiAdapter().parse_catalog(html)


def test_khalifa_filters_doctorates_and_deduplicates_shared_masters() -> None:
    adapter = KhalifaAdapter()
    adapter.minimum_expected_programmes = 1
    programmes = adapter.parse_catalog(
        """<h3>College of Engineering</h3><ul>
        <li><a href="/msc-ece">Msc in Electrical and Computer Engineering</a></li>
        <li><a href="/phd-ece">PhD in Electrical Engineering</a></li></ul>
        <h3>College of Computing</h3><ul>
        <li><a href="/msc-ece">MSc in Electrical and Computer Engineering</a></li>
        <li><a href="/mph">Master of Public Health - NEW</a></li></ul>"""
    ).programmes

    assert {(item.name, item.degree_type) for item in programmes} == {
        ("MSc in Electrical and Computer Engineering", "MSc"),
        ("Master of Public Health", "MPH"),
    }
