from __future__ import annotations

import re
from datetime import date, datetime

from bs4 import BeautifulSoup, Tag

from .base import DiscoveredCatalog, DiscoveredProgramme, DiscoveredWindow, Fetcher
from .official_catalog import normalise, slug

BASE = "https://adm-g.postech.ac.kr"
CATALOG_URL = BASE + "/departments/"
DIRECTORY_URL = "https://www.postech.ac.kr/eng/academics/department_info.do"
GUIDE_URL = BASE + "/eng/admission/guide/"
GIFT_URL = GUIDE_URL + "gift/"
APPLICATION_URL = BASE + "/eng/admission/how-to-apply/"
DOMESTIC = {
    "general": BASE + "/admission/gist/",
    "gift": BASE + "/admission/gist/material/",
}
# Existing IDs predate POSTECH's revised department names.
_IDS = {
    "신소재공학과": "material-engineering",
    "환경공학부": "environmental-science-and-engineering",
    "첨단원자력공학부": "advanced-nuclear-engineering",
    "시스템생명공학부": "interdisciplinary-bioscience-and-bioengineering",
}
_FALL = "Fall 2027"
_SPRING = "Spring 2028"
_MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


class POSTECHAdapter:
    university_id = "pohang-university-of-science-and-technology-postech"
    catalog_url = CATALOG_URL
    application_url = APPLICATION_URL
    intake = "2027-28"
    application_opens_at_basis = "official"
    replace_pending_candidates = True
    expected_general_programmes = 24
    window_watch_urls = (GUIDE_URL, GIFT_URL, *DOMESTIC.values())
    # Each window-bearing row has its own registered group ID.
    known_programme_window_scope_type = "programme-group"
    catalogue_limitation_reason = (
        "The domestic degree matrix does not establish international eligibility. "
        "The 2027–28 international general guide is pending. GIFT confirms two master's routes."
    )

    def parse_catalog_from_fetcher(self, fetcher: Fetcher) -> DiscoveredCatalog:
        def read(url: str) -> BeautifulSoup:
            return BeautifulSoup(fetcher(url), "html.parser")

        programmes = _general_programmes(read(CATALOG_URL), read(DIRECTORY_URL))
        if len(programmes) != self.expected_general_programmes:
            raise ValueError("POSTECH 2027 domestic master's degree matrix changed")
        domestic = {school: read(url) for school, url in DOMESTIC.items()}
        programmes.extend(_gift_programmes(read(GIFT_URL), domestic["gift"]))
        if len({p.id for p in programmes}) != self.expected_general_programmes + 2:
            raise ValueError("POSTECH duplicate or missing departments")
        for school, page in domestic.items():
            general = school == "general"
            programmes.append(
                _group(
                    "postech-graduate-general-admissions"
                    if general
                    else "postech-gift-domestic-admissions",
                    "General Graduate School domestic admissions"
                    if general
                    else "GIFT domestic admissions",
                    DOMESTIC[school],
                    BASE + "/apply/?school=" + school,
                    _domestic_windows(page, school),
                    "Domestic application schedule. The special round is restricted to current students "
                    "expecting a bachelor's degree in August 2027 or February 2028. Six semesters "
                    "are normally required, with exceptions for early graduation. Check department eligibility.",
                )
            )
        guide = read(GUIDE_URL)
        if not read(APPLICATION_URL).find("a", href="https://www.studyinkorea.go.kr/"):
            raise ValueError("POSTECH international application portal changed")
        programmes.append(
            _group(
                "postech-international-graduate-admissions",
                "International graduate admissions",
                GUIDE_URL,
                APPLICATION_URL,
                _international_windows(guide),
                "General Graduate School and GIFT share application dates, with separate applications. "
                "The applicant and both parents must hold non-Korean citizenship. "
                "Verify each department's degree options in the international guide.",
            )
        )
        return DiscoveredCatalog(application_opens_at=None, programmes=programmes)


def _text(tag: Tag) -> str:
    return normalise(tag.get_text(" ", strip=True))


def _rows(page: BeautifulSoup, label: str, columns: int) -> list[list[Tag]]:
    tables = page.find_all("table", attrs={"aria-label": label})
    if len(tables) != 1:
        raise ValueError(f"POSTECH expected one table for {label}")
    rows = [
        row.find_all(["th", "td"], recursive=False)
        for row in tables[0].select("tbody > tr")
    ]
    if not rows or any(len(row) != columns for row in rows):
        raise ValueError(f"POSTECH table changed: {label}")
    return rows


