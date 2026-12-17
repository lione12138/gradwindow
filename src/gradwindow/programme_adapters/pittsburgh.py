from __future__ import annotations

import re
from datetime import datetime
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from ..http_client import FetchFailure
from .base import (
    BaseProgrammeAdapter,
    DiscoveredCatalog,
    DiscoveredProgramme,
    DiscoveredWindow,
    Fetcher,
)
from .official_catalog import normalise, slug

CATALOG_URL = "https://www.academics.pitt.edu/degree-finder-view?level=62"
ADMISSIONS_URL = "https://www.gradstudies.pitt.edu/admissions"
_SHRS = "https://www.shrs.pitt.edu/"
HEALTH_URL = _SHRS + "academics/him/hims/admissions/"
SPORTS_URL = _SHRS + "academics/smn/msss/admissions/"
INTERNATIONAL_URL = _SHRS + "prospective-students/international-students/"
_GRADCAS = "https://gradcas2027.cas.myliaison.com/applicant/login"
_DATE = r"([A-Z][a-z]+ \d{1,2}, 20\d{2})"
_DEGREES = {
    "Master of Arts": "MA",
    "Master of Science": "MS",
    "Master of Public Health": "MPH",
    "Master of Education": "MEd",
    "Master of Fine Arts": "MFA",
    "Master of Business Administration": "MBA",
    "Master of Dental Science": "MDS",
    "Master of Health Administration": "MHA",
    "Master of International Development": "MID",
    "Master of Laws": "LLM",
    "Master of Library and Information Science": "MLIS",
    "Master of Public Administration": "MPA",
    "Master of Public and International Affairs": "MPIA",
    "Master of Public Policy and Management": "MPPM",
    "Master of Rehabilitation Technology": "MRT",
    "Master of Social Work": "MSW",
    "Master of Studies in Law": "MSL",
    "Master of Special Education": "Master of Special Education",
}
# Preserve Acalog identities where the Degree Finder uses a different title.
_ALIASES = {
    "applied-behavioral-analysis-med": "applied-behavior-analysis-med",
    "information-science-ms": "information-science-msis",
    "industrial-engineering-ms": "industrial-engineering-msie",
    "oral-and-craniofacial-sciences-ms": "oral-and-craniofacial-sciences-ms-program",
    "occupational-therapy-ms": "master-of-science-ms-in-occupational-therapy",
    "telecommunications-ms": "telecommunications-mst",
    "sustainable-engineering-ms": "sustainable-engineering-msse",
    "teaching-english-to-speakers-of-other-languages-ma": "teaching-english-to-speakers-of-other-languages-tesol-ma",
}
_STEM = {
    "accounting-and-business-analytics-ms",
    "finance-and-business-analytics-ms",
    "management-information-systems-ms",
    "marketing-science-and-business-analytics-ms",
    "supply-chain-management-and-business-analytics-ms",
    "supply-chain-management-ms",
}
_VARIANTS = {
    "Master of Science in Pharmaceutical Sciences": {
        "/academics/pharmaceutical-science-graduate-programs/ms-thesis-program": (
            "Thesis",
            "pharmaceutical-sciences-ms-thesis-based",
        ),
        "/programs/grad/ms_nonthesis.php": (
            "Non-thesis",
            "pharmaceutical-sciences-non-thesis-ms",
        ),
    },
    "Master of Science in Physician Assistant Studies": {
        "/academics/pas/pashybrid/": (
            "Hybrid",
            "physician-assistant-studies-ms-hybrid-program",
        ),
        "/academics/pas/pas-ms/": (
            "Residential",
            "physician-assistant-studies-residential-program-ms",
        ),
    },
}


