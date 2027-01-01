"""Reviewed exclusions and prerequisites for individual published observations."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import AnyHttpUrl, Field

from .discovery import same_official_domain
from .io import read_json
from .models import DataModel
from .paths import OPS_DIR, UNIVERSITIES_PATH
from .reviewed_observations import joint_source, observation_fingerprint

PATH = OPS_DIR / "window-reviews.json"


class Prerequisite(DataModel):
    text: str = Field(min_length=1)
    text_zh: str = Field(alias="textZh", min_length=1)
    short_text: str = Field(alias="shortText", min_length=1)
    short_text_zh: str = Field(alias="shortTextZh", min_length=1)
    source_url: AnyHttpUrl = Field(alias="sourceUrl")


class Replacement(DataModel):
    """An independently reviewed successor. Never grants trust to the old row."""

    id: str = Field(min_length=1)
    kind: Literal["window", "deadline-only"]
    fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")


class ObservationReview(DataModel):
    record_id: str = Field(alias="recordId")
    fingerprint: str = Field(pattern="^[0-9a-f]{64}$")
    university_id: str = Field(alias="universityId")
    action: Literal["hold", "no-prediction", "prerequisite"]
    reason: str = Field(min_length=8)
    source_url: AnyHttpUrl = Field(alias="sourceUrl")
    reviewed_by: str = Field(alias="reviewedBy", min_length=1)
    verified_at: date = Field(alias="verifiedAt")
    recheck_on: date = Field(alias="recheckOn")
    prerequisite: Prerequisite | None = None
    replacement: Replacement | None = None

    @property
    def blocks_prediction(self) -> bool:
        return self.action in {"hold", "no-prediction"}


def window_reviews(applications: list[dict], path=PATH) -> dict[str, ObservationReview]:
    payload = read_json(path, {"reviews": []})
    schools = {
        x["id"]: x["officialDomains"]
        for x in read_json(UNIVERSITIES_PATH)["universities"]
    }
    active = {}
    by_id = {x["id"]: x for x in applications}
    seen = set()
    for row in payload["reviews"]:
        r = ObservationReview.model_validate(row)
        if (
            r.record_id in seen
            or r.verified_at > date.today()
            or r.recheck_on <= r.verified_at
            or r.source_url.scheme != "https"
            or r.source_url.username is not None
            or not (
                same_official_domain(str(r.source_url), schools[r.university_id])
                or joint_source(
                    r.record_id, r.university_id, str(r.source_url), r.fingerprint
                )
            )
            or (r.action == "prerequisite") != bool(r.prerequisite)
            or (r.prerequisite and r.prerequisite.source_url != r.source_url)
            or (
                r.replacement
                and (r.action != "hold" or r.replacement.id == r.record_id)
            )
        ):
            raise ValueError(f"Invalid window review for {r.record_id}")
        seen.add(r.record_id)
        record = by_id.get(r.record_id)
        if (
            record
            and record.get("universityId") == r.university_id
            and observation_fingerprint(record) == r.fingerprint
        ):
            active[r.record_id] = r
    return active


def reviewed_replacements(
    applications, deadlines, trust, reviews, failed_deadlines, monitors
):
    """Resolve signed-off holds for maintenance only, after running the public audit.

    A replacement can correct the intake, audience or programme name. Both
    observations are bound in full. Only the original round and cutoff can
    be retired by this mechanism. Never infer a link from matching dates.
    """
    windows = {r["id"]: r for r in applications}
    visible = {r["id"]: r for r in deadlines}
    matched = {}
    for key, review in reviews.items():
        ref = review.replacement
        if not ref or review.action != "hold" or trust.get(key) != "needs-review":
            continue
        old = windows.get(key)
        if not old or observation_fingerprint(old) != review.fingerprint:
            continue
        if ref.kind == "window":
            target = windows.get(ref.id)
            source = monitors.get(ref.id, {})
            if (
                trust.get(ref.id) != "current"
                or source.get("status") != "ok"
                or not source.get("contentHash")
                or any(
                    source.get(flag)
                    for flag in (
                        "changed",
                        "changeDetected",
                        "pendingContentHash",
                        "truncated",
                    )
                )
            ):
                continue
        else:
            target = visible.get(ref.id)
            if ref.id in failed_deadlines:
                continue
        if (
            target
            and target["universityId"] == old["universityId"] == review.university_id
            and target["round"] == old["round"]
            and target["closesAt"] == old["closesAt"]
            and target.get("deadlineSemantics", "on")
            == old.get("deadlineSemantics", "on")
            and observation_fingerprint(target) == ref.fingerprint
        ):
            matched[key] = {"kind": ref.kind, "id": ref.id}
    return matched
