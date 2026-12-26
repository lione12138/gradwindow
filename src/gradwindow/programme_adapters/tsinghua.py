from __future__ import annotations

import html
import json
import re
from collections.abc import Callable
from datetime import date
from urllib.parse import parse_qs, urlencode, urljoin, urlparse

from bs4 import BeautifulSoup

from .base import (
    BaseProgrammeAdapter,
    DiscoveredCatalog,
    DiscoveredProgramme,
    DiscoveredWindow,
)

UNIVERSITY_ID = "tsinghua-university"
CATALOG_URL = "https://yz.tsinghua.edu.cn/en/Programs/Master_s_Degrees.htm"
QUERY_ENDPOINT = "https://yzbm.tsinghua.edu.cn/publish/s05/s0503/querydetail"
APPLICATION_URL = "https://yzbm.tsinghua.edu.cn/intlLogin"
ADVANCED_COMPUTING_ID = "tsinghua-advanced-computing-master"
ADVANCED_COMPUTING_SOURCE_URL = "https://ac.cs.tsinghua.edu.cn/application.html"

_FULL_RANGE = re.compile(
    r"(?P<sy>20\d{2})\s*年\s*(?P<sm>\d{1,2})\s*月\s*"
    r"(?P<sd>\d{1,2})\s*日(?:\s*\d{1,2}(?::\d{2})?)?\s*"
    r"(?:至|—|–|一|-)+\s*(?P<ey>20\d{2})\s*年\s*"
    r"(?P<em>\d{1,2})\s*月\s*(?P<ed>\d{1,2})\s*日"
)
_NOW_DEADLINE = re.compile(
    r"(?:即日起|现在)\s*(?:至|—|–|一|-)+\s*(?P<y>20\d{2})\s*年\s*"
    r"(?P<m>\d{1,2})\s*月\s*(?P<d>\d{1,2})\s*日"
)
_SHORT_RANGE = re.compile(
    r"第(?P<number>[一二三四五六七八九])批次[：:]\s*"
    r"(?P<sy>20\d{2})年(?P<sm>\d{1,2})月(?P<sd>\d{1,2})日\s*\d{1,2}:\d{2}"
    r"\s*至\s*(?P<em>\d{1,2})月(?P<ed>\d{1,2})日"
)
_FINAL_DEADLINE = re.compile(r"20\d{2}-\d{2}-\d{2}")


class TsinghuaAdapter(BaseProgrammeAdapter):
    university_id = UNIVERSITY_ID
    catalog_url = CATALOG_URL
    application_url = APPLICATION_URL
    intake = "Latest published international intake"
    application_opens_at_basis = "missing"
    replace_pending_candidates = True

    def __init__(
        self,
        minimum_expected_programmes: int = 200,
        minimum_expected_schools: int = 30,
    ) -> None:
        self.minimum_expected_programmes = minimum_expected_programmes
        self.minimum_expected_schools = minimum_expected_schools

    def parse_catalog_from_fetcher(
        self,
        fetcher: Callable[[str], str],
    ) -> DiscoveredCatalog:
        catalog_year, catalog_id, detail_url = _latest_catalog(
            fetcher(self.catalog_url)
        )
        school_codes = _school_codes(fetcher(detail_url))
        if len(school_codes) < self.minimum_expected_schools:
            raise ValueError(
                "Tsinghua official master's catalogue only listed "
                f"{len(school_codes)} schools/departments; expected at least "
                f"{self.minimum_expected_schools}"
            )

        programmes = []
        active_schools = None
        populated_schools = set()
        for school_code in school_codes:
            if active_schools is not None and school_code not in active_schools:
                continue
            source_url = catalog_query_url(catalog_id, school_code)
            payload = _catalog_payload(fetcher(source_url))
            if str(payload.get("zsnd")) != str(catalog_year):
                raise ValueError(
                    "Tsinghua catalogue query returned an unexpected intake year"
                )
            if payload.get("yxsdm", school_code) != school_code:
                raise ValueError(
                    "Tsinghua catalogue query returned an unexpected school code"
                )
            if "yxsxxs" in payload:
                indexed = {str(item["zsyxsdm"]) for item in payload["yxsxxs"]}
                if (
                    not indexed.issubset(school_codes)
                    or len(indexed) < self.minimum_expected_schools
                    or (active_schools is not None and active_schools != indexed)
                ):
                    raise ValueError(
                        "Tsinghua catalogue query returned an inconsistent active-school index"
                    )
                active_schools = indexed
            schools = payload.get("zsmlYxs") or []
            if any(school.get("zsyxsdm") != school_code for school in schools) or (
                active_schools is not None
                and school_code in active_schools
                and not schools
            ):
                raise ValueError(
                    f"Tsinghua catalogue returned incomplete data for school {school_code}"
                )
            for school in schools:
                school_programmes = _school_programmes(
                    school,
                    catalog_year=catalog_year,
                    detail_url=source_url,
                )
                if school_programmes:
                    populated_schools.add(school_code)
                programmes.extend(school_programmes)

        if active_schools is not None and populated_schools != active_schools:
            raise ValueError(
                "Tsinghua programme results did not cover the active-school index"
            )

        programmes_by_id = {programme.id: programme for programme in programmes}
        programmes = sorted(programmes_by_id.values(), key=lambda item: item.name)
        if len(programmes) < self.minimum_expected_programmes:
            raise ValueError(
                "Tsinghua official international master's catalogue only contained "
                f"{len(programmes)} unique programmes; expected at least "
                f"{self.minimum_expected_programmes}"
            )
        return DiscoveredCatalog(
            application_opens_at=None,
            programmes=programmes,
            diagnostics={
                "catalogueYear": catalog_year,
                "activeCatalogueSchools": len(active_schools)
                if active_schools is not None
                else None,
            },
        )


