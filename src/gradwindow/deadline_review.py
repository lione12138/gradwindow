"""Shortlist and explicitly review known programmes missing an opening date."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from .discovery import same_official_domain
from .intakes import parse_intake_details
from .io import read_json, write_json
from .paths import (
    APPLICANT_CATEGORIES_PATH,
    APPLICATIONS_PATH,
    OPS_DIR,
    PROGRAMME_CANDIDATES_PATH,
    PROGRAMS_PATH,
    UNIVERSITIES_PATH,
)
from .reviewed_deadlines import (
    ReviewedDeadline,
    approve_deadlines,
    deadline_scope,
    explicit_hk_cutoff,
    load_reviewed_deadlines,
)

NOTES_PATH = OPS_DIR / "deadline-review-notes.json"


def _binding(candidate, window, proof):
    # Seal one observation independently of neighbouring rounds and scan time.
    fields = {k: v for k, v in window.items() if k != "deadlineEvidence"}
    passage = {k: v for k, v in proof.items() if k != "fingerprint"}
    return hashlib.sha256(
        json.dumps(
            [candidate["universityId"], candidate["programme"], fields, passage],
            sort_keys=True,
        ).encode()
    ).hexdigest()


def bind_deadline_evidence(candidate, window, observation):
    proof = {
        "basis": observation.basis,
        "sourceUrl": observation.source_url,
        "excerpt": " ".join(observation.excerpt.split()),
        "dateText": " ".join(observation.date_text.split()),
    }
    proof["fingerprint"] = _binding(candidate, window, proof)
    window["deadlineEvidence"] = proof


def _explicit_intake(label, excerpt):
    # An academic year can identify the start or end year of a named term.
    match = re.fullmatch(r"([A-Za-z]+) (20\d{2})", label)
    if not match:
        return False
    term, year = match.groups()
    aliases = {
        "Autumn": "(?:Autumn|Fall)",
        "September": "Sep(?:t|tember)?",
        "August": "Aug(?:ust)?",
    }
    name = aliases.get(term, term)
    if term in {"Winter", "Spring", "Summer"}:
        name += rf"(?: {int(year) - 1}-| )"
    else:
        name += " "
    return bool(
        re.search(rf"\b{name}{year}\b", excerpt, re.I)
        or re.search(rf"\bExpected Programme Start Date {year} {term}\b", excerpt, re.I)
    )


def evidence_status(candidate, window, domains):
    """A course-level label must never override a more specific observation."""
    if candidate.get("evidenceStale"):
        return "not-reobserved"
    legacy = (candidate.get("discoveryEvidence") or {}).get("evidenceQuality")
    if "deadlineEvidence" not in window:
        return legacy or "missing-evidence"
    if legacy and legacy != "official-full-text":
        return "insufficient-source"
    proof = window["deadlineEvidence"]
    if not isinstance(proof, dict) or proof.get("fingerprint") != _binding(
        candidate, window, proof
    ):
        return "changed-evidence"
    url = proof["sourceUrl"]
    if (
        urlsplit(url).scheme != "https"
        or urlsplit(url).username is not None
        or not same_official_domain(url, domains)
    ):
        return "unconfirmed-source"
    text, token = proof["excerpt"], proof["dateText"]
    if not token or token not in text:
        return "missing-passage"
    if proof["basis"] != "exact":
        return (
            proof["basis"]
            if proof["basis"]
            in {
                "general-calendar",
                "relative-year",
                "missing-year",
                "intake-unconfirmed",
                "academic-year-only",
                "scope-unconfirmed",
            }
            else "unknown-basis"
        )
    if url != window.get("sourceUrl"):
        return "unconfirmed-source"
    try:
        day = date.fromisoformat(window["closesAt"])
    except (ValueError, KeyError, TypeError):
        return "invalid-date"
    if (
        not re.fullmatch(
            r"(?:[A-Za-z]+ \d{1,2},? |\d{1,2} [A-Za-z]+ )20\d\d|20\d\d-\d\d-\d\d", token
        )
        or not _mentions_deadline(token, day)
        or not _mentions_deadline(text, day)
    ):
        return "unconfirmed-date"
    if not _explicit_intake(window.get("intake", ""), text):
        return "intake-unconfirmed"
    return "official-full-text"


def _categories(window):
    # Legacy UK adapters used shortened labels. Only normalize the explicit
    # international route. A home fee status need not be a domestic student.
    if window.get("applicantCategories") == ["international"] and window.get(
        "round"
    ) in {"International applicants", "Overseas applicants"}:
        return {**window, "applicantCategories": ["international-students"]}
    return window


def _eligible(window, today, domains, categories):
    if window.get("opensAt") is not None or window.get("opensAtBasis") != "missing":
        return False
    try:
        closes = date.fromisoformat(window["closesAt"])
    except (KeyError, TypeError, ValueError):
        return False
    semantics = window.get("deadlineSemantics", "on")
    applicants = window.get("applicantCategories")
    return (
        window["closesAt"] == closes.isoformat()
        and (closes > today or (closes == today and semantics == "on"))
        and semantics in {"on", "before"}
        and bool(window.get("intake"))
        and window["intake"].casefold() != "varies by programme"
        and bool(window.get("round"))
        and bool(applicants)
        and set(applicants) <= categories
        and same_official_domain(window.get("sourceUrl") or "", domains)
    )


def _intake_blocker(window):
    # A January deadline alone doesn't identify the year of a fall intake.
    label = window["intake"]
    try:
        intake = parse_intake_details(label)
    except ValueError:
        return "Missing intake cycle year"
    if re.fullmatch(r"[A-Za-z]+\s+20\d{2}", label.strip()):
        month = intake["startMonth"]
        # Do not turn a season into a guessed start day.
        if (
            month
            and label.split()[0].lower() == date(2000, month, 1).strftime("%B").lower()
        ):
            if window["closesAt"][:7] > f"{intake['cycleYear']}-{month:02d}":
                return "Deadline later than named intake month"
    return None


def _draft(candidate, window):
    # Bind the draft to the precise observation. A replacement observation
    # must be reviewed again even if its programme ID is unchanged.
    identity = json.dumps(
        [candidate["id"], candidate.get("detectedAt"), window], sort_keys=True
    )
    token = hashlib.sha256(identity.encode()).hexdigest()[:16]
    pid = candidate["programme"]["id"]
    return {
        "id": f"{pid}-deadline-{token}",
        "universityId": candidate["universityId"],
        "programmeId": pid,
        "intake": window["intake"],
        "round": window["round"],
        "applicantCategories": sorted(window["applicantCategories"]),
        "closesAt": window["closesAt"],
        "deadlineSemantics": window.get("deadlineSemantics", "on"),
        "opensAt": None,
        "dataStatus": "deadline-only",
        "sourceUrl": window["sourceUrl"],
    }


def _follow_up_key(candidate, row):
    # Observation IDs change on every scan. Reuse context only for identical
    # facts and evidence. Approval always requires the current observation ID.
    facts = {k: v for k, v in row["draft"].items() if k != "id"}
    evidence = candidate.get("discoveryEvidence") or {}
    identity = json.dumps(
        [
            facts,
            row["programmeUrl"],
            candidate.get("evidenceExcerpt"),
            evidence.get("reviewContentHash")
            or evidence.get("documentHash")
            or row.get("deadlineEvidence", {}).get("fingerprint"),
        ],
        sort_keys=True,
    )
    return hashlib.sha256(identity.encode()).hexdigest()


def _supplemental_review(candidate, window, quality, reviewed, notes, today):
    """Relate weak catalogue rows to separate reviews without authorizing a date."""
    if quality not in {
        "missing-year",
        "academic-year-only",
        "intake-unconfirmed",
        "scope-unconfirmed",
    }:
        return {}
    proof = window.get("deadlineEvidence")
    if not proof or not window.get("round") or not window.get("applicantCategories"):
        return {}
    pid = candidate["programme"]["id"]
    scope = deadline_scope(window)
    # A yearless overview can corroborate a reviewed date but cannot supply
    # its month of entry. Require a unique review citing this catalogue row.
    if quality == "missing-year":
        matches = [
            r
            for (program, key), r in reviewed.items()
            if program == pid
            and key[1:] == scope[1:]
            and r["closesAt"] == window["closesAt"]
            and r["universityId"] == candidate["universityId"]
            and any(
                e["sourceUrl"] == proof["sourceUrl"]
                and e["excerpt"] == proof["excerpt"]
                for e in r["evidence"]
            )
        ]
    else:
        legacy_domestic = (
            quality == "intake-unconfirmed"
            and candidate["universityId"] == "the-university-of-melbourne"
            and window.get("applicantCategories") == ["domestic"]
        )
        if legacy_domestic:
            scope = (*scope[:2], ("domestic-students",))
        record = reviewed.get((pid, scope))
        quotes = {
            e["excerpt"]
            for e in (record or {}).get("evidence", [])
            if e["sourceUrl"] == proof["sourceUrl"]
        }
        # The programme's own table can explicitly include the closing day
        # where the directory used generic "before" wording. Only relate an
        # independent review of this exact observation, never infer a cutoff.
        if (
            quality == "scope-unconfirmed"
            and record
            and record["id"] == _draft(candidate, window)["id"]
            and record["universityId"] == candidate["universityId"]
            and record["closesAt"] == window["closesAt"]
            and window.get("deadlineSemantics") == "before"
            and proof["excerpt"] in quotes
            and record["sourceUrl"] != proof["sourceUrl"]
            and explicit_hk_cutoff(record)
        ):
            return {
                "reviewedId": record["id"],
                "reviewedIntake": record["intake"],
                "reviewedSemantics": "on",
            }
        matches = (
            [record]
            if (
                record
                and record["universityId"] == candidate["universityId"]
                and record["sourceUrl"] == window["sourceUrl"]
                and record["closesAt"] == window["closesAt"]
                and (quality == "academic-year-only" or proof["excerpt"] in quotes)
                and (
                    not legacy_domestic
                    or any("considered a domestic student" in s for s in quotes)
                )
            )
            else []
        )
    if len(matches) == 1 and matches[0].get("deadlineSemantics", "on") == window.get(
        "deadlineSemantics", "on"
    ):
        return {"reviewedId": matches[0]["id"], "reviewedIntake": matches[0]["intake"]}
    key = proof["fingerprint"]
    details = {"observationId": _draft(candidate, window)["id"], "reviewKey": key}
    if note := notes.get(key):
        details["followUp"] = {**note, "due": note["recheckOn"] <= today.isoformat()}
    return details


def review_queue(
    *,
    today: date,
    university_id: str | None = None,
    include_reviewed: bool = False,
    evidence_audit: list | None = None,
) -> list[dict]:
    """Return unpublished facts; never change candidates or public datasets."""
    schools = {s["id"]: s for s in read_json(UNIVERSITIES_PATH)["universities"]}
    programmes = {p["id"]: p for p in read_json(PROGRAMS_PATH)["programs"]}
    categories = {c["id"] for c in read_json(APPLICANT_CATEGORIES_PATH)["categories"]}
    published = defaultdict(set)
    for record in read_json(APPLICATIONS_PATH)["applications"]:
        uid, kind = record["universityId"], record["scopeType"]
        key = uid if kind == "institution" else record["scopeId"]
        published[uid, kind, key].add(deadline_scope(record))
    reviewed = {
        (r["programmeId"], deadline_scope(r)): r
        for r in load_reviewed_deadlines()["deadlines"]
    }

    notes = read_json(NOTES_PATH, {})
    rows = {}
    conflicts = set()
    for candidate in read_json(PROGRAMME_CANDIDATES_PATH)["items"]:
        uid = candidate.get("universityId")
        pid = (candidate.get("programme") or {}).get("id")
        programme = programmes.get(pid)
        if (
            (university_id is not None and uid != university_id)
            or uid not in schools
            or candidate.get("status") != "pending"
            or candidate.get("type") != "known-programme-window-guidance"
            or not programme
            or programme["universityId"] != uid
            or programme.get("admissionStatus") == "paused"
        ):
            continue
        group = programme.get("programmeGroupId")
        for original in candidate.get("windows", []):
            quality = evidence_status(
                candidate, original, schools[uid]["officialDomains"]
            )
            if (
                evidence_audit is not None
                and not original.get("opensAt")
                and (original.get("closesAt") or "") >= today.isoformat()
                and ("deadlineEvidence" in original or quality != "official-full-text")
            ):
                evidence_audit.append(
                    {
                        "universityId": uid,
                        "programmeId": pid,
                        "status": quality,
                        "sourceUrl": original.get("sourceUrl"),
                        "intake": original.get("intake"),
                        "round": original.get("round"),
                        "closesAt": original["closesAt"],
                        "deadlineSemantics": original.get("deadlineSemantics", "on"),
                        "applicantCategories": original.get("applicantCategories", []),
                        **_supplemental_review(
                            candidate, original, quality, reviewed, notes, today
                        ),
                    }
                )
            if quality != "official-full-text":
                continue
            window = _categories(original)
            if (
                not window.get("intake")
                or not window.get("round")
                or not window.get("applicantCategories")
            ):
                continue
            scope = deadline_scope(window)
            key = (pid, scope)
            previous = reviewed.get(key)
            # Compare a newly shortened deadline even when it has already passed.
            check_past = (
                include_reviewed
                and previous
                and previous["closesAt"] >= today.isoformat()
            )
            if not _eligible(
                window,
                date.min if check_past else today,
                schools[uid]["officialDomains"],
                categories,
            ):
                continue
            if (
                scope in published[uid, "programme", pid]
                or scope in published[uid, "institution", uid]
                or scope in published[uid, "programme-group", group]
            ):
                continue
            if key in reviewed and not include_reviewed:
                continue
            draft = _draft(candidate, window)
            if key in rows and rows[key]["draft"] != draft:
                conflicts.add(key)
                continue
            rows[key] = {
                "candidateId": candidate["id"],
                "programme": programme["name"],
                "programmeUrl": programme["sourceUrl"],
                "detectedAt": candidate.get("detectedAt"),
                "draft": draft,
            }
            if reason := _intake_blocker(window):
                rows[key]["reviewBlocker"] = reason
            row = rows[key]
            if "deadlineEvidence" in original:
                row["deadlineEvidence"] = original["deadlineEvidence"]
            row["reviewKey"] = _follow_up_key(candidate, row)
            row["applicationUrl"] = candidate["programme"].get("applicationUrl")
            row["sourceFingerprint"] = source_fingerprint(candidate, original)
            if previous:
                row["reviewedId"] = previous["id"]
                previous = {"deadlineSemantics": "on", **previous}
                changes = {
                    field: previous[field]
                    for field in ("closesAt", "deadlineSemantics", "sourceUrl")
                    if previous[field] != draft[field]
                }
                if changes:
                    row["previousValues"] = changes
            if note := notes.get(row["reviewKey"]):
                row["followUp"] = {
                    **note,
                    "due": note["recheckOn"] <= today.isoformat(),
                }

    return sorted(
        (row for key, row in rows.items() if key not in conflicts),
        key=lambda row: (row["draft"]["closesAt"], row["draft"]["id"]),
    )


def source_fingerprint(candidate: dict, window: dict) -> str:
    """Bind an opening review to the source material, independent of scan time."""
    evidence = candidate.get("discoveryEvidence") or {}
    return hashlib.sha256(
        json.dumps(
            [
                candidate["universityId"],
                candidate["programme"],
                window,
                candidate.get("admissionRoute"),
                candidate.get("evidenceExcerpt"),
                evidence,
            ],
            sort_keys=True,
        ).encode()
    ).hexdigest()


def note_reviews(items: list[dict], reviewer: str, *, today: date) -> None:
    """Record unresolved questions without altering or hiding any observation."""
    if not isinstance(items, list) or not items or not reviewer.strip():
        raise ValueError("Expected a non-empty note list and a reviewer")
    schools = {
        s["id"]: s["officialDomains"]
        for s in read_json(UNIVERSITIES_PATH)["universities"]
    }
    audit = []
    queue = {
        row["draft"]["id"]: row
        for row in review_queue(today=today, evidence_audit=audit)
    }
    # Notes only. Weak observations never enter the approval queue.
    for row in audit:
        if "observationId" in row:
            queue[row["observationId"]] = {"draft": row, "reviewKey": row["reviewKey"]}
    notes = read_json(NOTES_PATH, {})
    for item in items:
        row = queue.pop(item["id"], None)
        if not row:
            raise ValueError(f"Stale or duplicate observation: {item['id']}")
        draft = row["draft"]
        reason = item["reason"].strip()
        url = item["sourceUrl"].strip()
        if not reason or not same_official_domain(url, schools[draft["universityId"]]):
            raise ValueError(f"Expected a reason and an official URL for {item['id']}")
        cutoff = date.fromisoformat(draft["closesAt"])
        if draft["deadlineSemantics"] == "before":
            cutoff -= timedelta(days=1)
        recheck = min(today + timedelta(days=7), cutoff - timedelta(days=1))
        notes[row["reviewKey"]] = {
            "programmeId": draft["programmeId"],
            "reason": reason,
            "sourceUrl": url,
            "reviewer": reviewer.strip(),
            "checkedOn": today.isoformat(),
            "recheckOn": max(today, recheck).isoformat(),
        }
    write_json(NOTES_PATH, notes)


def _mentions_deadline(excerpt: str, deadline: date) -> bool:
    # Only unambiguous dates qualify here. Other languages and date formats
    # still have the separate manual approve-deadline workflow.
    number = deadline.day
    suffix = (
        "th"
        if 11 <= number <= 13
        else {1: "st", 2: "nd", 3: "rd"}.get(number % 10, "th")
    )
    day = rf"{number:02d}" if number >= 10 else rf"0?{number}"
    day += rf"(?:{suffix})?"
    month = rf"(?:{deadline:%B}|{deadline:%b})"
    return bool(
        re.search(
            rf"\b(?:{deadline.isoformat()}|"
            rf"(?:{month} {day}|{day} {month}),? {deadline.year})\b",
            " ".join(excerpt.split()),
            re.IGNORECASE,
        )
    )


def approve_review(draft: dict, reviewer: str, *, today: date) -> dict:
    """Recheck one reviewer-completed draft against the latest queue snapshot."""
    return approve_reviews([draft], reviewer, today=today)[0]


def approve_reviews(drafts: list[dict], reviewer: str, *, today: date) -> list[dict]:
    """Check one snapshot for the whole batch. No discovery code calls this."""
    if (
        not isinstance(drafts, list)
        or not drafts
        or not all(isinstance(d, dict) for d in drafts)
    ):
        raise ValueError("Supply a nonempty list of reviewed drafts")
    queue = {row["draft"]["id"]: row for row in review_queue(today=today)}
    for draft in drafts:
        _check_observation(draft, reviewer, today, queue)
    return approve_deadlines(drafts, reviewer)


def _check_observation(draft, reviewer, today, queue):
    record = ReviewedDeadline.model_validate({**draft, "reviewedBy": reviewer})
    if record.verified_at > today or not any(
        entry.source_url == record.source_url
        and _mentions_deadline(entry.excerpt, record.closes_at)
        for entry in record.evidence
    ):
        raise ValueError("Record the exact closing date from its official source")
    fields = record.model_dump(
        mode="json",
        by_alias=True,
        exclude={"verified_at", "reviewed_by", "evidence", "restriction"},
    )
    # Existing observations omit the optional route. Keep a supplied link
    # in the comparison so approval cannot substitute an unobserved URL.
    if record.application_url is None:
        fields.pop("applicationUrl", None)
    match = queue.get(record.id)
    if match is None or match["draft"] != fields:
        raise ValueError("No matching pending observation; review the latest queue")
    if match.get("reviewBlocker"):
        raise ValueError(match["reviewBlocker"])
    # A second round can use the same date. A reviewer may quote a tighter
    # span or include surrounding headings, but must use the observed text.
    if proof := match.get("deadlineEvidence"):
        passage = " ".join(proof["excerpt"].split())
        quotes = [
            " ".join(entry.excerpt.split())
            for entry in record.evidence
            if entry.source_url == record.source_url
        ]
        if not any(
            proof["dateText"] in quote and (quote in passage or passage in quote)
            for quote in quotes
        ):
            raise ValueError("Quote the observed official passage for this deadline")
    detected = match.get("detectedAt")
    if detected and record.verified_at < date.fromisoformat(detected[:10]):
        raise ValueError("Verification predates the latest observation")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    listing = commands.add_parser("list", help="Print unsigned, incomplete drafts")
    listing.add_argument("--university")
    listing.add_argument("--limit", type=int)
    approval = commands.add_parser("approve", help="Publish one verified deadline")
    approval.add_argument("draft", type=Path)
    approval.add_argument("--reviewer", required=True)
    batch = commands.add_parser(
        "approve-batch", help="Publish a reviewed JSON list together"
    )
    batch.add_argument("drafts", type=Path)
    batch.add_argument("--reviewer", required=True)
    notes = commands.add_parser(
        "note-batch", help="Record unresolved official-source checks"
    )
    notes.add_argument("items", type=Path)
    notes.add_argument("--reviewer", required=True)
    args = parser.parse_args()
    if args.command == "list":
        rows = review_queue(today=date.today(), university_id=args.university)
        print(json.dumps(rows[: args.limit], indent=2))
    elif args.command == "note-batch":
        items = read_json(args.items)
        note_reviews(items, args.reviewer, today=date.today())
        print(f"Recorded {len(items)} follow-ups.")
    elif args.command == "approve-batch":
        records = approve_reviews(
            read_json(args.drafts), args.reviewer, today=date.today()
        )
        print(f"Approved {len(records)} deadline-only records.")
    else:
        result = approve_review(
            read_json(args.draft), args.reviewer, today=date.today()
        )
        print(f"Approved {result['id']} as a deadline only.")


if __name__ == "__main__":
    main()
