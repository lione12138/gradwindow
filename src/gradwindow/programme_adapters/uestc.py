from __future__ import annotations

import hashlib
from collections.abc import Callable

from ..http_client import DEFAULT_USER_AGENT, fetch_page
from .base import DiscoveredCatalog, DiscoveredProgramme, DiscoveredWindow, Fetcher
from .official_catalog import slug

GUIDE_URL = "https://en.uestc.edu.cn/UESTC_Admission_Brochure-EN.pdf"
APPLICATION_URL = "http://admission.uestc.edu.cn/"
EXPECTED_GUIDE_SHA256 = (
    "4fe8ce509735555097d7d9caeb8972fe4c2652bbbd9b764fe16b5a53644c2cd1"
)
OPENING_EVIDENCE = "Autumn Semester Intake: December 1st, 2026"
CLOSING_EVIDENCE = "to March 1st, 2027"
GUIDE_PERIOD = f"{OPENING_EVIDENCE} {CLOSING_EVIDENCE}"

GuideHashFetcher = Callable[[str], str]

# Reviewed 2026-12-26. PDF page 5 (printed page 03) gives both the starred
# master's column and the period. PDF page 10 gives the application portal.
# A different PDF must be reviewed before its dates can be used.
MASTER_PROGRAMMES = (
    "Electronic Science and Technology",
    "Information and Communication Engineering",
    "Computer Science and Technology",
    "Optical Engineering",
    "Software Engineering",
    "Biomedical Engineering",
    "Mechanical Engineering",
    "Instrument Science and Technology",
    "Control Science and Engineering",
    "Materials Science and Engineering",
    "Electrical Engineering",
    "Physics",
    "Mathematics",
    "Public Management",
    "Foreign Language and Literature",
)


class UESTCAdapter:
    university_id = "university-of-electronic-science-and-technology-of-china"
    catalog_url = GUIDE_URL
    application_url = APPLICATION_URL
    intake = "Autumn 2027"
    application_opens_at_basis = "official"
    replace_pending_candidates = True
    window_watch_urls = (GUIDE_URL,)
    known_programme_window_scope_type = "programme-group"
    known_programme_window_scope_id = "uestc-international-graduate-admissions"

    def __init__(
        self,
        minimum_expected_programmes: int = 15,
        maximum_expected_programmes: int = 15,
        guide_hash_fetcher: GuideHashFetcher | None = None,
    ) -> None:
        self.minimum_expected_programmes = minimum_expected_programmes
        self.maximum_expected_programmes = maximum_expected_programmes
        self.guide_hash_fetcher = guide_hash_fetcher or _fetch_guide_hash

    def parse_catalog_from_fetcher(self, fetcher: Fetcher) -> DiscoveredCatalog:
        guide_hash = self.guide_hash_fetcher(GUIDE_URL)
        if guide_hash != EXPECTED_GUIDE_SHA256:
            raise ValueError(
                "UESTC's 2027 brochure changed. Its programme list and application "
                "period require fresh review"
            )
        programmes = [_programme(name, guide_hash) for name in MASTER_PROGRAMMES]
        if not (
            self.minimum_expected_programmes
            <= len(programmes)
            <= self.maximum_expected_programmes
        ):
            raise ValueError(
                f"UESTC brochure contained {len(programmes)} English-taught "
                "master's programmes; expected "
                f"{self.minimum_expected_programmes}-"
                f"{self.maximum_expected_programmes}"
            )
        group = _admission_group(guide_hash)
        programmes.append(group)
        return DiscoveredCatalog(
            application_opens_at=group.windows[0].opens_at,
            programmes=programmes,
        )


def _programme(name: str, guide_hash: str) -> DiscoveredProgramme:
    return DiscoveredProgramme(
        id=f"uestc-{slug(name)}-master",
        name=name,
        degree_type="Master",
        faculty="University of Electronic Science and Technology of China",
        department="University of Electronic Science and Technology of China",
        source_url=GUIDE_URL,
        application_url=APPLICATION_URL,
        windows=[],
        deadline_text=(
            "Programme is marked as an English-taught master's programme in "
            "UESTC's official 2027 admissions brochure. The common exact "
            "application period is represented once at programme-group scope."
        ),
        parse_status="no-deadline",
        retrieval_method="official-2027-brochure-visually-verified",
        evidence_quality="official-full-text",
        evidence_document_hash=guide_hash,
    )


def _admission_group(guide_hash: str) -> DiscoveredProgramme:
    return DiscoveredProgramme(
        id=UESTCAdapter.known_programme_window_scope_id,
        name="International graduate admissions",
        degree_type="Master/Doctoral",
        faculty="School of International Education",
        department="School of International Education",
        source_url=GUIDE_URL,
        application_url=APPLICATION_URL,
        windows=[
            DiscoveredWindow(
                round="Autumn international graduate admissions",
                applicant_categories=["international-students"],
                opens_at="2026-12-01",
                closes_at="2027-03-01",
                intake=UESTCAdapter.intake,
                source_url=GUIDE_URL,
                opens_at_basis="official",
                opening_evidence=OPENING_EVIDENCE,
                closing_evidence=CLOSING_EVIDENCE,
            )
        ],
        deadline_text=(
            "UESTC 2027 Admission Guidebook for International Students, "
            f"PDF page 5 (printed page 03), Graduate Program. {GUIDE_PERIOD}."
        ),
        parse_status="parsed",
        retrieval_method="official-2027-brochure-visually-verified",
        evidence_quality="official-full-text",
        evidence_document_hash=guide_hash,
    )


def _fetch_guide_hash(url: str) -> str:
    page = fetch_page(
        url,
        user_agent=DEFAULT_USER_AGENT,
        timeout=120,
        max_bytes=20_000_000,
        accept="application/pdf,application/octet-stream,*/*;q=0.8",
    )
    if page.truncated or not page.raw_bytes.startswith(b"%PDF"):
        raise ValueError("UESTC source did not return its bounded official PDF")
    return hashlib.sha256(page.raw_bytes).hexdigest()
