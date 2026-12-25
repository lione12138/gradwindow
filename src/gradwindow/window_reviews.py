"""Reviewed exclusions and prerequisites for individual published observations."""

from __future__ import annotations

import hashlib
import json
from datetime import date
from typing import Literal

from pydantic import AnyHttpUrl, Field

from .discovery import same_official_domain
from .io import read_json
from .models import DataModel
from .paths import OPS_DIR, UNIVERSITIES_PATH

PATH = OPS_DIR / "window-reviews.json"


class Prerequisite(DataModel):
    text: str = Field(min_length=1)
    text_zh: str = Field(alias="textZh", min_length=1)
    short_text: str = Field(alias="shortText", min_length=1)
    short_text_zh: str = Field(alias="shortTextZh", min_length=1)
    source_url: AnyHttpUrl = Field(alias="sourceUrl")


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


def observation_fingerprint(record: dict) -> str:
    # A routine refresh of verifiedAt alone cannot clear a review.
    values = {key: value for key, value in record.items() if key != "verifiedAt"}
    return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()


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
            or not same_official_domain(str(r.source_url), schools[r.university_id])
            or (r.action == "prerequisite") != bool(r.prerequisite)
            or (r.prerequisite and r.prerequisite.source_url != r.source_url)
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