def catalog_query_url(catalog_id: str, school_code: str) -> str:
    params = {
        "gjz": "",
        "xxbm": catalog_id,
        "zslx": "1",
        "zsyx": "",
        "xxfs": "",
        "hysp": "",
        "yysp": "",
        "sfkfzs": "",
        "sfqywxm": "",
        "sflslpxm": "",
        "sfzsbkzb": "",
        "yxsdm": school_code,
        "showUsage": "false",
    }
    return f"{QUERY_ENDPOINT}?{urlencode(params)}"


def catalog_query_identity(url: str) -> tuple[str, str] | None:
    if not url.startswith(QUERY_ENDPOINT + "?"):
        return None
    params = parse_qs(urlparse(url).query)
    catalog = params.get("xxbm", [""])[0]
    school = params.get("yxsdm", [""])[0]
    if (
        re.fullmatch(r"[a-zA-Z0-9-]+", catalog)
        and re.fullmatch(r"[0-9]{3}", school)
        and url == catalog_query_url(catalog, school)
    ):
        return catalog, school
    return None


def reviewed_cutoff(record: dict) -> str | None:
    """Only use a reviewed, single-round quotation for this international track."""
    identity = catalog_query_identity(record.get("sourceUrl", ""))
    pid = record.get("scopeId", "")
    day = date.fromisoformat(record["closesAt"])
    opening = date.fromisoformat(record["opensAt"])
    if (
        not identity
        or record.get("scopeType") != "programme"
        or record.get("intake") != f"Autumn {day.year}"
        or record.get("applicantCategories") != ["international-students"]
        or not (
            pid.startswith(f"tsinghua-{identity[1]}-")
            or (pid == ADVANCED_COMPUTING_ID and identity[1] == "024")
        )
    ):
        return None
    labels = (
        {"Second application round": "二"}
        if pid == ADVANCED_COMPUTING_ID
        else {"Round 2": "二", "Round 3": "三"}
    )
    number = labels.get(record.get("round"))
    prefix = f"{pid} | "
    evidence = record.get("evidence") or ""
    if not number or not evidence.startswith(prefix):
        return None
    quote = evidence[len(prefix) :]

    def local_date(value: date) -> str:
        return rf"{value.year}\s*年\s*0?{value.month}\s*月\s*0?{value.day}\s*日"

    time = r"(?:[01]?\d|2[0-3]):[0-5]\d"
    match = re.fullmatch(
        rf"第{number}批次[：:]\s*{local_date(opening)}\s*{time}\s*"
        rf"[至—–一-]\s*{local_date(day)}\s*({time})\s*[（(]北京时间[）)]",
        quote,
    )
    if match:
        return match[1].zfill(5) + "+08:00"
    # Where the Chinese closing year is abbreviated, use the full English round.
    ordinal = "2nd" if number == "二" else "3rd"
    english = re.fullmatch(
        rf"{ordinal} Round: (?:[1-9]|1[0-2]):[0-5]\d [AP]M {opening:%B} {opening.day}, {opening.year}-"
        rf"([1-9]|1[0-2]):([0-5]\d) ([AP]M) {day:%B} {day.day}, {day.year}\s*\(Beijing Time\)",
        quote,
    )
    if english:
        hour = int(english[1]) % 12 + (12 if english[3] == "PM" else 0)
        return f"{hour:02d}:{english[2]}+08:00"
    if number == "二":
        combined = re.fullmatch(
            rf"报名截止时间Application Deadline:{day} ({time}):00\(北京时间\) \| 第二轮:{local_date(opening)}-{local_date(day)}",
            quote,
        )
        if combined:
            return combined[1].zfill(5) + "+08:00"
    return None


