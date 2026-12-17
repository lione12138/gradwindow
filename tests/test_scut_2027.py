from __future__ import annotations

import pytest

from gradwindow.programme_adapters import scut

PLAN = "https://yz.scut.edu.cn/2026/1020/c30111a638153/page.htm"
REG = "https://yz.scut.edu.cn/2026/1008/c30111a636991/page.htm"
PDF = "https://yz.scut.edu.cn/_upload/article/files/3e/8a/b77f81504aed9a0e4c99014a6f71/e89c2239-c5ac-463d-b3fb-94b95fa53492.pdf"
PAGES = {
    scut.CATALOG_URL: f"""
        <a href="javascript:void(0)">华南理工大学2027年全国硕士研究生招生考试网报公告</a>
        <a href="{REG}">华南理工大学2027年全国硕士研究生招生考试网报公告</a>
        <a href="{PLAN}">关于公示华南理工大学2027年接收推荐免试（含强基转段）研究生名单及公布统考可用计划的通知</a>
        <a href="/2025/1008/c30111a123456/page.htm">华南理工大学2026年全国硕士研究生招生考试网报公告</a>
    """,
    PLAN: f"""
        <div class="wp_articlecontent">
        <a href="/_upload/article/files/unrelated.pdf">2027年免试名单</a>
        <a href="{PDF}">2027年硕士研究生招生统考可用计划公示</a></div>
    """,
    REG: """
        <title>华南理工大学2027年全国硕士研究生招生考试网报公告</title>
        <div class="wp_articlecontent">
        <p>预报名时间：2026年10月9日至10月12日，每日9:00-22:00。</p>
        <p>正式报名时间：2026年10月15日至10月24日，每日9:00-22:00。</p>
        <p>报名网站：“中国研究生招生信息网”（网址：https://yz.chsi.com.cn/）</p></div>
    """,
}
ROWS = [
    ["工商管理学院", "1258S1技术转移", "全日制", "14"],
    [None, "1258S1技术转移", "非全日制", "25"],
    ["计算机科学与工程学院", "085404计算机技术", "全日制", "16"],
    [None, "085404计算机技术", "非全日制", "28（含单考计划28）"],
    ["公共管理学院", "1204Z1应急管理", "全日制", "13（含单考计划12）"],
]


def _discover(pages, rows=ROWS):
    def plan(url, year):
        assert (url, year) == (PDF, 2027)
        return rows

    return scut.SCUTAdapter(3, 3, plan_fetcher=plan).parse_catalog_from_fetcher(
        pages.__getitem__
    )


def test_scut_unifies_codes_and_keeps_national_registration_rounds() -> None:
    catalog = _discover(PAGES)
    *programmes, group = catalog.programmes
    by_id = {p.id: p for p in programmes}
    assert {p.name for p in programmes} == {"技术转移", "应急管理", "计算机技术"}
    assert all(p.source_url == PDF and not p.windows for p in programmes)
    assert "非全日制" in by_id["scut-1258s1"].deadline_text
    assert "非全日制" not in by_id["scut-085404"].deadline_text
    assert group.id == scut.SCUTAdapter.known_programme_window_scope_id
    assert [(w.opens_at, w.closes_at) for w in group.windows] == [
        ("2026-10-09", "2026-10-12"),
        ("2026-10-15", "2026-10-24"),
    ]
    assert catalog.application_opens_at == "2026-10-09"
    assert all(
        w.source_url == REG
        and w.intake == "Autumn 2027"
        and w.applicant_categories == ["domestic-students"]
        and w.opens_at_basis == "official"
        for w in group.windows
    )


@pytest.mark.parametrize(
    ("url", "old", "new"),
    [
        (scut.CATALOG_URL, "2027年接收", "2026年接收"),
        (scut.CATALOG_URL, PLAN, "https://external.example/notice"),
        (PLAN, "2027年硕士", "2026年硕士"),
        (PLAN, PDF, "https://external.example/plan.pdf"),
        (REG, "10月9日", "10月初"),
        (REG, "10月15日", "10月11日"),
        (REG, "2026年10月", "2025年10月"),
        (REG, "2027年全国", "2026年全国"),
    ],
)
def test_scut_rejects_ambiguous_windows_and_sources(url, old, new) -> None:
    with pytest.raises(ValueError, match="SCUT"):
        _discover({**PAGES, url: PAGES[url].replace(old, new)})


@pytest.mark.parametrize(
    "rows",
    [
        ROWS[:-1],
        ROWS + [ROWS[-1]],
        ROWS + [["其他学院", "1258S1其他名称", "全日制", "2"]],
        ROWS + [["其他学院", "1258S1技术转移", "全日制", "2（含单考计划3）"]],
    ],
)
def test_scut_rejects_incomplete_or_inconsistent_plans(rows) -> None:
    with pytest.raises(ValueError, match="SCUT"):
        _discover(PAGES, rows)
