"""Review old directory entries without changing their historical application IDs."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import AnyHttpUrl, Field

from .discovery import same_official_domain
from .io import read_json
from .models import DataModel
from .paths import OPS_DIR, PROGRAMS_PATH, UNIVERSITIES_PATH

PATH = OPS_DIR / "catalogue-reviews.json"


class Evidence(DataModel):
    source_url: AnyHttpUrl = Field(alias="sourceUrl")
    excerpt: str = Field(min_length=5)


class CatalogueReview(DataModel):
    programme_id: str = Field(alias="programmeId")
    source_url: AnyHttpUrl = Field(alias="sourceUrl")
    kind: Literal["redirect", "replacement", "removed-option", "check-source"]
    target_id: str | None = Field(default=None, alias="targetId")
    target_url: AnyHttpUrl | None = Field(default=None, alias="targetUrl")
    cycle_year: int = Field(alias="cycleYear", ge=2000)
    evidence: list[Evidence] = Field(min_length=1)
    checked_on: date = Field(alias="checkedOn")
    recheck_on: date = Field(alias="recheckOn")
    reviewed_by: str = Field(alias="reviewedBy", min_length=1)


def catalogue_reviews(path=PATH):
    reviews = [CatalogueReview.model_validate(x) for x in read_json(path)["reviews"]]
    programmes = {p["id"]: p for p in read_json(PROGRAMS_PATH)["programs"]}
    schools = {s["id"]: s for s in read_json(UNIVERSITIES_PATH)["universities"]}
    result = {}
    for r in reviews:
        pid = r.programme_id
        course = programmes.get(pid, {})
        uid = course.get("universityId")
        target = programmes.get(r.target_id, {})
        redirects = r.kind in {"redirect", "replacement"}
        urls = [r.source_url, *[e.source_url for e in r.evidence]]
        if r.target_url:
            urls.append(r.target_url)
        if (
            pid in result
            or not course
            or str(r.source_url) != course["sourceUrl"]
            or r.checked_on > date.today()
            or r.recheck_on <= r.checked_on
            or not all(
                u.scheme == "https"
                and u.username is None
                and same_official_domain(str(u), schools[uid]["officialDomains"])
                for u in urls
            )
            or bool(r.target_id) != redirects
            or bool(r.target_url) != redirects
            or (
                redirects
                and (
                    target.get("universityId") != uid
                    or target.get("sourceUrl") != str(r.target_url)
                )
            )
            or (
                r.kind == "replacement"
                and not any(str(r.cycle_year) in e.excerpt for e in r.evidence)
            )
        ):
            raise ValueError(f"{pid}: invalid catalogue review")
        result[pid] = r
    if any(r.target_id in result for r in reviews):
        raise ValueError("A catalogue replacement cannot point to another legacy entry")
    return result


def visible_programmes(programmes, reviews, today):
    """Filter the current directory only. No award, window or evidence is transferred."""
    return [
        p
        for p in programmes.values()
        if not (
            (r := reviews.get(p["id"]))
            and r.checked_on <= today <= r.recheck_on
            and r.kind != "check-source"
            and (
                not r.target_id
                or (
                    r.target_id in programmes
                    and programmes[r.target_id].get("admissionStatus") != "paused"
                )
            )
        )
    ]
