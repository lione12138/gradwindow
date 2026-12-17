import pytest

from gradwindow.programme_adapters.nankai import CATALOG_PAGE_URL, NankaiAdapter

GUIDE = "https://ensie.nankai.edu.cn/info/1085/1358.htm"
WORKBOOK = "https://ensie.nankai.edu.cn/system/_content/download.jsp?wbfileid=15097851"
TITLE = "Nankai University Postgraduate Programs Overview 2027"
PAGES = {
    CATALOG_PAGE_URL: f'<a href="{GUIDE}">{TITLE}</a>',
    GUIDE: f"""
      <title>{TITLE}</title>
      <div class="v_news_content">
        Nankai University offers 163 master's programs.
        <a href="{WORKBOOK}">2027年南开大学国际硕士研究生招生专业目录.xlsx</a>
        III. Application Procedure
        <a href="https://nankai.at0086.cn/StuApplication/Login.aspx">Apply</a>
        Application Date: 20th October, 2026 – 31th May 2027
        Interview: details announced later.
        Scholarships. Application Date: November 2026 – February 2027
      </div>
    """,
    WORKBOOK: "请输入验证码下载附件",
}


@pytest.mark.parametrize(
    ("source", "before", "after"),
    [
        (CATALOG_PAGE_URL, "ensie.nankai.edu.cn", "example.com"),
        (GUIDE, TITLE, TITLE.replace("2027", "2026")),
        (GUIDE, "master's programs", "doctoral programs"),
        (GUIDE, "2027年", "2026年"),
        (GUIDE, "ensie.nankai.edu.cn", "example.com"),
        (GUIDE, "20th October", "October"),
        (GUIDE, "31th May 2027", "31th May 2026"),
        (GUIDE, "Application Procedure", "Scholarships"),
        (GUIDE, "Interview:", "Scholarships:"),
        (GUIDE, "nankai.at0086.cn", "example.com"),
        (WORKBOOK, "请输入验证码下载附件", "Service unavailable"),
        (WORKBOOK, "请输入验证码下载附件", '{"worksheets": []}'),
        (WORKBOOK, "请输入验证码下载附件", '{"worksheets": ["请输入验证码下载附件"]}'),
    ],
)
def test_nankai_rejects_unverified_sources_and_unreviewed_workbooks(
    source: str, before: str, after: str
) -> None:
    pages = {**PAGES, source: PAGES[source].replace(before, after)}
    with pytest.raises(ValueError, match="Nankai"):
        NankaiAdapter().parse_catalog_from_fetcher(pages.__getitem__)
