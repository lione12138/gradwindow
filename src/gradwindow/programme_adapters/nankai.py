from __future__ import annotations

import re
from datetime import datetime
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from .base import DiscoveredCatalog, DiscoveredProgramme, DiscoveredWindow, Fetcher
from .official_catalog import normalise

CATALOG_PAGE_URL = "https://ensie.nankai.edu.cn/DEGREE_PROGRAMS/mas.htm"
APPLICATION_URL = "https://nankai.at0086.cn/StuApplication/Login.aspx"

_TITLE = re.compile(r"Nankai University Postgraduate Programs Overview (20\d{2})\b")
_GUIDE_URL = re.compile(r"https://ensie\.nankai\.edu\.cn/info/1085/\d+\.htm")
_DATE = r"(\d{1,2})\s*(?:st|nd|rd|th)? ([A-Za-z]+)\s*[,，]?\s*(20\d{2})\b"
_PERIOD = re.compile(rf"Application Date\s*:\s*{_DATE}\s*[-–—]\s*{_DATE}", re.I)


class NankaiAdapter:
    university_id = "nankai-university"
    catalog_url = CATALOG_PAGE_URL
    application_url = APPLICATION_URL
    intake = "International master's intake"
    application_opens_at_basis = "official"
    replace_pending_candidates = True
    catalogue_granularity = "admissions-route-level"
    window_watch_urls = (CATALOG_PAGE_URL,)
    known_programme_window_scope_type = "programme-group"
    known_programme_window_scope_id = "nankai-international-master-admissions"

    def parse_catalog_from_fetcher(self, fetcher: Fetcher) -> DiscoveredCatalog:
        year, url = _latest_guide(fetcher(CATALOG_PAGE_URL))
        guide = BeautifulSoup(fetcher(url), "html.parser")
        title = normalise(guide.title.get_text(" ", strip=True)) if guide.title else ""
        match = _TITLE.match(title)
        body = guide.select_one(".v_news_content")
        if not match or int(match[1]) != year or not body:
            raise ValueError("Nankai admissions overview does not match its listing")
        text = normalise(body.get_text(" ", strip=True))
        if "master's programs" not in text or not body.find("a", href=APPLICATION_URL):
            raise ValueError("Nankai master's programme or application link missing")
        opens, closes = _application_window(text, year)
        workbooks = {
            urljoin(url, str(link["href"]))
            for link in body.select("a[href]")
            if link.get_text(strip=True)
            == f"{year}年南开大学国际硕士研究生招生专业目录.xlsx"
        }
        if len(workbooks) != 1:
            raise ValueError(f"Nankai needs one official {year} master's workbook")
        workbook = workbooks.pop()
        parts = urlsplit(workbook)
        if (
            parts.scheme != "https"
            or parts.netloc != "ensie.nankai.edu.cn"
            or parts.path != "/system/_content/download.jsp"
        ):
            raise ValueError("Unexpected Nankai catalogue attachment URL")
        payload = fetcher(workbook)
        if (
            len(payload) > 25_000
            or payload.lstrip().startswith("{")
            or "请输入验证码下载附件" not in payload
        ):
            raise ValueError(
                "Nankai catalogue response requires workbook layout review"
            )
        self.catalogue_status = "blocked"
        self.catalogue_limitation_reason = (
            f"Nankai requires interactive verification to download its {year} "
            "master's workbook. Only the shared application period was checked."
        )
        group = DiscoveredProgramme(
            id=self.known_programme_window_scope_id,
            name="International master's admissions",
            degree_type="Master",
            faculty="International Students Section",
            department="International Students Section",
            source_url=url,
            application_url=APPLICATION_URL,
            windows=[
                DiscoveredWindow(
                    round="International master's admissions",
                    applicant_categories=["international-students"],
                    opens_at=opens,
                    closes_at=closes,
                    intake=f"{year} intake",
                    source_url=url,
                    opens_at_basis="official",
                )
            ],
            deadline_text=(
                f"Nankai's {year} postgraduate overview specifies the international "
                "online application period. Scholarships have separate deadlines."
            ),
            parse_status="parsed",
            retrieval_method="official-postgraduate-guide-html",
            evidence_quality="official-full-text",
        )
        return DiscoveredCatalog(
            application_opens_at=opens,
            programmes=[group],
            diagnostics={"catalogueDeferred": True},
        )


def _latest_guide(html: str) -> tuple[int, str]:
    links: dict[int, set[str]] = {}
    for link in BeautifulSoup(html, "html.parser").select("a[href]"):
        match = _TITLE.match(normalise(link.get_text(" ", strip=True)))
        if match:
            url = urljoin(CATALOG_PAGE_URL, str(link["href"]))
            links.setdefault(int(match[1]), set()).add(url)
    if not links:
        raise ValueError("Nankai master's page has no postgraduate overview")
    year = max(links)
    if len(links[year]) != 1 or not _GUIDE_URL.fullmatch(url := links[year].pop()):
        raise ValueError(f"Nankai needs one official {year} postgraduate overview")
    return year, url


def _application_window(text: str, year: int) -> tuple[str, str]:
    procedure = text.partition("III. Application Procedure")[2]
    section, boundary, _ = procedure.partition("Interview:")
    # The article uses separate spans for the last digit of both years.
    matches = _PERIOD.findall(re.sub(r"(?<=\d)\s+(?=\d)", "", section))
    if not boundary or len(matches) != 1:
        raise ValueError("Nankai guide needs one exact online application period")
    parts = matches[0]
    opens, closes = (
        datetime.strptime(" ".join(values), "%d %B %Y").date()
        for values in (parts[:3], parts[3:])
    )
    if not year - 1 <= opens.year <= year or closes.year != year or opens > closes:
        raise ValueError("Nankai application dates conflict with the intake year")
    return opens.isoformat(), closes.isoformat()
