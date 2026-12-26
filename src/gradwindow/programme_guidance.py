"""Reviewed programme guidance cannot create, extend or open application windows."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from typing import Literal

from pydantic import AnyHttpUrl, Field

from .course_policy import CourseRule, course_rules
from .discovery import same_official_domain
from .intakes import parse_intake_details
from .io import read_json
from .models import DataModel
from .paths import PROGRAMS_PATH, ROOT, UNIVERSITIES_PATH
from .reviewed_deadlines import REVIEWED_DEADLINES_PATH

GUIDANCE_PATH = ROOT / "data" / "programme-guidance.json"


class ProgrammeGuidance(DataModel):
    university_id: str = Field(alias="universityId")
    programme_ids: list[str] = Field(alias="programmeIds", min_length=1)
    kind: Literal[
        "rolling-year-round",
        "month-only",
        "open-confirmed",
        "approximate",
        "conflicting-sources",
        "intake-unavailable",
        "eligibility",
    ]
    deadline_id: str | None = Field(default=None, alias="deadlineId", min_length=1)
    watch_excerpts: bool = Field(default=False, alias="watchExcerpts", exclude=True)
    intake: str = Field(min_length=1)
    text: str = Field(min_length=1)
    text_zh: str = Field(alias="textZh", min_length=1)
    source_url: AnyHttpUrl = Field(alias="sourceUrl")
    excerpt: str = Field(min_length=10)
    portal_url: AnyHttpUrl | None = Field(default=None, alias="portalUrl")
    portal_excerpt: str | None = Field(
        default=None, alias="portalExcerpt", min_length=10
    )
    verified_at: date = Field(alias="verifiedAt")
    review_through: date = Field(alias="reviewThrough")
    reviewed_by: str = Field(alias="reviewedBy", min_length=1)


class GuidanceDirectory(DataModel):
    policies: list[ProgrammeGuidance]
    course_rules: list[CourseRule] = Field(default_factory=list, alias="courseRules")


def load_programme_guidance(
    path: Path = GUIDANCE_PATH, *, today: date | None = None
) -> dict[str, dict]:
    # An explicit list is intentional. A new course in a department does not
    # automatically inherit its siblings' application policy.
    today = today or date.today()
    schools = {s["id"]: s for s in read_json(UNIVERSITIES_PATH)["universities"]}
    programmes = {p["id"]: p for p in read_json(PROGRAMS_PATH)["programs"]}
    directory = GuidanceDirectory.model_validate(read_json(path))
    result, _ = course_rules(directory.course_rules, schools, programmes, today)
    deadlines = None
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
        if policy.kind in {"open-confirmed", "eligibility"} and (
            len(policy.programme_ids) != 1
            or policy.review_through > policy.verified_at + timedelta(days=7)
        ):
            raise ValueError(
                f"{uid}: guidance requires a recent single-programme check"
            )
        if policy.deadline_id is not None:
            # A school can label one round open without stating an opening day.
            # Such a notice cannot apply to any other round, route or cycle.
            if deadlines is None:
                deadlines = {
                    r["id"]: r for r in read_json(REVIEWED_DEADLINES_PATH)["deadlines"]
                }
            row = deadlines.get(policy.deadline_id)
            if (
                policy.kind != "open-confirmed"
                or not row
                or row["programmeId"] != policy.programme_ids[0]
                or row["universityId"] != uid
                or row["intake"] != policy.intake
                or row["sourceUrl"] != str(policy.source_url)
                or policy.review_through >= date.fromisoformat(row["closesAt"])
                or not any(
                    e["sourceUrl"] == row["sourceUrl"]
                    and e["excerpt"] == policy.excerpt
                    for e in row["evidence"]
                )
            ):
                raise ValueError(f"{uid}: open status must match its reviewed deadline")
        if policy.kind == "conflicting-sources":
            if (
                len(policy.programme_ids) != 1
                or not policy.portal_excerpt
                or not policy.portal_url
                or policy.portal_url == policy.source_url
                or not same_official_domain(
                    str(policy.portal_url), schools[uid]["officialDomains"]
                )
                or policy.review_through > policy.verified_at + timedelta(days=7)
            ):
                raise ValueError(
                    f"{uid}: conflicting dates require two distinct official sources and a recent review"
                )
        elif policy.portal_url or policy.portal_excerpt:
            raise ValueError(f"{uid}: unexpected conflicting source")
        if policy.kind == "intake-unavailable":
            parse_intake_details(policy.intake)
            if len(
                policy.programme_ids
            ) != 1 or policy.review_through > policy.verified_at + timedelta(days=90):
                raise ValueError(
                    f"{uid}: an unavailable intake needs one programme and a review within 90 days"
                )
        for pid in policy.programme_ids:
            programme = programmes.get(pid)
            if not programme or programme["universityId"] != uid:
                raise ValueError(f"{pid}: wrong programme for guidance")
            if policy.portal_url and str(policy.portal_url) != programme["sourceUrl"]:
                raise ValueError(f"{pid}: wrong application portal for guidance")
            if not policy.verified_at <= today <= policy.review_through:
                continue
            if programme.get("admissionStatus") == "paused":
                continue
            if pid in result:
                raise ValueError(f"{pid}: conflicting active guidance")
            result[pid] = policy.model_dump(
                mode="json",
                by_alias=True,
                exclude_none=True,
                exclude={
                    "programme_ids",
                    "university_id",
                    "excerpt",
                    "portal_excerpt",
                    "reviewed_by",
                },
            )
    return result
