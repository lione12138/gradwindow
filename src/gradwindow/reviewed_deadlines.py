"""Reviewed deadline-only facts, deliberately separate from application windows."""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path
from typing import Literal

from pydantic import AnyHttpUrl, Field

from .discovery import same_official_domain
from .intakes import parse_intake_details
from .io import read_json, write_json
from .models import DataModel
from .paths import APPLICANT_CATEGORIES_PATH, PROGRAMS_PATH, ROOT, UNIVERSITIES_PATH
from .reviewed_observations import reviewed_partner_deadline

REVIEWED_DEADLINES_PATH = ROOT / "data" / "reviewed-deadlines.json"


class DeadlineEvidence(DataModel):
    source_url: AnyHttpUrl = Field(alias="sourceUrl")
    excerpt: str = Field(min_length=10)


class DeadlineRestriction(DeadlineEvidence):
    """Reviewed eligibility or route qualification for this specific round."""

    en: str = Field(min_length=2, max_length=160)
    zh: str = Field(min_length=2, max_length=90)


class ReviewedDeadline(DataModel):
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")
    university_id: str = Field(alias="universityId")
    programme_id: str = Field(alias="programmeId")
    intake: str = Field(min_length=4)
    round: str = Field(min_length=1)
    applicant_categories: list[str] = Field(alias="applicantCategories", min_length=1)
    closes_at: date = Field(alias="closesAt")
    deadline_semantics: Literal["on", "before"] = Field(
        default="on", alias="deadlineSemantics"
    )
    opens_at: None = Field(default=None, alias="opensAt")
    data_status: Literal["deadline-only"] = Field(
        default="deadline-only", alias="dataStatus"
    )
    application_url: AnyHttpUrl | None = Field(default=None, alias="applicationUrl")
    source_url: AnyHttpUrl = Field(alias="sourceUrl")
    verified_at: date = Field(alias="verifiedAt")
    reviewed_by: str = Field(alias="reviewedBy", min_length=1)
    evidence: list[DeadlineEvidence] = Field(min_length=1)
    restriction: DeadlineRestriction | None = None


def validate_reviewed_deadlines(payload, universities, programmes, categories):
    errors = []
    schools = {item["id"]: item for item in universities}
    programmes = {item["id"]: item for item in programmes}
    category_ids = {item["id"] for item in categories}
    seen = set()
    seen_scopes = set()
    if not isinstance(payload, dict) or not isinstance(payload.get("deadlines"), list):
        return ["reviewed deadlines must contain a deadlines list"]
    for item in payload["deadlines"]:
        try:
            record = ReviewedDeadline.model_validate(item)
        except ValueError as exc:
            errors.append(f"reviewed deadline: {exc}")
            continue
        label = record.id
        try:
            parse_intake_details(record.intake)
        except ValueError as exc:
            errors.append(f"{label}: {exc}")
        if label in seen:
            errors.append(f"{label}: duplicate deadline")
        seen.add(label)
        scope = (
            record.programme_id,
            record.intake.strip().casefold(),
            record.round.strip().casefold(),
            tuple(sorted(record.applicant_categories)),
        )
        if scope in seen_scopes:
            errors.append(f"{label}: duplicate or conflicting deadline scope")
        seen_scopes.add(scope)
        school = schools.get(record.university_id)
        programme = programmes.get(record.programme_id)
        if (
            not school
            or not programme
            or programme["universityId"] != record.university_id
        ):
            errors.append(f"{label}: unknown or mismatched school/programme")
            continue
        urls = [str(record.source_url), *(str(e.source_url) for e in record.evidence)]
        if route := record.application_url:
            if (
                route.scheme != "https"
                or route.username
                or route.password
                or route.port != 443
            ):
                errors.append(f"{label}: invalid application route")
            urls.append(str(route))
        if limit := record.restriction:
            urls.append(str(limit.source_url))
            if not all(v.strip() for v in (limit.en, limit.zh, limit.excerpt)):
                errors.append(f"{label}: incomplete eligibility restriction")
        if any(
            not same_official_domain(url, school["officialDomains"]) for url in urls
        ) and not reviewed_partner_deadline(item):
            errors.append(f"{label}: evidence must use official university domains")
        if str(record.source_url) not in [str(e.source_url) for e in record.evidence]:
            errors.append(f"{label}: deadline source has no evidence")
        if not set(record.applicant_categories) <= category_ids:
            errors.append(f"{label}: unknown applicant category")
        if record.verified_at > date.today() or not record.reviewed_by.strip():
            errors.append(f"{label}: invalid verification date or reviewer")
    return errors