def _latest_catalog(landing_html: str) -> tuple[int, str, str]:
    soup = BeautifulSoup(landing_html, "html.parser")
    candidates = []
    for link in soup.select("a[href]"):
        label = _normalise(link.get_text(" ", strip=True))
        if "master" not in label.lower() or "catalog" not in label.lower():
            continue
        match = re.search(r"\b(20\d{2})\b", label)
        if match is None:
            continue
        detail_url = urljoin(CATALOG_URL, link["href"])
        path_parts = urlparse(detail_url).path.rstrip("/").split("/")
        if len(path_parts) < 2 or path_parts[-2] == "detail":
            continue
        candidates.append((int(match.group(1)), path_parts[-2], detail_url))
    if not candidates:
        raise ValueError("Tsinghua master's catalogue landing page had no catalogues")
    return max(candidates, key=lambda item: item[0])


def _school_codes(detail_html: str) -> list[str]:
    soup = BeautifulSoup(detail_html, "html.parser")
    return list(
        dict.fromkeys(
            code
            for item in soup.select("#zsyx li[data-value]")
            if (code := _normalise(item.get("data-value")))
        )
    )


def _catalog_payload(value: str) -> dict:
    try:
        payload = json.loads(value)
    except json.JSONDecodeError as exc:
        raise ValueError("Tsinghua catalogue endpoint did not return JSON") from exc
    data = payload.get("datas") if isinstance(payload, dict) else None
    if not isinstance(data, dict) or payload.get("code") != 200:
        raise ValueError("Tsinghua catalogue endpoint returned an invalid payload")
    return data


def _programme_id(school: str, major: str, field: dict) -> str:
    if "advanced computing" in _programme_name(field).lower():
        return ADVANCED_COMPUTING_ID
    return f"tsinghua-{school}-{major}-{_normalise(field.get('yjfxdm'))}-master"


