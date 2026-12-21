from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Literal

from pydantic import AnyHttpUrl, Field, TypeAdapter, model_validator

from .discovery import same_official_domain
from .io import read_json
from .models import SLUG_PATTERN, DataModel
from .paths import ROOT, UNIVERSITIES_PATH

UNDERGRADUATE_PATH = ROOT / "data" / "undergraduate-applications.json"
GUIDES_PATH = ROOT / "data" / "undergraduate-programmes.json"
ADMISSIONS_PLATFORM_DOMAINS = ["ucas.com", "commonapp.org"]


class UndergraduateWindow(DataModel):
    id: str = Field(pattern=SLUG_PATTERN)
    university_id: str = Field(alias="universityId", pattern=SLUG_PATTERN)
    scope: str = Field(min_length=1)
    scope_zh: str = Field(alias="scopeZh", min_length=1)
    intake: str = Field(min_length=4)
    intake_zh: str = Field(alias="intakeZh", min_length=4)
    applicant_scope: Literal["international", "international-and-domestic"] = Field(
        alias="applicantScope"
    )
    round: Literal[
        "standard",
        "first-round-review",
        "first-round",
        "second-round",
        "third-round",
        "fourth-round",
        "fifth-round",
        "advance-offer",
        "priority-round",
        "early-round",
        "main-round",
        "regular-round",
        "final-deadline",
        "equal-consideration",
        "restrictive-early-action",
        "early-decision",
        "regular-decision",
        "pre-selection",
        "remaining-places-2",
        "remaining-places-3",
        "remaining-places-4",
    ]
    opens_at: date = Field(alias="opensAt")
    closes_at: date = Field(alias="closesAt")
    source_url: AnyHttpUrl = Field(alias="sourceUrl")
    opening_source_url: AnyHttpUrl = Field(alias="openingSourceUrl")
    eligibility_source_url: AnyHttpUrl = Field(alias="eligibilitySourceUrl")
    application_url: AnyHttpUrl = Field(alias="applicationUrl")
    verified_at: date = Field(alias="verifiedAt")
    evidence: str = Field(min_length=10)

    @model_validator(mode="after")
    def validate_dates(self) -> UndergraduateWindow:
        if self.opens_at > self.closes_at:
            raise ValueError("opensAt is after closesAt")
        if self.verified_at > date.today():
            raise ValueError("verifiedAt cannot be in the future")
        return self


WINDOWS = TypeAdapter(list[UndergraduateWindow])


class ProgrammeLink(DataModel):
    name: str = Field(min_length=1)
    name_zh: str = Field(alias="nameZh", min_length=1)
    language: Literal["en", "it", "it-en"]
    url: AnyHttpUrl


class SubjectGuide(DataModel):
    name: str = Field(min_length=1)
    name_zh: str = Field(alias="nameZh", min_length=1)
    admissions_url: AnyHttpUrl = Field(alias="admissionsUrl")
    programmes: list[ProgrammeLink] = Field(min_length=1)


class UndergraduateGuide(DataModel):
    university_id: str = Field(alias="universityId", pattern=SLUG_PATTERN)
    aliases: list[str] = Field(default_factory=list)
    eligibility_source_url: AnyHttpUrl = Field(alias="eligibilitySourceUrl")
    verified_at: date = Field(alias="verifiedAt")
    note: str = Field(min_length=1)
    note_zh: str = Field(alias="noteZh", min_length=1)
    subjects: list[SubjectGuide] = Field(min_length=1)


def load_undergraduate_guides(path: Path = GUIDES_PATH) -> list[dict]:
    """Official programme links are independent of dated application rounds."""
    schools = {
        school["id"]: school for school in read_json(UNIVERSITIES_PATH)["universities"]
    }
    guides = TypeAdapter(list[UndergraduateGuide]).validate_python(read_json(path))
    result = []
    seen = set()
    for guide in guides:
        key = guide.university_id
        if key not in schools or key in seen:
            raise ValueError(f"{key}: unknown or duplicate undergraduate guide")
        seen.add(key)
        school = schools[key]
        if guide.verified_at > date.today():
            raise ValueError(f"{key}: verifiedAt cannot be in the future")
        links = [guide.eligibility_source_url]
        programmes = set()
        for subject in guide.subjects:
            links.append(subject.admissions_url)
            for programme in subject.programmes:
                if programme.url in programmes:
                    raise ValueError(f"{key}: duplicate undergraduate programme")
                programmes.add(programme.url)
                links.append(programme.url)
        if not all(
            same_official_domain(str(url), school["officialDomains"]) for url in links
        ):
            raise ValueError(f"{key}: expected official undergraduate links")
        result.append(
            {
                **guide.model_dump(mode="json", by_alias=True),
                **{
                    field: school[field]
                    for field in ("school", "schoolZh", "country", "region")
                },
            }
        )
    return result


def load_undergraduate_windows(path: Path = UNDERGRADUATE_PATH) -> list[dict]:
    schools = {
        school["id"]: school for school in read_json(UNIVERSITIES_PATH)["universities"]
    }
    windows = WINDOWS.validate_python(read_json(path))
    seen_ids: set[str] = set()
    seen_scopes: set[tuple[str, str, str, str]] = set()
    result = []
    for window in windows:
        scope = (window.university_id, window.scope, window.intake, window.round)
        if window.id in seen_ids or scope in seen_scopes:
            raise ValueError(f"{window.id}: duplicate undergraduate window")
        seen_ids.add(window.id)
        seen_scopes.add(scope)
        school = schools.get(window.university_id)
        if school is None:
            raise ValueError(f"{window.id}: unknown university")
        domains = school["officialDomains"]
        if any(
            not same_official_domain(str(url), domains)
            for url in (window.source_url, window.eligibility_source_url)
        ):
            raise ValueError(
                f"{window.id}: expected university deadline and eligibility sources"
            )
        if any(
            not same_official_domain(str(url), [*domains, *ADMISSIONS_PLATFORM_DOMAINS])
            for url in (window.opening_source_url, window.application_url)
        ):
            raise ValueError(
                f"{window.id}: expected official opening and application links"
            )
        result.append(
            {
                **window.model_dump(mode="json", by_alias=True),
                **{
                    key: school.get(key)
                    for key in (
                        "school",
                        "schoolZh",
                        "country",
                        "region",
                        "qsRank",
                        "rankDisplay",
                    )
                },
            }
        )
    return result
