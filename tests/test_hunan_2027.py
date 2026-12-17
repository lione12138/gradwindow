import pytest

from gradwindow.programme_adapters.hunan import HunanAdapter

GUIDE = "https://gra.hnu.edu.cn/info/1075/10621.htm"
CATALOGUE = "https://gra.hnu.edu.cn/info/1075/10620.htm"
PATH = (
    "/system/_content/download.jsp?urltype=news.DownloadAttachUrl"
    "&owner=1327586600&wbfileid=18166055"
)
PDF = "https://gra.hnu.edu.cn" + PATH
TITLE = "湖南大学2027年硕士研究生招生专业目录"
PAGES = {
    GUIDE: """
        <h3>湖南大学2027年硕士研究生招生章程</h3>
        <div class="v_news_content">
          <p>登录“中国研究生招生信息网”（网址：https://yz.chsi.com.cn，以下简称“研招网”）</p>
          <p>（一）预报名、网上报名</p>
          <p>预报名时间：<span>2026</span> 年10月9日至10月12日，每日9:00-22:00；</p>
          <p>报名时间：2026年 10 月 15 日至 10 月 24 日，每日9:00-22:00。</p>
          <p>6.注意事项：</p>
        </div>
    """,
    CATALOGUE: f'<h3>{TITLE}</h3><li>附件【<a href="{PATH}">{TITLE}.pdf</a>】</li>',
    PDF: "<title>附件下载</title><h1>请输入验证码下载附件</h1>",
}


def test_hunan_defers_only_the_catalogue_and_checks_both_registration_rounds() -> None:
    adapter = HunanAdapter()
    catalog = adapter.parse_catalog_from_fetcher(PAGES.__getitem__)
    assert catalog.diagnostics["catalogueDeferred"] is True
    assert adapter.catalogue_status == "blocked"
    assert adapter.catalogue_granularity == "admissions-route-level"
    assert catalog.application_opens_at == "2026-10-09"
    (group,) = catalog.programmes
    assert group.id == "hunan-national-master-admissions"
    assert group.source_url == GUIDE
    assert group.application_url == "https://yz.chsi.com.cn/"
    assert [(w.round, w.opens_at, w.closes_at) for w in group.windows] == [
        ("National master's pre-registration", "2026-10-09", "2026-10-12"),
        ("National master's formal registration", "2026-10-15", "2026-10-24"),
    ]
    for window in group.windows:
        assert window.opens_at_basis == "official"
        assert window.applicant_categories == ["domestic-students"]
        assert window.intake == "Autumn 2027"
        assert window.source_url == GUIDE


def test_hunan_reads_the_period_from_the_registration_section() -> None:
    pages = dict(PAGES)
    pages[GUIDE] = pages[GUIDE].replace("24 日", "25 日") + (
        "<footer>报名时间：2025年10月16日至10月27日</footer>"
    )
    catalog = HunanAdapter().parse_catalog_from_fetcher(pages.__getitem__)
    assert catalog.programmes[0].windows[1].closes_at == "2026-10-25"


@pytest.mark.parametrize(
    ("source", "before", "after"),
    [
        (GUIDE, "2027", "2026"),
        (GUIDE, "yz.chsi.com.cn", "yz.chsi.com.cn.example.com"),
        (GUIDE, "预报名、网上报名", "推免报名"),
        (GUIDE, "预报名时间", "报名时间"),
        (GUIDE, "报名时间：2026年", "推免报名时间：2026年"),
        (GUIDE, "10月9日", "10月上旬"),
        (GUIDE, "2026年", "2025年"),
        (GUIDE, "15 日", "12 日"),
        (GUIDE, "15 日", "25 日"),
        (GUIDE, "24 日", "32 日"),
        (GUIDE, "6.注意事项", "报名时间：2026年10月16日至10月26日。6.注意事项"),
        (CATALOGUE, "2027", "2026"),
        (CATALOGUE, ".pdf", ".xls"),
        (CATALOGUE, PATH, "https://suda.edu.cn" + PATH),
        (CATALOGUE, PATH, "/untrusted.pdf"),
        (CATALOGUE, "18166055", "abc"),
        (CATALOGUE, "</li>", f'</li><a href="{PATH}1">{TITLE}.pdf</a>'),
        (PDF, PAGES[PDF], "Timed out"),
        (PDF, PAGES[PDF], "湖南大学2027年硕士研究生招生专业目录"),
        (PDF, PAGES[PDF], "<script>请输入验证码下载附件</script>"),
    ],
)
def test_hunan_rejects_unverified_dates_and_unreviewed_catalogues(
    source: str, before: str, after: str
) -> None:
    pages = {**PAGES, source: PAGES[source].replace(before, after)}
    with pytest.raises(ValueError):
        HunanAdapter().parse_catalog_from_fetcher(pages.__getitem__)
