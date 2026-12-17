from __future__ import annotations

import json

import pytest

from gradwindow.programme_adapters.tianjin import CATALOG_URL, TianjinAdapter

GUIDE = "https://sie.tju.edu.cn/en/xwxm/MASTERPROGRAMS/202609/t20260930_324731.html"
SHEET = (
    "https://sie.tju.edu.cn/en/xwxm/MASTERPROGRAMS/202609/W020261028571296136749.xlsx"
)
LISTING = """
<a href="./202510/t20251013_324447.html">Admission to Master Programs of Tianjin University 2026</a>
<a href="./202609/t20260930_324731.html">Admission to Master Programs of Tianjin University 2027</a>
"""
ARTICLE = """
<p>Tianjin University currently offers 3 master's programs with a duration of 2-3 years.
Most programs are taught in Chinese, while 1 programs are available in English.</p>
<a href="./W020261028571296136749.xlsx">Please click here for catalog of Master programs 202 7 .</a>
<a href="./W020261217356355542538.xlsx">Contacts of TJU Professors</a>
<p>Applicants must be non-Chinese citizens with a valid passport.</p>
<p>II. How to Apply</p>
<a href="https://tju.at0086.cn/StuApplication/NewIndex.aspx">tju.at0086.cn/student</a>
<p>Application Schedule: September 30 , 202 6 - May 31st, 202 7</p>
<p>Application Documents:</p>
<p>The application deadline is May 31st, 202 7.</p>
<p>Normally, registration is held in late August or early September.</p>
"""


def _pages() -> dict[str, str]:
    rows = [
        [
            "序号",
            "专业名称",
            "Majors",
            "所属学院",
            "School",
            "学制/Year",
            "学生类别",
            "Level",
            "授课语言中文",
            "Taught Language",
        ],
        [
            1,
            "生物医学工程（医）",
            "Biomedical Engineering",
            "医学院",
            "Medical School",
            "3Y",
            "硕士研究生",
            "Master's Degree",
            "中文",
            "Chinese",
        ],
        [
            2,
            "生物医学工程（工）",
            "Biomedical Engineering",
            "医学院",
            "Medical School",
            "3Y",
            "硕士研究生",
            "Master's Degree",
            "中文",
            "Chinese",
        ],
        [
            3,
            "人工智能",
            "Artificial Intelligence",
            "深圳国际学院",
            "Shenzhen International Institute of Tianjin University",
            "2Y",
            "硕士研究生",
            "Master's Degree",
            "英文",
            "English",
        ],
    ]
    payload = json.dumps({"worksheets": [{"name": "Master", "rows": rows}]})
    return {CATALOG_URL: LISTING, GUIDE: ARTICLE, SHEET: payload}


def test_tianjin_reads_the_current_master_workbook_and_shared_window() -> None:
    pages = _pages()
    catalog = TianjinAdapter(3, 3).parse_catalog_from_fetcher(pages.__getitem__)
    *majors, group = catalog.programmes
    assert len({p.id for p in majors}) == 3
    assert len({p.name for p in majors}) == 3
    assert all(p.source_url == SHEET and not p.windows for p in majors)
    assert majors[-1].name.endswith("(English)")
    assert group.id == TianjinAdapter.known_programme_window_scope_id
    (window,) = group.windows
    assert (window.opens_at, window.closes_at) == ("2026-09-30", "2027-05-31")
    assert window.source_url == GUIDE
    assert window.intake == "Autumn 2027"
    assert window.opens_at_basis == "official"


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("202 7 .", "202 6 ."),
        ("./W020261028571296136749", "https://example.org/W020261028571296136749"),
        ("May 31st, 202 7", "May 31st, 202 6"),
        ("Application Schedule:", "Scholarship Schedule:"),
        ("September 30", "September"),
        ("202 6 -", "202 5 -"),
        ("3 master's", "4 master's"),
        ("1 programs", "2 programs"),
    ],
)
def test_tianjin_rejects_an_unverified_guide(before: str, after: str) -> None:
    pages = _pages()
    pages[GUIDE] = ARTICLE.replace(before, after)
    with pytest.raises(ValueError, match="Tianjin"):
        TianjinAdapter(3, 3).parse_catalog_from_fetcher(pages.__getitem__)


@pytest.mark.parametrize(
    ("column", "value"),
    [(0, 4), (1, "生物医学工程（医）"), (4, ""), (7, "PhD"), (9, "English")],
)
def test_tianjin_rejects_damaged_rows(column: int, value: str | int) -> None:
    pages = _pages()
    payload = json.loads(pages[SHEET])
    payload["worksheets"][0]["rows"][2][column] = value
    pages[SHEET] = json.dumps(payload)
    with pytest.raises(ValueError, match="Tianjin"):
        TianjinAdapter(3, 3).parse_catalog_from_fetcher(pages.__getitem__)


def test_tianjin_rejects_a_short_catalogue_even_when_the_guide_matches() -> None:
    with pytest.raises(ValueError, match="Tianjin 2027 catalogue coverage"):
        TianjinAdapter().parse_catalog_from_fetcher(_pages().__getitem__)


def test_tianjin_rejects_an_ambiguous_latest_listing() -> None:
    pages = _pages()
    pages[CATALOG_URL] += LISTING.replace("324731", "324732")
    with pytest.raises(ValueError, match="Tianjin"):
        TianjinAdapter(3, 3).parse_catalog_from_fetcher(pages.__getitem__)