def _general_programmes(
    matrix: BeautifulSoup, directory: BeautifulSoup
) -> list[DiscoveredProgramme]:
    if "2027-28학년도 모집요강" not in _text(matrix):
        raise ValueError("POSTECH domestic catalogue cycle changed")
    # Match Korean department labels to POSTECH's own English graduate names,
    # not the undergraduate directory or the list of research laboratories.
    names = {}
    for link in directory.select('a[href^="#graduate"]'):
        title = link.select_one(".depart-title")
        logo = link.select_one("img[alt]")
        if title and logo:
            key = str(logo["alt"]).removesuffix(" 로고")
            if key in names:
                raise ValueError("POSTECH duplicate graduate name")
            names[key] = _text(title)
    programmes = []
    for label, suffix in (("일반대학원 표", ""), ("융합대학원 표", "전공")):
        for units, degrees in _rows(matrix, label, 2):
            # Integrated MS/PhD alone does not establish a standalone master's.
            if "석사" not in _text(degrees).split(" · "):
                continue
            for unit in _text(units).split(" · "):
                key = unit + suffix
                if not (name := names.get(key)):
                    raise ValueError(f"POSTECH graduate directory missing {key}")
                programmes.append(
                    DiscoveredProgramme(
                        id="postech-"
                        + _IDS.get(key, slug(name.replace("&", "and")))
                        + "-ms",
                        name=name,
                        degree_type="MS",
                        faculty=label.removesuffix(" 표"),
                        department=key,
                        source_url=CATALOG_URL,
                        application_url=BASE + "/apply/?school=general",
                        windows=[],
                        parse_status="no-deadline",
                        retrieval_method="official-degree-matrix",
                        evidence_quality="official-full-text",
                        deadline_text="Domestic 2027–28 master's degree matrix. See the domestic application group. "
                        "International availability must be verified separately."
                        + (
                            " Online master's for employed applicants."
                            if key == "경영과학전공"
                            else ""
                        ),
                    )
                )
    return programmes


def _gift_programmes(
    guide: BeautifulSoup, domestic: BeautifulSoup
) -> list[DiscoveredProgramme]:
    if (
        not guide.find("a", href="/eng/admission/guide/#application-dates")
        or not guide.find("a", href="/admission-guides/international-gift-2027-28.pdf")
        or "GIFT follows the same Round 1 and Round 2 schedule as the General Graduate School"
        not in _text(guide)
    ):
        raise ValueError("POSTECH GIFT international schedule needs review")
    departments = {
        "친환경소재학과 철강전공": "Ferrous & Eco Materials Technology (Steel)",
        "배터리공학과": "Battery Engineering",
    }
    rows = _rows(domestic, "모집 학과와 학위과정 표", 3)
    international = _rows(guide, "GIFT departments", 3)
    if (
        len(rows) != 2
        or {_text(row[0]) for row in rows} != set(departments)
        or any(
            "석사" not in _text(cell).split(" · ") for row in rows for cell in row[1:]
        )
        or len(international) != 2
        or {_text(row[0]) for row in international} != set(departments.values())
        or any("Master's" not in _text(row[2]) for row in international)
    ):
        raise ValueError("POSTECH GIFT degree options changed")
    return [
        DiscoveredProgramme(
            id=f"postech-gift-{slug(name)}-ms",
            name=name,
            degree_type="MS",
            faculty="GIFT",
            department="",
            source_url=GIFT_URL,
            application_url=APPLICATION_URL,
            windows=[],
            parse_status="no-deadline",
            retrieval_method="official-gift-degree-table",
            evidence_quality="official-full-text",
            deadline_text="GIFT accepts one department per application. "
            "Check the GIFT domestic or international group for the applicable schedule.",
        )
        for name in departments.values()
    ]


def _group(
    group_id: str,
    name: str,
    source: str,
    application: str,
    windows: list[DiscoveredWindow],
    note: str,
) -> DiscoveredProgramme:
    return DiscoveredProgramme(
        id=group_id,
        name=name,
        degree_type="Master",
        faculty="Graduate Admissions",
        department="",
        source_url=source,
        application_url=application,
        windows=windows,
        parse_status="parsed",
        retrieval_method="official-application-schedule",
        evidence_quality="official-full-text",
        deadline_text=note,
    )


