from __future__ import annotations

import pytest

from gradwindow.programme_adapters.sjtu import APPLICATION_URL, CATALOG_URL, SJTUAdapter
from gradwindow.programme_adapters.sjtu_catalogue import CatalogueRow
from gradwindow.programme_windows import known_programme_window_candidates

_PDF_BASE = "https://global.sjtu.edu.cn/en/storage/global/web/en/page/2026/11/"
_CHINESE_PDF = _PDF_BASE + "34e4ac2d52cfe1310f9264eee4caa89a.pdf"
_ENGLISH_PDF = _PDF_BASE + "e5089f10e617b8423efcd1beb77d99ad.pdf"
_ENGLISH_CS_ID = "sjtu-computer-science-technology-master"
_GROUP_ID = "sjtu-international-graduate-programmes"

GUIDE = f"""
<h1>2027 SJTU International Graduate Admissions Guide</h1>
<h2>2. Online Application</h2>
<p>November 5, 2026: Applications open.</p>
<p>December 15, 2026: First-round application deadline for the Chinese Government
    Scholarship through the University.</p>
<p>February 15, 2027: Final application deadline for the Chinese Government
    Scholarship through the University.</p>
<p>March 31, 2027: Application deadline for the Shanghai Government Scholarship
    and SJTU Scholarships.</p>
<p>May 31, 2027: Application deadline for self-funded applicants.</p>
<p>Enrollment is scheduled for September 2027.</p>
<p>November 5, 2026: Applications open.</p>
<a href="{_CHINESE_PDF.removeprefix("https://global.sjtu.edu.cn")}">
  2027 Master's Programs in Chinese.pdf
</a>
<a href="{_ENGLISH_PDF}">2027 Master's Programs in English.pdf</a>
<a href="{_PDF_BASE}doctorate.pdf">2027 Doctoral Programs in English.pdf</a>
"""

_CIVIL_ENGINEERING = CatalogueRow(
    "010", "School of Ocean and Civil Engineering", "081400", "Civil Engineering"
)
_CS = CatalogueRow(
    "033", "School of Computer Science", "081200", "Computer Science and Technology"
)
_CHINESE = [
    _CIVIL_ENGINEERING,
    _CS,
    CatalogueRow(
        "120",
        "Antai College of Economics and Management",
        "1258S1",
        "Master of Technology Transfer",
    ),
]
_ENGLISH = [
    _CIVIL_ENGINEERING,
    _CS,
    CatalogueRow(
        "260",
        "SJTU Paris Elite Institute of Technology (Programs in French)",
        "085500",
        "Mechanical Engineering",
    ),
]


def _loader(
    url: str, *, expected_year: int, expected_language: str
) -> list[CatalogueRow]:
    assert expected_year in {2026, 2027, 2028}
    assert expected_language == {_CHINESE_PDF: "chinese", _ENGLISH_PDF: "english"}[url]
    return {_CHINESE_PDF: _CHINESE, _ENGLISH_PDF: _ENGLISH}[url]


def _adapter() -> SJTUAdapter:
    return SJTUAdapter(3, 3, catalogue_loader=_loader)


def _fetcher(url: str) -> str:
    assert url == CATALOG_URL
    return GUIDE


def test_sjtu_discovers_current_master_catalogues_and_preserves_ids() -> None:
    catalog = _adapter().parse_catalog_from_fetcher(_fetcher)
    programmes = {programme.id: programme for programme in catalog.programmes}
    assert len(programmes) == 6
    assert {p.source_url for p in programmes.values()} == {_CHINESE_PDF, _ENGLISH_PDF}
    assert all(p.application_url == APPLICATION_URL for p in programmes.values())
    assert programmes[_ENGLISH_CS_ID].faculty == "School of Computer Science"
    assert programmes[_ENGLISH_CS_ID].source_url == _ENGLISH_PDF
    assert "sjtu-master-of-technology-transfer-120-1258s1-chinese-master" in programmes
    assert programmes["sjtu-mechanical-engineering-260-085500-english-master"].name == (
        "Master in Mechanical Engineering (French-taught)"
    )


