from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from pydantic import ValidationError

ROOT = Path(__file__).parents[1]
DATA_DIR = ROOT / "data"
MAX_EVENTS_PER_DIGEST = 1000
MAX_DEADLINE_BATCHES = 20
# A daily run can pick up yesterday's openings after a missed run. The
# notification service already deduplicates deliveries across overlapping runs.
OPENING_LOOKBACK_DAYS = 1
sys.path.insert(0, str(ROOT / "src"))

from gradwindow.evidence_store import read_evidence_bundle, read_evidence_snapshot
from gradwindow.frontend import _japan_schedule, _official_cutoff
from gradwindow.io import read_json as read_project_json  # noqa: E402
from gradwindow.models import ApplicationWindow, EvidenceSnapshot
from gradwindow.paths import (  # noqa: E402
    APPLICATION_SOURCE_STATE_PATH,
    APPLICATIONS_PATH,
    PROGRAMME_ADAPTER_HEALTH_PATH,
    PROGRAMME_CATALOG_STATE_PATH,
)
from gradwindow.published_data_audit import audit_published_data  # noqa: E402
from gradwindow.scoped_cutoffs import scoped_schedule
from gradwindow.verified_sources import load_checks


def read_json(name: str) -> dict:
    return json.loads((DATA_DIR / name).read_text(encoding="utf-8"))


def _catalogue() -> tuple[dict, dict, dict]:
    universities = {
        item["id"]: item for item in read_json("universities.json")["universities"]
    }
    programs = {
        item["id"]: item["name"] for item in read_json("programs.json")["programs"]
    }
    groups = {
        item["id"]: item["name"]
        for item in read_json("programme-groups.json")["groups"]
    }
    return universities, programs, groups


def recently_opened_events(
    today: date | None = None,
    *,
    record_trust_statuses: dict[str, str] | None = None,
) -> list[dict]:
    today = today or date.today()
    earliest_opening = today - timedelta(days=OPENING_LOOKBACK_DAYS)
    if record_trust_statuses is None:
        record_trust_statuses = _current_record_trust_statuses(today)
    universities, programs, groups = _catalogue()
    events = []
    for record in read_json("applications.json")["applications"]:
        if record_trust_statuses.get(record["id"], "current") != "current":
            continue
        opens = date.fromisoformat(record["opensAt"])
        closes = date.fromisoformat(record["closesAt"])
        if not earliest_opening <= opens <= today <= closes:
            continue
        if record.get("deadlineSemantics") == "before" and today == closes:
            continue
        university = universities[record["universityId"]]
        if record["scopeType"] == "programme":
            programme = programs.get(record["scopeId"], record["scopeId"])
        elif record["scopeType"] == "programme-group":
            programme = groups.get(record["scopeId"], record["scopeId"])
        else:
            programme = "Institution-level application window"
        events.append(
            {
                "id": record["id"],
                "school": university["school"],
                "schoolZh": university.get("schoolZh", ""),
                "program": programme,
                "opensAt": record["opensAt"],
                "closesAt": record["closesAt"],
                "applicationUrl": record["applicationUrl"],
                "sourceUrl": record["sourceUrl"],
            }
        )
    return events


def _current_record_trust_statuses(today: date) -> dict[str, str]:
    audit = audit_published_data(
        read_project_json(APPLICATIONS_PATH).get("applications", []),
        catalog_state=read_project_json(
            PROGRAMME_CATALOG_STATE_PATH,
            {"universities": {}},
        ).get("universities", {}),
        adapter_health=read_project_json(
            PROGRAMME_ADAPTER_HEALTH_PATH,
            {"universities": {}},
        ).get("universities", {}),
        source_state=read_project_json(
            APPLICATION_SOURCE_STATE_PATH,
            {"applications": {}},
        ).get("applications", {}),
        today=today,
    )
    return audit["recordTrustStatuses"]


def _has_evidence(record: dict, bundles: dict[str, dict]) -> bool:
    uid = record["universityId"]
    directory = DATA_DIR / "evidence"
    if uid not in bundles:
        bundles[uid] = read_evidence_bundle(directory, uid)
    snapshot = read_evidence_snapshot(directory, uid, record["id"], bundle=bundles[uid])
    if not snapshot:
        return False
    try:
        EvidenceSnapshot.model_validate(snapshot)
    except ValidationError:
        return False
    return (
        snapshot["recordId"] == record["id"]
        and snapshot["universityId"] == uid
        and snapshot["sourceUrl"] == record["sourceUrl"]
    )


def _cutoff(record: dict, program: str, proof: dict | None) -> str:
    # Mirror the board's scoped evidence checks. A time mentioned in a nearby
    # round or in a different applicant column does not apply to this record.
    row = dict(record, program=program, dataStatus="official", trustStatus="current")
    if proof:
        reader = (
            _japan_schedule
            if record["universityId"]
            in {"the-university-of-tokyo", "nagoya-university"}
            else scoped_schedule
        )
        row["_reviewedSchedule"] = reader(record, proof)
    return _official_cutoff(row) or ""


