from __future__ import annotations

import pytest

from gradwindow.programme_adapters.sichuan import (
    CATALOG_URL,
    NOTICES_URL,
    SichuanAdapter,
)

_GUIDE_PATH = "/oso/article/details/7c5388ac-3600-4fc2-ae35-e802e6e09432"
_GUIDE_URL = "https://global.scu.edu.cn" + _GUIDE_PATH
_NOTICES = f"""
<a href="/oso/article/details/old">【Admission】2026 SCU Admission Guide 2025-11-03</a>
<a href="{_GUIDE_PATH}">【Admission】2027 SCU Admission  Guide 2026-11-02</a>
<a href="/oso/article/details/other">2028 SCU Scholarship Program</a>
"""
_GUIDE = """
<h1>【Admission】2027 SCU Admission Guide</h1>
<p>1. When to Apply</p>
<p>Undergraduate Program, Master’s Degree Program, Doctor’s Degree Program and Non-degree Program</p>
<p>Batch 1: November 01, 2026 to December 15, 2026</p>
<p>Batch 2: December 16, 2026 to February 28, 2027</p>
<p>Batch 3: March 01, 2027 to April 23, 2027</p>
<p>Batch 4: April 24, 2027 to May 30, 2027</p>
<p>2. How to Apply</p>
<p>Batch 1: September 1, 2026 to October 1, 2026</p>
"""
_TABLE = """
<table>
<tr><td>Serial Number</td><td>College</td><td></td><td>Major</td>
    <td>Medium of Instruction</td><td>Education System(year)</td></tr>
<tr><td rowspan="2">1</td><td>商学院 Business School</td><td>1</td>
    <td>会计学 Accounting</td><td>汉语 Chinese</td><td>3</td></tr>
<tr></tr>
<tr><td>商学院 Business School</td><td>2</td>
    <td>会计学 Accounting</td><td>英语 English</td><td>3</td></tr>
<tr><td>2</td><td>华西临床医学院 West China School of Clinical Medicine</td><td>3</td>
    <td>医学检验技术 Medical Laboratory Technology</td><td>汉语 Chinese</td><td>3 (专业学位)</td></tr>
<tr><td>华西临床医学院 West China School of Clinical Medicine</td><td>4</td>
    <td>医学检验技术学 Medical Laboratory Technology</td><td>汉语 Chinese</td><td>3 (学术学位)</td></tr>
</table>
"""


def _discover(table=_TABLE, guide=_GUIDE, notices=_NOTICES):
    pages = {CATALOG_URL: table, NOTICES_URL: notices, _GUIDE_URL: guide}
    return SichuanAdapter(minimum_expected_programmes=4).parse_catalog_from_fetcher(
        pages.__getitem__
    )


def test_sichuan_preserves_bilingual_and_degree_routes_and_scopes_the_four_batches():
    *routes, group = _discover().programmes
    assert len({r.id for r in routes}) == 4
    assert "sichuan-business-school-accounting-master" in {r.id for r in routes}
    assert {r.name for r in routes if r.faculty == "Business School"} == {
        "Accounting (Chinese-taught)",
        "Accounting (English-taught)",
    }
    assert any("Professional" in r.name for r in routes)
    assert any("Academic" in r.name for r in routes)
    assert all(not r.windows and r.source_url == CATALOG_URL for r in routes)
    assert group.id == "sichuan-international-graduate-admissions"
    assert [(w.opens_at, w.closes_at) for w in group.windows] == [
        ("2026-11-01", "2026-12-15"),
        ("2026-12-16", "2027-02-28"),
        ("2027-03-01", "2027-04-23"),
        ("2027-04-24", "2027-05-30"),
    ]
    assert all(
        w.intake == "Autumn 2027"
        and w.source_url == _GUIDE_URL
        and w.applicant_categories == ["international-students"]
        and w.opens_at_basis == "official"
        for w in group.windows
    )


def test_sichuan_preserves_official_native_names_when_english_labels_collide():
    table = _TABLE.replace("医学检验技术学", "城乡规划学").replace(
        "医学检验技术", "城乡规划"
    )
    table = table.replace("Medical Laboratory Technology", "Urban and Rural planning")
    table = table.replace(" (专业学位)", "").replace(" (学术学位)", "")
    *routes, _ = _discover(table=table).programmes
    assert len({r.id for r in routes}) == 4
    assert len({r.name for r in routes}) == 4


@pytest.mark.parametrize(
    "old,new",
    [
        ("2027 SCU", "2026 SCU"),
        ("Master’s Degree Program", "Language Program"),
        ("Batch 3:", "Batch 2:"),
        ("March 01, 2027", "March 2027"),
        ("May 30, 2027", "May 30, 2028"),
    ],
)
def test_sichuan_rejects_a_stale_or_partial_schedule(old, new):
    with pytest.raises(ValueError, match="Sichuan"):
        _discover(guide=_GUIDE.replace(old, new))


def test_sichuan_rejects_missing_catalogue_serial_numbers():
    with pytest.raises(ValueError, match="serial"):
        _discover(table=_TABLE.replace("<td>4</td>", "<td>5</td>"))


def test_sichuan_flags_disagreement_between_native_and_english_degree_labels():
    table = _TABLE.replace(
        "会计学 Accounting", "出版(专硕) Publishing ( Academic Master's degree )", 1
    )
    catalog = _discover(table=table)
    [warning] = catalog.warnings
    assert warning["reason"] == "conflicting-degree-labels"
    assert warning["serial"] == "1"
    assert "Publishing (Chinese-taught)" in {row.name for row in catalog.programmes}
