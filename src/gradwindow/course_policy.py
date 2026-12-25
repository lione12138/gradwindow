"""Review relative application rules without creating dated records."""

from __future__ import annotations

import hashlib
import json
from datetime import date, timedelta
from typing import Literal

from pydantic import AnyHttpUrl, Field

from .deadline_review import evidence_status
from .discovery import same_official_domain
from .io import read_json
from .models import DataModel
from .paths import PROGRAMME_CANDIDATES_PATH

Disposition = Literal[
    "guidance", "not-offered", "exception", "check-source", "separate-deadline"
]


class CourseRule(DataModel):
    university_id: str = Field(alias="universityId")
    programme_id: str = Field(alias="programmeId")
    source_url: AnyHttpUrl = Field(alias="sourceUrl")
    basis: Literal["general-calendar", "relative-year"]
    fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    decisions: dict[str, Disposition] = Field(min_length=1)
    excerpt: str = Field(min_length=10)
    text: str | None = Field(default=None, min_length=1)
    text_zh: str | None = Field(default=None, alias="textZh", min_length=1)
    verified_at: date = Field(alias="verifiedAt")
    review_through: date = Field(alias="reviewThrough")
    reviewed_by: str = Field(alias="reviewedBy", min_length=1)


def policy_scope(window):
    return window["intake"] + " | " + ", ".join(sorted(window["applicantCategories"]))


def policy_key(candidate):
    """A policy describes the whole course. Pin *all* routes and exceptions."""
    content = [
        candidate["programme"],
        candidate.get("policyContext"),
        candidate.get("evidenceExcerpt"),
        sorted(json.dumps(w, sort_keys=True) for w in candidate["windows"]),
    ]
    return hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()


def _check(rule, candidate, domains, today):
    if (
        not candidate
        or candidate.get("evidenceStale")
        or candidate.get("status") != "pending"
        or candidate["universityId"] != rule.university_id
        or candidate["programme"]["sourceUrl"] != str(rule.source_url)
        or not candidate["windows"]
    ):
        return "not-reobserved"
    if policy_key(candidate) != rule.fingerprint:
        return "changed"
    if not rule.verified_at <= today <= rule.review_through:
        return "expired" if today > rule.review_through else "not-yet-reviewed"
    scopes = set()
    context = candidate.get("policyContext") or {}
    for window in candidate["windows"]:
        if (
            window.get("opensAt") is not None
            or window.get("opensAtBasis") != "missing"
            or not window.get("deadlineEvidence")
            or evidence_status(candidate, window, domains) != rule.basis
        ):
            return "changed"
        if window["closesAt"] < rule.verified_at.isoformat():
            continue
        key = policy_scope(window)
        if key in scopes:
            return "ambiguous"
        scopes.add(key)
        decision = rule.decisions.get(key)
        if decision not in {"guidance", "exception"}:
            continue
        if key not in context.get("offered", []) or not context.get("instructions"):
            return "scope-unconfirmed"
        if rule.basis == "relative-year":
            proof = window["deadlineEvidence"]
            if (
                proof["sourceUrl"] != str(rule.source_url)
                or proof["excerpt"] not in rule.excerpt
            ):
                return "scope-unconfirmed"
        elif decision == "guidance" and not any(
            window["intake"].startswith(f"Semester {n} ")
            for n in context.get("standard", [])
        ):
            return "scope-unconfirmed"
    return "current" if scopes == set(rule.decisions) else "incomplete"


def course_rules(rules, schools, programmes, today, *, candidates=None):
    """Return public advice and an independent recheck list for the maintenance job."""
    if not rules:
        return {}, {}
    if candidates is None:
        candidates = read_json(PROGRAMME_CANDIDATES_PATH)["items"]
    indexed = {}
    for c in candidates:
        if c.get("type") == "known-programme-window-guidance":
            pid = c["programme"]["id"]
            indexed[pid] = None if pid in indexed else c
    guidance, checks = {}, {}
    for rule in rules:
        pid = rule.programme_id
        uid = rule.university_id
        domains = schools.get(uid, {}).get("officialDomains", [])
        public = bool({"guidance", "exception"}.intersection(rule.decisions.values()))
        if (
            pid in checks
            or programmes.get(pid, {}).get("universityId") != uid
            or rule.source_url.scheme != "https"
            or rule.source_url.username is not None
            or not same_official_domain(str(rule.source_url), domains)
            or rule.verified_at > date.today()
            or not rule.verified_at
            <= rule.review_through
            <= rule.verified_at + timedelta(days=31)
            or bool(rule.text) != public
            or bool(rule.text_zh) != public
        ):
            raise ValueError(f"{pid}: invalid course policy review")
        candidate = indexed.get(pid)
        state = _check(rule, candidate, domains, today)
        if programmes[pid].get("admissionStatus") == "paused":
            state = "paused"
        checks[pid] = {
            "status": state,
            "reviewThrough": rule.review_through.isoformat(),
            "sourceUrl": str(rule.source_url),
            "decisions": rule.decisions,
        }
        if state != "current" or not public:
            continue
        guidance[pid] = {
            "kind": rule.basis,
            "sourceUrl": str(rule.source_url),
            "text": rule.text,
            "textZh": rule.text_zh,
            "verifiedAt": rule.verified_at.isoformat(),
            "reviewThrough": rule.review_through.isoformat(),
        }
    return guidance, checks