def monitored_schedules(
    body: str, identity: tuple[str, str], records: list[dict]
) -> tuple[str, dict]:
    """Ignore the directory navigation and keep each track's own evidence."""
    catalog, school = identity
    data = _catalog_payload(body)
    year = str(data.get("zsnd"))
    schools = data.get("zsmlYxs")
    if (
        data.get("xxbm") != catalog
        or data.get("yxsdm") != school
        or data.get("zslx") != "1"
        or not re.fullmatch(r"20\d\d", year)
        or not isinstance(schools, list)
        or len(schools) != 1
        or not isinstance(schools[0], dict)
        or schools[0].get("zsyxsdm") != school
    ):
        raise ValueError("Unexpected Tsinghua master's catalogue or school")
    tracks = {}
    majors = schools[0].get("exportZsmlYxZys")
    if not isinstance(majors, list) or not majors:
        raise ValueError("Empty Tsinghua school")
    for major in majors:
        fields = major.get("exportZsmlYxZyYjfxs") if isinstance(major, dict) else None
        if not isinstance(fields, list) or not fields or not major.get("zszydm"):
            raise ValueError("Invalid Tsinghua major")
        for field in fields:
            if not isinstance(field, dict) or not field.get("yjfxdm"):
                raise ValueError("Invalid Tsinghua track")
            pid = _programme_id(school, _normalise(major.get("zszydm")), field)
            name = _normalise(field.get("yjfxywmc"))
            if not name or pid in tracks:
                raise ValueError("Missing name or duplicate Tsinghua track")
            tracks[pid] = (name, field)
    contexts = {}
    for r in records:
        pid = r["scopeId"]
        if pid not in tracks or r.get("intake") != f"Autumn {year}":
            raise ValueError(f"Tsinghua track or intake no longer present: {pid}")
        name, field = tracks[pid]
        schedule = _normalise(field.get("bmsjms"))
        if not schedule:
            raise ValueError(f"No Tsinghua schedule for {pid}")
        # Never substitute an identical date from another track or round.
        if any(
            (w.round, w.opens_at, w.closes_at)
            == (r["round"], r["opensAt"], r["closesAt"])
            for w in _windows(
                field,
                int(year),
                r["sourceUrl"],
                advanced_computing=pid == ADVANCED_COMPUTING_ID,
            )
        ):
            excerpt = f"{pid} | {name} | {schedule}"
            contexts[r["id"]] = dict(
                excerpt=excerpt,
                contentSelector=f"datas.zsmlYxs/{pid}/bmsjms",
                matchedText=excerpt,
                matchedTextBefore="",
                matchedTextAfter="",
            )
    lines = [year, school]
    for pid, (name, field) in sorted(tracks.items()):
        lines.append(
            " | ".join(
                [
                    pid,
                    name,
                    *(
                        _normalise(field.get(key))
                        for key in (
                            "xxfsywmc",
                            "bmsjms",
                            "bmjssjyw",
                            "bmjssjzw",
                            "yjfxbz",
                            "yjfxywbz",
                            "zwhyyq",
                            "ywhyyq",
                            "zwyyyq",
                            "ywyyyq",
                        )
                    ),
                ]
            )
        )
    return html.escape("\n".join(lines)), contexts


def _school_programmes(
    school: dict,
    *,
    catalog_year: int,
    detail_url: str,
) -> list[DiscoveredProgramme]:
    school_code = _normalise(school.get("zsyxsdm"))
    school_name = _normalise(school.get("zsyxsywmc"))
    programmes = []
    for major in school.get("exportZsmlYxZys") or []:
        major_code = _normalise(major.get("zszydm"))
        for field in major.get("exportZsmlYxZyYjfxs") or []:
            name = _programme_name(field)
            programme_id = _programme_id(school_code, major_code, field)
            source_url = (
                ADVANCED_COMPUTING_SOURCE_URL
                if programme_id == ADVANCED_COMPUTING_ID
                else detail_url
            )
            windows = _windows(
                field,
                catalog_year,
                detail_url,
                advanced_computing=programme_id == ADVANCED_COMPUTING_ID,
            )
            programmes.append(
                DiscoveredProgramme(
                    id=programme_id,
                    name=name,
                    degree_type="Master",
                    faculty=school_name,
                    department="",
                    source_url=source_url,
                    application_url=APPLICATION_URL,
                    windows=windows,
                    deadline_text=_deadline_evidence(windows, catalog_year),
                    parse_status=(
                        "parsed"
                        if windows and all(window.opens_at for window in windows)
                        else "incomplete"
                    ),
                    retrieval_method="official-api",
                    evidence_quality="official-full-text",
                )
            )
    return programmes


def _programme_name(field: dict) -> str:
    name = _normalise(field.get("yjfxywmc"))
    if "advanced computing" in name.lower():
        return "Master's Program in Advanced Computing"
    if name.startswith("Mater of Architecture"):
        return name.replace("Mater of Architecture", "Master of Architecture", 1)
    mode = _normalise(field.get("xxfsywmc"))
    if mode == "Part-time" and "part-time" not in name.lower():
        return f"{name} (Part-time)"
    return name


