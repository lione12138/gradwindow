"""Reviewed programme guidance cannot create, extend or open application windows."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from typing import Literal

from pydantic import AnyHttpUrl, Field

from .discovery import same_official_domain
from .io import read_json
from .models import DataModel
from .paths import PROGRAMS_PATH, ROOT, UNIVERSITIES_PATH

GUIDANCE_PATH = ROOT / "data" / "programme-guidance.json"


class ProgrammeGuidance(DataModel):
    university_id: str = Field(alias="universityId")
    programme_ids: list[str] = Field(alias="programmeIds", min_length=1)
    kind: Literal["rolling-year-round", "month-only", "open-confirmed", "approximate"]
    intake: str = Field(min_length=1)
    text: str = Field(min_length=1)
    text_zh: str = Field(alias="textZh", min_length=1)
    source_url: AnyHttpUrl = Field(alias="sourceUrl")
    excerpt: str = Field(min_length=10)
    verified_at: date = Field(alias="verifiedAt")
    review_through: date = Field(alias="reviewThrough")
    reviewed_by: str = Field(alias="reviewedBy", min_length=1)


class GuidanceDirectory(DataModel):
    policies: list[ProgrammeGuidance]


def load_programme_guidance(
    path: Path = GUIDANCE_PATH, *, today: date | None = None
) -> dict[str, dict]:
    # An explicit list is intentional. A new course in a department does not
    # automatically inherit its siblings' application policy.
    today = today or date.today()
    schools = {s["id"]: s for s in read_json(UNIVERSITIES_PATH)["universities"]}
    programmes = {p["id"]: p for p in read_json(PROGRAMS_PATH)["programs"]}
    directory = GuidanceDirectory.model_validate(read_json(path))
    result = {}
    for policy in directory.policies:
        uid = policy.university_id
        if uid not in schools or not same_official_domain(
            str(policy.source_url), schools[uid]["officialDomains"]
        ):
            raise ValueError(f"{uid}: guidance needs an official source")
        if (
            policy.verified_at > date.today()
            or policy.review_through < policy.verified_at
        ):
            raise ValueError(f"{uid}: invalid guidance review dates")
        if policy.kind == "open-confirmed" and (
            len(policy.programme_ids) != 1
            or policy.review_through > policy.verified_at + timedelta(days=7)
        ):
            raise ValueError(
                f"{uid}: open status requires a recent single-programme check"
            )
        for pid in policy.programme_ids:
            programme = programmes.get(pid)
            if not programme or programme["universityId"] != uid:
                raise ValueError(f"{pid}: wrong programme for guidance")
            if not policy.verified_at <= today <= policy.review_through:
                continue
            if programme.get("admissionStatus") == "paused":
                continue
            if pid in result:
                raise ValueError(f"{pid}: conflicting active guidance")
            result[pid] = policy.model_dump(
                mode="json",
                by_alias=True,
                exclude={"programme_ids", "university_id", "excerpt", "reviewed_by"},
            )
    return result
