from __future__ import annotations

import re
from datetime import date
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from .base import DiscoveredCatalog, DiscoveredProgramme, DiscoveredWindow, Fetcher

GUIDE_URL = "https://gra.hnu.edu.cn/info/1075/10621.htm"
CATALOG_URL = "https://gra.hnu.edu.cn/info/1075/10620.htm"
APPLICATION_URL = "https://yz.chsi.com.cn/"
_CATALOGUE_TITLE = "湖南大学2027年硕士研究生招生专业目录"
_ATTACHMENT = re.compile(
    r"https://gra\.hnu\.edu\.cn/system/_content/download\.jsp\?"
    r"urltype=news\.DownloadAttachUrl&owner=1327586600&wbfileid=\d+"
)
_PERIOD = re.compile(
    r"(?<!\w)(预报名|报名)时间[：:](20\d{2})年(\d{1,2})月(\d{1,2})日"
    r"至(\d{1,2})月(\d{1,2})日"
)


class HunanAdapter:
    university_id = "hunan-university"
    catalog_url = CATALOG_URL
    application_url = APPLICATION_URL
    intake = "Autumn 2027"
    application_opens_at_basis = "official"
    replace_pending_candidates = True
    window_watch_urls = (GUIDE_URL,)
    known_programme_window_scope_type = "programme-group"
    known_programme_window_scope_id = "hunan-national-master-admissions"

    def parse_catalog_from_fetcher(self, fetcher: Fetcher) -> DiscoveredCatalog:
        group = _admission_group(fetcher(GUIDE_URL))
        attachment = _catalogue_attachment(fetcher(CATALOG_URL))
        response = fetcher(attachment)
        # The old parser verified only the 2026 PDF. A readable 2027 PDF
        # needs a new layout review before it can replace the previous routes.
        if len(response) > 25_000 or not BeautifulSoup(response, "html.parser").find(
            "h1", string="请输入验证码下载附件"
        ):
            raise ValueError("Hunan's 2027 catalogue response needs fresh review")
        self.catalogue_status = "blocked"
        self.catalogue_granularity = "admissions-route-level"
        self.catalogue_limitation_reason = (
            "Hunan requires interactive verification to download the 2027 master's "
            "catalogue. Only the national registration periods were verified."
        )
        return DiscoveredCatalog(
            application_opens_at=group.windows[0].opens_at,
            programmes=[group],
            diagnostics={"catalogueDeferred": True},
        )


def _catalogue_attachment(html: str) -> str:
    page = BeautifulSoup(html, "html.parser")
    links = {
        urljoin(CATALOG_URL, str(link["href"]))
        for link in page.select("a[href]")
        if link.get_text(strip=True) == f"{_CATALOGUE_TITLE}.pdf"
    }
    if (
        not page.find("h3", string=_CATALOGUE_TITLE)
        or len(links) != 1
        or not _ATTACHMENT.fullmatch(url := links.pop())
    ):
        raise ValueError("Hunan needs one official 2027 master's catalogue PDF")
    return url


def _admission_group(html: str) -> DiscoveredProgramme:
    page = BeautifulSoup(html, "html.parser")
    body = page.select_one(".v_news_content")
    text = re.sub(r"\s+", "", body.get_text()) if body else ""
    section, end, _ = text.partition("（一）预报名、网上报名")[2].partition(
        "6.注意事项"
    )
    periods = _PERIOD.findall(section)
    if (
        not page.find("h3", string="湖南大学2027年硕士研究生招生章程")
        or not re.search(
            r"中国研究生招生信息网”（网址：https://yz\.chsi\.com\.cn/?，", text
        )
        or not end
        or [p[0] for p in periods] != ["预报名", "报名"]
    ):
        raise ValueError("Hunan guide, registration portal or exact periods changed")

    windows: list[DiscoveredWindow] = []
    for label, year, month, day, end_month, end_day in periods:
        opens = date(int(year), int(month), int(day)).isoformat()
        closes = date(int(year), int(end_month), int(end_day)).isoformat()
        if (
            year != "2026"
            or opens > closes
            or (windows and opens <= windows[-1].closes_at)
        ):
            raise ValueError("Hunan registration dates conflict with the 2027 cycle")
        windows.append(
            DiscoveredWindow(
                round=(
                    "National master's pre-registration"
                    if label == "预报名"
                    else "National master's formal registration"
                ),
                applicant_categories=["domestic-students"],
                opens_at=opens,
                closes_at=closes,
                intake=HunanAdapter.intake,
                source_url=GUIDE_URL,
                opens_at_basis="official",
            )
        )
    return DiscoveredProgramme(
        id=HunanAdapter.known_programme_window_scope_id,
        name="National master's admissions",
        degree_type="Master",
        faculty="Graduate School",
        department="Graduate Admissions Office",
        source_url=GUIDE_URL,
        application_url=APPLICATION_URL,
        windows=windows,
        deadline_text=(
            "Hunan University's 2027 master's guide publishes separate national "
            "exam pre-registration and formal registration periods."
        ),
        parse_status="parsed",
        retrieval_method="official-national-master-guide-html",
        evidence_quality="official-full-text",
    )
