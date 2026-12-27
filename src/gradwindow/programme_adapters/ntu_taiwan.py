from __future__ import annotations

import re
from dataclasses import replace

from bs4 import BeautifulSoup

from .base import BaseProgrammeAdapter, DiscoveredCatalog, DiscoveredProgramme
from .ntu_taiwan_windows import (
    ADMISSIONS_URL,
    APPLICATION_URL,
    CATALOG_URL,
    check_directory,
    master_link,
    schedules,
    text,
)

UNIVERSITY_ID = "national-taiwan-university-ntu"
CHINESE_CATALOG_URL = CATALOG_URL.replace("lang=en", "lang=zh")
EXISTING_CS_ID = "ntu-computer-science-information-engineering-master"


class NTUTaiwanAdapter(BaseProgrammeAdapter):
    """Join each international master's directory to its own application rounds."""

    university_id = UNIVERSITY_ID
    catalog_url = CATALOG_URL
    application_url = APPLICATION_URL
    window_watch_urls = (ADMISSIONS_URL,)
    replace_pending_candidates = True

    def __init__(self, minimum_expected_programmes: int = 55) -> None:
        self.minimum_expected_programmes = minimum_expected_programmes
        self._previous_ids: dict[tuple[str, str], str] = {}

    def prepare_discovery(self, previous_state: dict) -> None:
        # NTU changes its detail serial numbers for every intake and round.
        # Use a prior exact department + faculty match solely for identity.
        self._previous_ids = {}
        for pid, row in previous_state.get("programmes", {}).items():
            key = (row["faculty"], row["department"])
            if self._previous_ids.setdefault(key, pid) != pid:
                raise ValueError("NTU ambiguous previous programme identity")

    def parse_catalog_from_fetcher(self, fetcher) -> DiscoveredCatalog:
        entries = schedules(fetcher(ADMISSIONS_URL))
        ids = self._previous_ids.copy()
        programmes: dict[str, DiscoveredProgramme] = {}
        seen = {}
        assignments = {}
        for entry in entries:
            url, windows = entry.url, entry.windows
            soup = BeautifulSoup(fetcher(url), "html.parser")
            columns = check_directory(soup, entry)
            counts = dict.fromkeys(columns, 0)
            for row in soup.select("tr.js-degreeTr"):
                faculty = row.select_one(".js-college")
                department = row.select_one('.js-deptName[data-degree="M"]')
                cells = row.select('td[data-degree="M"]:not(.js-deptName)')
                if faculty is None or department is None or len(cells) != len(columns):
                    raise ValueError("NTU incomplete master's directory row")
                college = text(faculty)
                name = text(department).removesuffix(" (Click for each division)")
                if not name or not college:
                    raise ValueError("NTU missing master's department or college")
                for n, cell in zip(columns, cells, strict=True):
                    window = windows[n]
                    link = master_link(cell, entry, n)
                    if not link:
                        continue
                    source, serial = link
                    identity = (college, name, window.intake, window.round)
                    if assignments.setdefault(source, identity) != identity:
                        raise ValueError(
                            "NTU one detail link reused for distinct rounds or programmes"
                        )
                    pid = ids.setdefault((college, name), _programme_id(name, serial))
                    key = (pid, window.intake, window.round)
                    if key in seen:
                        if seen[key] != source:
                            raise ValueError(
                                "NTU conflicting rows for one programme round"
                            )
                        continue
                    seen[key] = source
                    if pid not in programmes:
                        programmes[pid] = DiscoveredProgramme(
                            id=pid,
                            name=f"Master's Programme in {name}",
                            degree_type="Master",
                            faculty=college,
                            department=name,
                            source_url=source,
                            application_url=APPLICATION_URL,
                            windows=[],
                            deadline_text="",
                            parse_status="parsed",
                            retrieval_method="official-international-degree-directory",
                            evidence_quality="official-full-text",
                        )
                    programme = programmes[pid]
                    if (programme.faculty, programme.department) != (college, name):
                        raise ValueError("NTU ambiguous programme serial number")
                    counts[n] += 1
                    programme.windows.append(
                        replace(
                            window,
                            closing_evidence=(
                                f"{window.closing_evidence} {name} "
                                f"(master’s directory: {url}, requirements: {source})"
                            ),
                        )
                    )
                    programme.deadline_text += (
                        f"{window.opening_evidence} {window.closing_evidence} "
                    )
            for number, count in counts.items():
                if count < self.minimum_expected_programmes:
                    raise ValueError(
                        f"NTU {windows[number].intake} round {number} only contained "
                        f"{count} available master's programmes; expected at "
                        f"least {self.minimum_expected_programmes}"
                    )
        return DiscoveredCatalog(
            application_opens_at=(
                next(iter(entries[0].windows.values())).opens_at
                if len(entries) == 1 and len(entries[0].windows) == 1
                else None
            ),
            programmes=sorted(programmes.values(), key=lambda p: p.department),
        )


def parse_official_chinese_translations(
    english_html: str, chinese_html: str
) -> dict[str, str]:
    english_names = _master_names_by_sn(english_html)
    chinese_names = _master_names_by_sn(chinese_html)
    return {
        _programme_id(english_name, sn): chinese_names[sn]
        for sn, english_name in english_names.items()
        if sn in chinese_names
    }


def _master_names_by_sn(html: str) -> dict[str, str]:
    soup = BeautifulSoup(html, "html.parser")
    names = {}
    for row in soup.select("tr.js-degreeTr"):
        name_node = row.select_one('.js-deptName[data-degree="M"]')
        link = row.select_one('td[data-degree="M"] a[href*="degree_key/M"]')
        if name_node is None or link is None:
            continue
        match = re.search(r"/sn/(?P<sn>\d+)", str(link.get("href", "")))
        if match and int(match.group("sn")) > 0:
            names[match.group("sn")] = _normalise(name_node.get_text(" ", strip=True))
    return names


def _programme_id(name: str, sn: str) -> str:
    if name == "Department of Computer Science and Information Engineering":
        return EXISTING_CS_ID
    return f"ntu-international-master-{sn}"


def _normalise(value: object) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()