def test_sjtu_records_exact_dates_once_at_central_admissions_group_scope() -> None:
    adapter = _adapter()
    catalog = adapter.parse_catalog_from_fetcher(_fetcher)
    (anchor,) = [programme for programme in catalog.programmes if programme.windows]
    assert anchor.id == _ENGLISH_CS_ID
    observed = known_programme_window_candidates(
        adapter,
        anchor,
        {"applicationUrl": APPLICATION_URL},
        None,
        {},
        set(),
        "2026-12-11",
    )
    records = [candidate["record"] for candidate in observed]
    assert {r["scopeType"] for r in records} == {"programme-group"}
    assert {r["scopeId"] for r in records} == {_GROUP_ID}
    assert {r["sourceUrl"] for r in records} == {CATALOG_URL}
    assert {r["intake"] for r in records} == {"Fall 2027"}
    assert {r["opensAt"] for r in records} == {"2026-11-05"}
    assert [r["closesAt"] for r in records] == [
        "2026-12-15",
        "2027-02-15",
        "2027-03-31",
        "2027-05-31",
    ]
    assert all("Type B" in r["round"] for r in records[:2])
    assert {c["openingBasis"] for c in observed} == {"official"}


def test_sjtu_directs_business_applicants_to_their_own_admissions_instructions() -> (
    None
):
    def load(url: str, **kwargs) -> list[CatalogueRow]:
        rows = _loader(url, **kwargs)
        if url == _ENGLISH_PDF:
            return [
                *rows,
                CatalogueRow("380", "SAIF", "025100", "Master of Finance"),
                CatalogueRow(
                    "380", "SAIF", "125100", "Master of Business Administration"
                ),
            ]
        return [
            *rows,
            CatalogueRow(
                "120",
                "Antai",
                "125100",
                "Master of Business Administration",
                "CLGO Full-time",
            ),
            CatalogueRow(
                "380",
                "SAIF",
                "125100",
                "Master of Business Administration (EMBA)",
                "Part-time",
            ),
        ]

    catalog = SJTUAdapter(3, 3, catalogue_loader=load).parse_catalog_from_fetcher(
        _fetcher
    )
    routes = [row for row in catalog.programmes if row.faculty in {"SAIF", "Antai"}]
    assert {row.application_url for row in routes} == {
        "https://mba.sjtu.edu.cn/recruit/apply.html",
        "https://en.saif.sjtu.edu.cn/mf/admissions/application-process",
        "https://mba.saif.sjtu.edu.cn/mba/international/",
        "https://en.saif.sjtu.edu.cn/emba/admissions",
    }
    assert all(not row.windows for row in routes)
    assert "Chinese and English" in next(r.name for r in routes if r.faculty == "Antai")


def test_sjtu_stale_guide_keeps_catalogue_without_windows() -> None:
    old_guide = GUIDE.replace("2027", "2026")
    catalog = _adapter().parse_catalog_from_fetcher(lambda _: old_guide)
    assert len(catalog.programmes) == 6
    assert not any(p.windows for p in catalog.programmes)


def test_sjtu_moves_to_new_cycle_when_catalogues_and_guide_agree() -> None:
    next_guide = GUIDE.replace("2027", "2028").replace(", 2026:", ", 2027:")
    catalog = _adapter().parse_catalog_from_fetcher(lambda _: next_guide)
    (anchor,) = [programme for programme in catalog.programmes if programme.windows]
    assert {window.intake for window in anchor.windows} == {"Fall 2028"}
    assert {window.opens_at for window in anchor.windows} == {"2027-11-05"}


def test_sjtu_rejects_a_truncated_catalogue() -> None:
    with pytest.raises(ValueError, match="Chinese-taught catalogue only contained 3"):
        SJTUAdapter(4, 3, catalogue_loader=_loader).parse_catalog_from_fetcher(_fetcher)


def test_sjtu_rejects_conflicting_exact_opening_dates() -> None:
    guide = GUIDE + "<p>November 9, 2026: Applications open.</p>"
    with pytest.raises(ValueError, match="one exact date for Applications open"):
        _adapter().parse_catalog_from_fetcher(lambda _: guide)


def test_sjtu_does_not_load_a_foreign_catalogue_attachment() -> None:
    guide = GUIDE.replace(_ENGLISH_PDF, "https://notsjtu.edu.cn/masters.pdf")
    with pytest.raises(ValueError, match="one current master's catalogue per language"):
        _adapter().parse_catalog_from_fetcher(lambda _: guide)