def explicit_hk_cutoff(record: dict) -> bool:
    """Check the final application column, never the neighbouring interview date."""
    if record.get("deadlineSemantics", "on") != "on":
        return False
    passages = [
        " ".join(e["excerpt"].split())
        for e in record.get("evidence", [])
        if e["sourceUrl"] == record["sourceUrl"]
    ]
    if len(passages) != 1:
        return False
    day = date.fromisoformat(record["closesAt"])
    stamp = r"[A-Z][a-z]{2} \d{1,2} 20\d{2}"
    return bool(
        re.fullmatch(
            r"Application Deadline \(23:59 HK Time\) Interview Notification By\* "
            + "".join(rf"Phase 0 {n} {stamp} {stamp} " for n in range(1, 4))
            + rf"Phase 0 4 {day:%b} 0?{day.day} {day.year} {stamp}",
            passages[0],
        )
    )


def deadline_scope(record: dict) -> tuple:
    return (
        record["intake"].strip().casefold(),
        record["round"].strip().casefold(),
        tuple(sorted(record["applicantCategories"])),
    )


def deadline_only_records(
    reviewed: list[dict],
    applications: list[dict],
    *,
    trust_statuses: dict[str, str] | None = None,
) -> list[dict]:
    """Keep reviewed evidence on disk, but retire it from the board and counts
    when a full official window covers the same programme, cycle and route.
    A broader group or institution rule cannot replace a course-specific date.
    """
    # A quarantined window cannot corroborate its opening. A *newer*
    # independent deadline review may still establish the closing date.
    # Never resurrect an older deadline when a later full window goes stale.
    complete = set()
    quarantined = {}
    for row in applications:
        if (
            row.get("scopeType") != "programme"
            or not row.get("opensAt")
            or not row.get("closesAt")
        ):
            continue
        key = (row["universityId"], row["scopeId"], deadline_scope(row))
        if (
            trust_statuses is None
            or not row.get("verifiedAt")
            or trust_statuses.get(row["id"], "current") == "current"
        ):
            complete.add(key)
        else:
            quarantined[key] = max(quarantined.get(key, ""), row["verifiedAt"])
    visible = []
    for row in reviewed:
        key = (row["universityId"], row["programmeId"], deadline_scope(row))
        if key not in complete and row["verifiedAt"] > quarantined.get(key, ""):
            visible.append(row)
    return visible


def load_reviewed_deadlines(path: Path | None = None):
    payload = read_json(path or REVIEWED_DEADLINES_PATH)
    errors = validate_reviewed_deadlines(
        payload,
        read_json(UNIVERSITIES_PATH)["universities"],
        read_json(PROGRAMS_PATH)["programs"],
        read_json(APPLICANT_CATEGORIES_PATH)["categories"],
    )
    if errors:
        raise ValueError("\n".join(errors))
    return payload


def approve_deadline_file(draft_path: Path, reviewer: str):
    """Explicit reviewer action only; discovery adapters never call this."""
    return approve_deadline(read_json(draft_path), reviewer)


def approve_deadline(draft: dict, reviewer: str):
    return approve_deadlines([draft], reviewer)[0]


def approve_deadlines(drafts: list[dict], reviewer: str) -> list[dict]:
    """Validate every reviewed fact and the resulting collection before writing once."""
    if not drafts:
        raise ValueError("No deadlines supplied")
    records = [
        ReviewedDeadline.model_validate({**draft, "reviewedBy": reviewer}).model_dump(
            mode="json", by_alias=True
        )
        for draft in drafts
    ]
    payload = load_reviewed_deadlines()
    for record in records:
        if record["applicationUrl"] is None:
            del record["applicationUrl"]
        if record["restriction"] is None:
            del record["restriction"]
    existing_ids = {item["id"] for item in payload["deadlines"]}
    if any(record["id"] in existing_ids for record in records):
        raise ValueError(
            "Deadline already exists; review changes explicitly before replacing it"
        )
    payload["deadlines"].extend(records)
    errors = validate_reviewed_deadlines(
        payload,
        read_json(UNIVERSITIES_PATH)["universities"],
        read_json(PROGRAMS_PATH)["programs"],
        read_json(APPLICANT_CATEGORIES_PATH)["categories"],
    )
    if errors:
        raise ValueError("\n".join(errors))
    write_json(REVIEWED_DEADLINES_PATH, payload)
    return records