def deadline_events(
    day: date, *, record_trust_statuses: dict[str, str] | None = None
) -> list[dict]:
    """Only publish reminder inputs for current, evidenced official windows."""
    if record_trust_statuses is None:
        record_trust_statuses = _current_record_trust_statuses(day)
    universities, programs, groups = _catalogue()
    labels = {
        item["id"]: item["labelEn"]
        for item in read_json("applicant-categories.json")["categories"]
    }
    checks = load_checks()
    bundles: dict[str, dict] = {}
    events = []
    for record in read_json("applications.json")["applications"]:
        if record_trust_statuses.get(record["id"]) != "current":
            continue
        try:
            window = ApplicationWindow.model_validate(record)
        except ValidationError:
            continue
        last = window.closes_at
        if window.deadline_semantics == "before":
            last -= timedelta(days=1)
        if window.opens_at > day or (last - day).days not in (1, 7):
            continue
        if (
            window.source_url.scheme != "https"
            or not window.round.strip()
            or not _has_evidence(record, bundles)
        ):
            continue
        school = universities[window.university_id]
        if window.scope_type == "programme":
            program = programs[window.scope_id]
        elif window.scope_type == "programme-group":
            program = groups[window.scope_id]
        else:
            program = "Institution-level application window"
        events.append(
            {
                "id": window.id,
                "universityId": window.university_id,
                "school": school["school"],
                "schoolZh": school.get("schoolZh", ""),
                "program": program,
                "opensAt": record["opensAt"],
                "closesAt": record["closesAt"],
                "deadlineSemantics": window.deadline_semantics,
                "cutoffTime": _cutoff(record, program, checks.get(window.id)),
                "intake": window.intake,
                "round": window.round,
                "applicants": ", ".join(labels[k] for k in window.applicant_categories),
                "sourceUrl": record["sourceUrl"],
                "applicationUrl": record["applicationUrl"],
            }
        )
    return events


def notify(events: list[dict], *, deadline_day: date | None = None) -> bool:
    deadlines = deadline_day is not None
    if not events:
        print(
            "No eligible deadlines."
            if deadlines
            else "No newly opened official application windows."
        )
        return True
    endpoint = os.environ.get("GRADWINDOW_SUBSCRIBE_URL", "").strip().rstrip("/")
    raw_api_key = os.environ.get("GRADWINDOW_NOTIFY_API_KEY", "").strip()
    api_key = (
        raw_api_key[7:].strip()
        if raw_api_key.lower().startswith("bearer ")
        else raw_api_key
    )
    if not endpoint or not api_key:
        print("Subscriber notification service is not configured; skipping.")
        return False
    if len(events) > MAX_EVENTS_PER_DIGEST:
        print(
            f"Refusing to split {len(events)} events into multiple emails; "
            f"the digest limit is {MAX_EVENTS_PER_DIGEST}.",
            file=sys.stderr,
        )
        return False
    body: dict = {"events": events}
    description = "newly opened official windows"
    path = "notify"
    if deadline_day is not None:
        body["day"] = deadline_day.isoformat()
        description = "deadline reminders"
        path = "deadline-reminders"
    request = Request(
        f"{endpoint}/admin/{path}",
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": "GradWindow-GitHub-Actions/1.0",
        },
        method="POST",
    )
    # The Worker pages recipients, never the events in an individual's digest.
    # Retrying a completed page uses its recorded deliveries.
    any_failure = False
    for _ in range(MAX_DEADLINE_BATCHES if deadlines else 1):
        result = _post(request)
        if not isinstance(result, dict) or result.get("ok") is not True:
            print("Notification service rejected the request.", file=sys.stderr)
            return False
        if deadlines and (
            type(result.get("more")) is not bool
            or any(
                type(result.get(k)) is not int or result[k] < 0
                for k in ("sent", "failed")
            )
        ):
            print("Invalid deadline service response.", file=sys.stderr)
            return False
        sent = result.get("sent", 0)
        failed = result.get("failed", 0)
        print(
            f"Processed {len(events)} {description}; "
            f"sent {sent} digest emails; {failed} deliveries failed."
        )
        any_failure |= failed != 0
        if not deadlines or not result["more"]:
            return not any_failure
    print("Deadline recipient batch limit exceeded.", file=sys.stderr)
    return False


def _post(request: Request) -> dict | None:
    try:
        with urlopen(request, timeout=45) as response:
            return json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        response_body = exc.read().decode("utf-8", errors="replace")
        print(
            "Notification request failed: "
            f"HTTP {exc.code} {exc.reason}; body={response_body[:1000]}",
            file=sys.stderr,
        )
    except (URLError, TimeoutError, ValueError) as exc:
        print(
            f"Notification request failed: {type(exc).__name__}: {exc}",
            file=sys.stderr,
        )
    return None


def main() -> None:
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--deadlines", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    day = datetime.now(timezone.utc).date() if args.deadlines else None
    events = deadline_events(day) if day else recently_opened_events()
    if args.dry_run:
        payload: dict = {"events": events}
        if day:
            payload["day"] = day.isoformat()
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return
    if not (notify(events, deadline_day=day) if day else notify(events)):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