def _append(
    windows: list[DiscoveredWindow],
    source: str,
    round_name: str,
    opens: date,
    closes: date,
    terms: str,
    expected: tuple[str, ...],
) -> None:
    if (
        opens >= closes
        or (windows and windows[-1].closes_at >= opens.isoformat())
        or terms != " or ".join(expected)
    ):
        raise ValueError("POSTECH invalid dates or entry terms")
    for term in expected:
        windows.append(
            DiscoveredWindow(
                round=round_name,
                opens_at=opens.isoformat(),
                closes_at=closes.isoformat(),
                intake=term,
                source_url=source,
                opens_at_basis="official",
                applicant_categories=[
                    "international-students"
                    if source == GUIDE_URL
                    else "domestic-students"
                ],
            )
        )


def _international_windows(page: BeautifulSoup) -> list[DiscoveredWindow]:
    text = _text(page)
    if not all(
        marker in text
        for marker in (
            "2027–28 international graduate admissions",
            "Applicants to the Master's",
            "Applicants and both of their parents must hold non-Korean citizenship",
        )
    ):
        raise ValueError("POSTECH international audience or cycle changed")
    rows = _rows(page, "2027–28 application dates", 6)
    windows = []
    if len(rows) != 2:
        raise ValueError("POSTECH international rounds changed")
    for n, row in enumerate(rows, 1):
        times = row[1].select("time[datetime]")
        if (
            _text(row[0]) != f"Round {n}"
            or not _text(row[1]).startswith("Application period ")
            or len(times) != 2
            or not _text(row[-1]).startswith("Entry term ")
        ):
            raise ValueError("POSTECH application columns changed")
        opens = date.fromisoformat(str(times[0]["datetime"]))
        end = datetime.fromisoformat(str(times[1]["datetime"]))
        closes = end.date()
        if (
            opens.year != 2027
            or closes.year != 2027
            or end.strftime("%z") != "+0900"
            or _text(times[0])
            not in {
                f"{_MONTHS[opens.month - 1]} {opens.day}",
                f"July {opens.day}" if opens.month == 7 else None,
            }
            or _text(times[1])
            != f"{_MONTHS[closes.month - 1]} {closes.day}, {closes.year} ({end:%H:%M})"
        ):
            raise ValueError("POSTECH application period conflicts with displayed text")
        _append(
            windows,
            GUIDE_URL,
            f"International round {n}",
            opens,
            closes,
            _text(row[-1]).removeprefix("Entry term "),
            (_FALL, _SPRING) if n == 1 else (_SPRING,),
        )
    return windows


def _domestic_windows(page: BeautifulSoup, school: str) -> list[DiscoveredWindow]:
    text = _text(page)
    if not page.find("a", href="/apply/?school=" + school) or not all(
        marker in text
        for marker in (
            "2027-28학년도 내국인 전형",
            "2027년 8월 또는 2028년 2월 학사학위",
            "6학기 이상",
        )
    ):
        raise ValueError("POSTECH domestic portal, cycle or eligibility changed")
    rows = _rows(page, "전형별 일정 표", 4)
    labels = ["특차전형", "일반전형 1차", "일반전형 2차"]
    if [_text(row[0]) for row in rows] != labels:
        raise ValueError("POSTECH domestic rounds changed")
    windows = []
    for n, (_, period, _, entry) in enumerate(rows):
        match = re.fullmatch(
            r"(\d{4})\. (\d+)\. (\d+)\.\(([월화수목금토일])\) ~ (\d+)\. (\d+)\.\(([월화수목금토일])\)",
            _text(period),
        )
        if not match or int(match[1]) != (2026 if n == 0 else 2027):
            raise ValueError("POSTECH domestic application year or period changed")
        year = int(match[1])
        opens = date(year, int(match[2]), int(match[3]))
        closes = date(year, int(match[5]), int(match[6]))
        weekdays = "월화수목금토일"
        if (
            weekdays[opens.weekday()] != match[4]
            or weekdays[closes.weekday()] != match[7]
        ):
            raise ValueError("POSTECH domestic dates conflict with printed weekdays")
        terms = (
            _text(entry)
            .replace("2027학년도 2학기", _FALL)
            .replace("2028학년도 1학기", _SPRING)
            .replace(" 또는 ", " or ")
        )
        _append(
            windows,
            DOMESTIC[school],
            "Special round (eligible prospective graduates)"
            if n == 0
            else f"General round {n}",
            opens,
            closes,
            terms,
            (_FALL, _SPRING) if n < 2 else (_SPRING,),
        )
    return windows
