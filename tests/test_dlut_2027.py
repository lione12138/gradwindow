from __future__ import annotations

import httpx
import pytest

from gradwindow.programme_adapters import dlut


def _guide(medium: str, file_id: str) -> str:
    return f"""
      <h2>2027 Master Programs ({medium}-taught)</h2>
      <p>Non-Chinese Citizen</p>
      <p>Enrollment and registration for 2027 will take place in early September.</p>
      <p>Ⅴ . Application Time</p>
      <p>Self-funded Application : November 1, 2026 – June 30, 2027 20:00 (Beijing Time)</p>
      <p>Scholarship Application : November 1, 2026 – February 15, 2027 (Beijing Time)</p>
      <p>Application system: http://iso.dlut.edu.cn</p>
      <a href="/system/_content/download.jsp?wbfileid=other">Master checklist.pdf</a>
      <a href="/system/_content/download.jsp?wbfileid={file_id}">
      1.【2027】DUT International Master Majors List ({medium}-Taught).pdf</a>
    """


def _pages() -> dict[str, str]:
    return {
        dlut.CHINESE_GUIDE_URL: _guide("Chinese", "cn"),
        dlut.ENGLISH_GUIDE_URL: _guide("English", "en"),
        dlut.GUIDE_URL: """
            <p>Master's and PhD students for the Chinese Government Scholarship
            -High Level Postgraduate Program and Chinese Government Scholarship
            - Silk-Road Program for the year 2027.</p>
            <p>Ⅱ . Application Time</p><p>From November 1, 2026 to February 15, 2027.</p>
            <p>Application website: http://iso.dlut.edu.cn</p>
        """,
        dlut.PRESIDENTIAL_GUIDE_URL: """
            <p>International Students Presidential Scholarship of Dalian University of Technology</p>
            <p>Ⅲ Application Time</p><p>Master Degree Students 、 Doctor Degree Students ：
            From November 1, 2026 to February 15, 2027</p>
            <p>Bachelor D egree Students : From November 1, 2026 to May 30 , 2027</p>
            <p>Submit the application on DUT website (http://iso.dlut.edu.cn/)</p>
            <p>Master: The directory of 2027 DUT International Student Master Programs</p>
        """,
    }


def _entries(urls: tuple[str, str]) -> dlut.CatalogueEntries:
    assert urls == (
        "https://sie.dlut.edu.cn/system/_content/download.jsp?wbfileid=cn",
        "https://sie.dlut.edu.cn/system/_content/download.jsp?wbfileid=en",
    )
    return (
        ("School of Mechanics", "Mechanics", "Chinese"),
        ("School of Mechanics", "Mechanics", "English"),
    )


def test_dlut_keeps_teaching_language_variants_and_csc_window() -> None:
    adapter = dlut.DLUTAdapter(
        minimum_expected_programmes=2,
        maximum_expected_programmes=2,
        catalogue_fetcher=_entries,
    )

    rows = adapter.parse_catalog_from_fetcher(_pages().__getitem__).programmes

    assert [row.name for row in rows if not row.windows] == [
        "Mechanics (Chinese-medium)",
        "Mechanics (English-medium)",
    ]
    assert all(row.application_url == "http://iso.dlut.edu.cn/" for row in rows)
    assert all("2026 international" not in row.deadline_text for row in rows)
    group = next(row for row in rows if row.windows)
    assert group.id == "dlut-international-master-admissions"
    assert len(group.windows) == 3
    windows = {window.source_url: window for window in group.windows}
    csc = windows[dlut.GUIDE_URL]
    assert csc.applicant_categories == ["chinese-government-scholarship"]
    assert csc.opens_at == "2026-11-01"
    assert csc.closes_at == "2027-02-15"
    assert windows[dlut.PRESIDENTIAL_GUIDE_URL].closes_at == "2027-02-15"
    assert windows[dlut.CHINESE_GUIDE_URL].closes_at == "2027-06-30"
    assert all(
        w.intake == "Autumn 2027" and w.opens_at_basis == "official"
        for w in group.windows
    )


@pytest.mark.parametrize(
    ("page", "old", "new"),
    [
        ("English", "June 30, 2027", "June 2027"),
        ("English", "June 30, 2027", "June 15, 2027"),
        ("English", "【2027】", "【2026】"),
        ("Chinese", "November 1, 2026", "July 1, 2027"),
        ("Chinese", "http://iso.dlut.edu.cn", "http://iso.dlut.edu.cn.invalid"),
        ("Chinese", "/system/", "https://other.example/system/"),
        ("CSC", "February 15, 2027", "February 2027"),
        ("CSC", "February 15, 2027", "February 16, 2027"),
        ("CSC", "for the year 2027", "for the year 2026"),
        ("Presidential", "Master Degree Students", "Bachelor Degree Students"),
    ],
)
def test_dlut_rejects_ambiguous_or_mismatched_guides(
    page: str, old: str, new: str
) -> None:
    pages = _pages()
    url = {
        "Chinese": dlut.CHINESE_GUIDE_URL,
        "English": dlut.ENGLISH_GUIDE_URL,
        "CSC": dlut.GUIDE_URL,
        "Presidential": dlut.PRESIDENTIAL_GUIDE_URL,
    }[page]
    pages[url] = pages[url].replace(old, new)
    adapter = dlut.DLUTAdapter(2, 2, catalogue_fetcher=_entries)
    with pytest.raises(ValueError):
        adapter.parse_catalog_from_fetcher(pages.__getitem__)


def test_dlut_captcha_defers_only_the_directory(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def verification(self, url):
        return httpx.Response(
            200,
            request=httpx.Request("GET", url),
            text="<html><title>附件下载</title>请输入验证码下载附件</html>",
        )

    monkeypatch.setattr(httpx.Client, "get", verification)
    adapter = dlut.DLUTAdapter(2, 2)
    result = adapter.parse_catalog_from_fetcher(_pages().__getitem__)
    assert result.diagnostics["catalogueDeferred"] is True
    assert adapter.catalogue_status == "blocked"
    assert [p.id for p in result.programmes] == ["dlut-international-master-admissions"]
    assert len(result.programmes[0].windows) == 3
    adapter.catalogue_fetcher = _entries
    recovered = adapter.parse_catalog_from_fetcher(_pages().__getitem__)
    assert len(recovered.programmes) == 3
    assert "catalogueDeferred" not in recovered.diagnostics
    assert adapter.catalogue_status == "ok"
    assert not adapter.catalogue_limitation_reason


def test_dlut_keeps_catalogue_guardrails(monkeypatch: pytest.MonkeyPatch) -> None:
    def error_page(self, url):
        return httpx.Response(
            200, request=httpx.Request("GET", url), text="<html>Server error</html>"
        )

    monkeypatch.setattr(httpx.Client, "get", error_page)
    with pytest.raises(ValueError, match="PDF"):
        dlut.DLUTAdapter().parse_catalog_from_fetcher(_pages().__getitem__)
    with pytest.raises(ValueError, match="78-82"):
        dlut.DLUTAdapter(catalogue_fetcher=_entries).parse_catalog_from_fetcher(
            _pages().__getitem__
        )
    with pytest.raises(ValueError, match="teaching language"):
        dlut.DLUTAdapter(
            1, 2, lambda urls: _entries(urls)[:1]
        ).parse_catalog_from_fetcher(_pages().__getitem__)