def _identity(name: str, path: str) -> tuple[str, str, str]:
    if name in _VARIANTS:
        mode, key = _VARIANTS[name].get(path, ("", ""))
        if not key:
            raise ValueError("Pitt programme variant changed")
        return key, f"{name} ({mode})", "MS"

    if "MBA/MS" in name or name.startswith("Dual MS"):
        return slug(name), name, "MBA/MS" if "MBA/MS" in name else "Dual MS"
    for prefix, degree in _DEGREES.items():
        if name == prefix:
            key = slug(
                f"{prefix if degree in ('MID', 'MPIA') else prefix.removeprefix('Master of ')} {degree}"
            )
            break
        if name.startswith((prefix + " in ", prefix + ", ")):
            subject = name[len(prefix) :].removeprefix(" in ").removeprefix(", ")
            key = slug(subject.replace("&", "and") + " " + degree)
            break
    else:
        if not re.search(r"\b(?:Master|MBA|MS)\b", name):
            raise ValueError("Unexpected Pitt degree title")
        key = slug(name)
        degree = (
            "MBA"
            if "MBA" in name or "Business Administration" in name
            else "MS"
            if "Master of Science" in name
            else "Master"
        )
    if key in _STEM:
        key += "-stem-designated"
    return _ALIASES.get(key, key), name, degree


def _finder_rows(soup: BeautifulSoup, page: int) -> list[DiscoveredProgramme]:
    selected = soup.select_one("#edit-level option[selected]")
    active = soup.select_one("ul.pagination .active")
    if (
        not selected
        or selected.get("value") != "62"
        or selected.get_text(strip=True) != "Master's"
        or not active
        or active.get_text(strip=True) != str(page + 1)
    ):
        raise ValueError("Pitt degree filter or page changed")
    programmes = []
    for row in soup.select(".views-row"):
        title = row.select_one(".degree-field-title")
        details = [
            a
            for a in row.select(".degree-listing-right a[href]")
            if normalise(a.text) == "Details & Requirements"
        ]
        if not title or len(details) != 1:
            raise ValueError("Pitt programme missing title or details")
        url = str(details[0]["href"]).strip()
        parsed = urlsplit(url)
        if (
            parsed.scheme not in ("http", "https")
            or not parsed.netloc.endswith(".pitt.edu")
            or parsed.username
        ):
            raise ValueError("Pitt programme details must be official")
        key, name, degree = _identity(normalise(title.text), parsed.path)
        faculty = row.select_one(".degree-field-school")
        restricted = name.startswith("Accelerated Bachelor")
        programmes.append(
            DiscoveredProgramme(
                id=f"pittsburgh-{key}",
                name=name,
                degree_type=degree,
                faculty=normalise(faculty.get_text(" ", strip=True))
                if faculty
                else "University of Pittsburgh",
                department="",
                source_url=url,
                application_url=ADMISSIONS_URL,
                windows=[],
                deadline_text=(
                    "Accelerated bachelor's/master's route. " if restricted else ""
                )
                + "Pitt Degree Finder. The school manages applications and dates for this route.",
                admission_route="restricted-master" if restricted else None,
                parse_status="no-deadline",
                retrieval_method="official-pitt-degree-finder",
                evidence_quality="official-full-text",
            )
        )
    return programmes


def _date(text: str) -> str:
    return datetime.strptime(text, "%B %d, %Y").date().isoformat()


def _shrs_windows(fetcher: Fetcher, url: str) -> list[DiscoveredWindow]:
    page = BeautifulSoup(fetcher(url), "html.parser")
    title = "Health Informatics (MS)" if url == HEALTH_URL else "Sports Science (MS)"
    if (
        not page.h1
        or normalise(page.h1.text) != title
        or not page.find("a", href=_GRADCAS)
    ):
        raise ValueError("Pitt SHRS application route changed")
    text = normalise(page.get_text(" ", strip=True))
    if url == HEALTH_URL:
        # The online programme advertises year-round applications. Keep the
        # September opening and F-1 deadline scoped to on-campus study only.
        pattern = (
            rf"Application Opens On-campus {_DATE} Online .{{1,250}}?"
            rf"Application Closes On-campus - International Student \(F-1\) {_DATE} "
            rf"On-campus - Domestic Student {_DATE} Online - "
        )
        if "On-Campus Fall 2027" not in text:
            raise ValueError("Pitt health informatics entry term changed")
        labels = ("On-campus international (F-1)", "On-campus domestic")
    else:
        pattern = (
            rf"Application Opens {_DATE} Application Closes International Applicants {_DATE} "
            rf"Domestic Applicants {_DATE} How to Apply"
        )
        labels = ("International", "Domestic")
    matches = re.findall(pattern, text)
    if len(matches) != 1:
        raise ValueError("Pitt SHRS application periods changed")
    opened, international, domestic = map(_date, matches[0])
    if (
        not opened.startswith("2026-")
        or not international.startswith("2027-")
        or not domestic.startswith("2027-")
        or not opened < international <= domestic
    ):
        raise ValueError("Pitt SHRS application dates conflict with intake")
    if url == SPORTS_URL:
        school = BeautifulSoup(fetcher(INTERNATIONAL_URL), "html.parser")
        term = re.findall(
            rf"Application for Graduate Programs Fall 2027 The deadline for graduate programs is {_DATE}",
            normalise(school.get_text(" ", strip=True)),
        )
        if (
            not school.find("a", href="/academics/smn/msss/")
            or len(term) != 1
            or _date(term[0]) != international
        ):
            raise ValueError("Pitt sports science term needs confirmation")
    return [
        DiscoveredWindow(
            round=label,
            applicant_categories=[audience],
            opens_at=opened,
            closes_at=end,
            intake="Fall 2027",
            source_url=url,
            opens_at_basis="official",
        )
        for label, audience, end in zip(
            labels,
            ("international-students", "domestic-students"),
            (international, domestic),
            strict=True,
        )
    ]