def _confirmed_short_ranges(
    schedule: str, previous_count: int, final_deadline: str
) -> list[tuple[int, str, str]]:
    # Some Chinese rows omit the closing year. Require both full dates in
    # the matching English round and agreement with the catalogue deadline.
    ranges = []
    for match in _SHORT_RANGE.finditer(schedule):
        number = "一二三四五六七八九".index(match["number"]) + 1
        if number != previous_count + len(ranges) + 1:
            return []
        try:
            start = date.fromisoformat(_date_from_match(match, "s"))
            end = date(start.year, int(match["em"]), int(match["ed"]))
        except ValueError:
            return []
        if end <= start or (ranges and ranges[-1][2] >= start.isoformat()):
            return []
        english = (
            rf"\b{number}(?:st|nd|rd|th) Round:\s*\d{{1,2}}:\d{{2}} [AP]M "
            rf"{start:%B} 0?{start.day},\s*{start.year}\s*-\s*"
            rf"\d{{1,2}}:\d{{2}} [AP]M {end:%B} 0?{end.day},\s*{end.year}\b"
        )
        if not re.search(english, schedule, re.I):
            return []
        ranges.append((match.start(), start.isoformat(), end.isoformat()))
    return ranges if ranges and ranges[-1][2] == final_deadline else []


def _windows(
    field: dict,
    catalog_year: int,
    source_url: str,
    *,
    advanced_computing: bool = False,
) -> list[DiscoveredWindow]:
    schedule = _normalise(field.get("bmsjms"))
    events: list[tuple[int, str | None, str]] = []
    for match in _NOW_DEADLINE.finditer(schedule):
        events.append((match.start(), None, _date_from_match(match, "")))
    for match in _FULL_RANGE.finditer(schedule):
        events.append(
            (
                match.start(),
                _date_from_match(match, "s"),
                _date_from_match(match, "e"),
            )
        )
    final_deadline = _deadline(field)
    if _SHORT_RANGE.search(schedule):
        confirmed = _confirmed_short_ranges(schedule, len(events), final_deadline)
        if not confirmed:
            # A missing middle round would shift every following round label.
            # Keep the programme for review without attributing its final date.
            return []
        events.extend(confirmed)
    events.sort(key=lambda item: item[0])

    if not events:
        events.append((0, None, final_deadline))
    elif final_deadline not in {event[2] for event in events}:
        events.append((len(schedule) + 1, None, final_deadline))

    def round_label(index: int) -> str:
        if len(events) == 1:
            return "Main deadline"
        if advanced_computing and index == 1:
            return "First application round"
        if advanced_computing and index == 2:
            return "Second application round"
        return f"Round {index}"

    return [
        DiscoveredWindow(
            round=round_label(index),
            intake=f"Autumn {catalog_year}",
            opens_at=opens_at,
            closes_at=closes_at,
            applicant_categories=["international-students"],
            source_url=source_url,
        )
        for index, (_, opens_at, closes_at) in enumerate(events, start=1)
    ]


def _deadline(field: dict) -> str:
    value = _normalise(field.get("bmjssjyw") or field.get("bmjssjzw"))
    match = _FINAL_DEADLINE.search(value)
    if match is None:
        raise ValueError("Tsinghua catalogue record had no exact final deadline")
    return match.group(0)


def _date_from_match(match: re.Match[str], prefix: str) -> str:
    return date(
        int(match.group(f"{prefix}y")),
        int(match.group(f"{prefix}m")),
        int(match.group(f"{prefix}d")),
    ).isoformat()


def _deadline_evidence(windows: list[DiscoveredWindow], catalog_year: int) -> str:
    periods = []
    for window in windows:
        if window.opens_at:
            periods.append(f"{window.round}: {window.opens_at} to {window.closes_at}")
        else:
            periods.append(
                f"{window.round}: closes {window.closes_at}; exact opening date "
                "not stated"
            )
    return (
        f"Tsinghua's official international master's catalogue for {catalog_year} "
        f"states: {'; '.join(periods)}. Missing opening dates are not inferred."
    )


def _normalise(value: object) -> str:
    return re.sub(r"\s+", " ", html.unescape(str(value or ""))).strip()