class PittsburghAdapter(BaseProgrammeAdapter):
    university_id = "university-of-pittsburgh"
    catalog_url = CATALOG_URL
    admissions_url = ADMISSIONS_URL
    application_url = ADMISSIONS_URL
    replace_pending_candidates = True
    window_watch_urls = (
        CATALOG_URL,
        ADMISSIONS_URL,
        HEALTH_URL,
        SPORTS_URL,
        INTERNATIONAL_URL,
    )
    catalogue_limitation_reason = (
        "The legacy catalogue requires verification. Pitt's central Degree Finder lists awards, not every specialisation. "
        "Individual schools manage admissions. Dates cover only the checked SHRS routes."
    )

    def __init__(self, minimum_expected_programmes: int = 147) -> None:
        self.minimum_expected_programmes = minimum_expected_programmes

    def parse_catalog_from_fetcher(self, fetcher: Fetcher) -> DiscoveredCatalog:
        policy = normalise(
            BeautifulSoup(fetcher(ADMISSIONS_URL), "html.parser").get_text(
                " ", strip=True
            )
        ).lower()
        if (
            "applications for admission" not in policy
            or "14 graduate and professional schools" not in policy
        ):
            raise ValueError("Pitt admissions policy needs review")
        # Eight pages at the 2026-12-17 check. Reject missing pages and
        # redirects to the unfiltered search rather than replacing the roster.
        programmes = {}
        for i in range(8):
            html = fetcher(CATALOG_URL + (f"&page={i}" if i else ""))
            soup = BeautifulSoup(html, "html.parser")
            rows = _finder_rows(soup, i)
            for item in rows:
                if item.id in programmes:
                    raise ValueError(f"Repeated Pitt degree: {item.id}")
                programmes[item.id] = item
            links = soup.select("a[rel~=next]")
            if not links:
                break
            if (
                len(rows) != 20
                or len(links) != 1
                or i == 7
                or links[0].get("href") != f"?level=62&page={i + 1}"
            ):
                raise ValueError("Pitt Degree Finder pagination changed")
        if not self.minimum_expected_programmes <= len(programmes) <= 160:
            raise ValueError(
                f"Pitt Degree Finder has {len(programmes)} master's listings"
            )
        failed = []
        for key, url in (
            ("pittsburgh-health-informatics-ms", HEALTH_URL),
            ("pittsburgh-sports-science-ms", SPORTS_URL),
        ):
            row = programmes.get(key)
            if not row or row.source_url != url.removesuffix("admissions/"):
                raise ValueError("Pitt SHRS programme link changed")
            try:
                row.windows = _shrs_windows(fetcher, url)
            except (ValueError, FetchFailure):
                failed.append(row.id)
                continue
            row.application_url = url
            row.deadline_text = " ".join(
                f"{w.round} {w.intake}: {w.opens_at} to {w.closes_at}."
                for w in row.windows
            )
            row.retrieval_method = "official-shrs-programme-admissions"
            row.parse_status = "parsed"
        return DiscoveredCatalog(
            application_opens_at=None,
            programmes=sorted(programmes.values(), key=lambda p: p.id),
            diagnostics={"detailFailedProgrammeIds": failed} if failed else {},
        )
