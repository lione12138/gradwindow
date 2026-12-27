from __future__ import annotations

import copy
import hashlib
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from .evidence_store import write_evidence_snapshot, write_evidence_snapshots
from .intakes import intake_identity, with_intake_details
from .io import read_json, write_json
from .models import ApplicationWindow
from .paths import (
    APPLICATIONS_PATH,
    PREDICTIONS_PATH,
    PROGRAMME_CANDIDATES_PATH,
    PROGRAMME_GROUPS_PATH,
    PROGRAMS_PATH,
    WINDOW_CANDIDATES_PATH,
)
from .predictions import generate_predictions, official_cycle_key
from .programme_windows import has_official_exact_window, programme_window_record_id
from .validation import validate_data, window_scope_issue
from .window_reviews import window_reviews


def approve_window(
    candidate_id: str,
    reviewer: str,
    candidates_path: Path = WINDOW_CANDIDATES_PATH,
    applications_path: Path = APPLICATIONS_PATH,
) -> dict:
    return _approve_windows(
        [candidate_id], reviewer, candidates_path, applications_path, manual_only=False
    )[0]


def approve_reviewed_windows(
    candidate_ids: list[str],
    reviewer: str,
    candidates_path: Path = WINDOW_CANDIDATES_PATH,
    applications_path: Path = APPLICATIONS_PATH,
) -> list[dict]:
    """Approve only explicitly selected, individually reviewed new windows."""
    if (
        not isinstance(candidate_ids, list)
        or not candidate_ids
        or any(not isinstance(key, str) or not key.strip() for key in candidate_ids)
        or len(set(candidate_ids)) != len(candidate_ids)
        or not reviewer.strip()
    ):
        raise ValueError("A reviewer and distinct, explicit candidate IDs are required")
    return _approve_windows(
        candidate_ids, reviewer, candidates_path, applications_path, manual_only=True
    )


def _prepare_window(
    candidate: dict, reviewer: str, approved_at: datetime, *, manual_only: bool
) -> dict:
    candidate_id = candidate["id"]
    if candidate.get("status", "pending") != "pending":
        raise ValueError(
            f"Candidate {candidate_id} is {candidate.get('status')}, not pending"
        )
    record = copy.deepcopy(candidate.get("record"))
    if not isinstance(record, dict):
        raise ValueError(f"Candidate {candidate_id} has no application record")
    opening_basis = candidate.get("openingBasis")
    if manual_only:
        excerpt = candidate.get("evidenceExcerpt")
        if (
            candidate.get("type") != "manual-official-window"
            or candidate.get("status") != "pending"
            or opening_basis != "official"
            or not isinstance(excerpt, str)
            or not excerpt.strip()
            or not record.get("intake")
            or any(
                not candidate.get(key) or candidate[key] != record.get(key)
                for key in ("universityId", "sourceUrl")
            )
        ):
            raise ValueError(f"Invalid manual official window: {candidate_id}")
    if opening_basis is not None and opening_basis != "official":
        raise ValueError(
            f"Candidate {candidate_id} does not have an official opening date"
        )
    record = with_intake_details(record)
    verified_at = approved_at.date().isoformat()
    record["verifiedAt"] = verified_at
    if candidate.get("type") == "parser-date-change":
        record["evidence"] = (
            f"{reviewer} reviewed the official source on {verified_at} and "
            f"confirmed an application window from {record['opensAt']} to "
            f"{record['closesAt']}."
        )

    if manual_only:
        ApplicationWindow.model_validate(record)
    return record


def _approve_windows(
    candidate_ids: list[str],
    reviewer: str,
    candidates_path: Path,
    applications_path: Path,
    *,
    manual_only: bool,
) -> list[dict]:
    approved_at = datetime.now(timezone.utc)
    candidates = read_json(candidates_path)
    wanted = set(candidate_ids)
    selected = {}
    for candidate in candidates.get("items", []):
        key = candidate.get("id")
        if key not in wanted:
            continue
        if manual_only and key in selected:
            raise ValueError(f"Ambiguous candidate ID: {key}")
        selected.setdefault(key, candidate)

    promoted = []
    record_ids = set()
    for key in candidate_ids:
        if key not in selected:
            raise ValueError(f"Unknown candidate: {key}")
        candidate = selected[key]
        record = _prepare_window(
            candidate, reviewer, approved_at, manual_only=manual_only
        )
        if record["id"] in record_ids:
            raise ValueError(f"Duplicate application ID: {record['id']}")
        record_ids.add(record["id"])
        promoted.append((record, candidate))

    applications = read_json(applications_path)
    if manual_only and any(
        item["id"] in record_ids for item in applications["applications"]
    ):
        raise ValueError("Manual windows cannot replace published applications")
    proposed = [
        item for item in applications["applications"] if item["id"] not in record_ids
    ]
    proposed.extend(record for record, _ in promoted)
    proposed.sort(key=lambda item: (item["universityId"], item["closesAt"], item["id"]))
    proposed_payload = {
        **applications,
        "meta": {
            **applications.get("meta", {}),
            "updatedAt": approved_at.isoformat(),
        },
        "applications": proposed,
    }

    suffix = uuid4().hex
    validation_path = applications_path.with_name(
        f"{applications_path.stem}.validation.{suffix}.json"
    )
    predictions_validation_path = applications_path.with_name(
        f"predictions.validation.{suffix}.json"
    )
    write_json(validation_path, proposed_payload)
    try:
        generate_predictions(
            output_path=predictions_validation_path,
            applications_path=validation_path,
        )
        errors, _ = validate_data(
            applications_path=validation_path,
            predictions_path=predictions_validation_path,
        )
    finally:
        validation_path.unlink(missing_ok=True)
        predictions_validation_path.unlink(missing_ok=True)
    if errors:
        raise ValueError("Candidate failed validation: " + "; ".join(errors))

    write_json(applications_path, proposed_payload)
    prediction_output = (
        PREDICTIONS_PATH
        if applications_path == APPLICATIONS_PATH
        else applications_path.with_name("predictions.json")
    )
    generate_predictions(
        output_path=prediction_output,
        applications_path=applications_path,
    )
    if applications_path == APPLICATIONS_PATH:
        write_evidence_snapshots(
            APPLICATIONS_PATH.parent / "evidence",
            [
                _window_candidate_snapshot(record, candidate, approved_at)
                for record, candidate in promoted
            ],
        )
    for _, candidate in promoted:
        candidate["status"] = "approved"
        candidate["reviewedBy"] = reviewer
        candidate["reviewedAt"] = approved_at.isoformat()
    if manual_only:
        candidates.setdefault("meta", {})["updatedAt"] = approved_at.isoformat()
    write_json(candidates_path, candidates)
    return [record for record, _ in promoted]


def approve_official_adapter_window_candidates(
    *,
    reviewer: str,
    university_ids: set[str] | None = None,
    candidates_path: Path = WINDOW_CANDIDATES_PATH,
    applications_path: Path = APPLICATIONS_PATH,
    reviewed_corrections: list[dict] | None = None,
) -> dict[str, int]:
    """Promote official windows, or only an explicit batch of reviewed corrections."""
    approved_at = datetime.now(timezone.utc)
    verified_at = approved_at.date().isoformat()
    candidates = read_json(candidates_path)
    applications = read_json(applications_path)
    records_by_id = {
        item["id"]: copy.deepcopy(item) for item in applications.get("applications", [])
    }
    records_by_cycle = {
        official_cycle_key(item): item for item in records_by_id.values()
    }
    active_reviews = (
        window_reviews(list(records_by_id.values()))
        if reviewed_corrections is None
        else {}
    )
    calendar_intakes: dict[tuple, set[tuple]] = {}
    for item in records_by_id.values():
        calendar_intakes.setdefault(_scope_dates(item), set()).add(
            intake_identity(item)
        )
    corrections = None
    if reviewed_corrections is not None:
        if not reviewed_corrections or not reviewer.strip():
            raise ValueError(
                "Intake corrections require a reviewer and explicit pairs."
            )
        corrections = {pair["candidateId"]: pair for pair in reviewed_corrections}
        previous_ids = {pair["previous"]["id"] for pair in reviewed_corrections}
        if len(corrections) != len(reviewed_corrections) or len(previous_ids) != len(
            corrections
        ):
            raise ValueError("Intake corrections must be one-to-one.")
    promoted: list[tuple[dict, dict]] = []
    resolved_candidates: list[dict] = []
    candidate_records_changed = False
    candidates_by_cycle: dict[tuple, list[tuple[dict, dict]]] = {}
    programs_payload = read_json(PROGRAMS_PATH)
    programmes = {item["id"]: item for item in programs_payload.get("programs", [])}
    groups = {
        item["id"]: item for item in read_json(PROGRAMME_GROUPS_PATH).get("groups", [])
    }

    for candidate in candidates.get("items", []):
        if corrections is not None and candidate["id"] not in corrections:
            continue
        if candidate.get("status", "pending") != "pending":
            continue
        metadata = candidate.get("type") == "reviewed-window-metadata"
        if not (metadata and corrections is not None) and candidate.get("type") not in {
            "adapter-new-window",
            "adapter-window-change",
        }:
            continue
        record = copy.deepcopy(candidate.get("record"))
        if not isinstance(record, dict):
            continue
        if (
            university_ids is not None
            and record.get("universityId") not in university_ids
        ):
            continue
        if candidate.get("openingBasis") != "official":
            continue
        if candidate.get("type") == "adapter-window-change":
            confirmation = candidate.get("confirmation", {})
            required_observations = max(
                2, int(confirmation.get("requiredObservations", 2))
            )
            if int(confirmation.get("observationCount", 0)) < required_observations:
                continue
        if not all(
            record.get(field)
            for field in (
                "id",
                "universityId",
                "opensAt",
                "closesAt",
                "applicationUrl",
                "sourceUrl",
            )
        ):
            continue

        scope_issue = window_scope_issue(record, programmes, groups)
        if scope_issue:
            note = f"Programme scope needs review before publication: {scope_issue}."
            if candidate.get("reviewNotes") != note:
                candidate["reviewNotes"] = note
                candidate_records_changed = True
            continue

        if corrections is not None:
            pair = corrections[candidate["id"]]
            old = records_by_id.get(pair["previous"]["id"])
            if metadata:
                # A reviewed category or source correction must never create a
                # second window or replace another applicant group's record.
                allowed = {
                    "applicantCategories",
                    "sourceUrl",
                    "applicationUrl",
                    "evidence",
                }
                owner = records_by_cycle.get(official_cycle_key(record))
                if (
                    not old
                    or old != pair["previous"]
                    or record != pair["observed"]
                    or not candidate.get("evidenceExcerpt", "").strip()
                    or candidate["evidenceExcerpt"] != pair["evidenceExcerpt"]
                    or any(
                        old.get(key) != record.get(key)
                        for key in (old.keys() | record.keys()) - allowed
                    )
                    or (owner is not None and owner["id"] != old["id"])
                ):
                    raise ValueError(
                        f"Unmatched or outdated metadata revision for {candidate['id']}"
                    )
                record["verifiedAt"] = verified_at
                records_by_id[old["id"]] = record
                records_by_cycle[official_cycle_key(record)] = record
                promoted.append((record, candidate))
                resolved_candidates.append(candidate)
                continue
            if (
                old is None
                or old != pair["previous"]
                or candidate["type"] != "adapter-new-window"
                or record != pair["observed"]
                or not candidate.get("evidenceExcerpt", "").strip()
                or candidate["evidenceExcerpt"] != pair["evidenceExcerpt"]
                or _scope_dates(old) != _scope_dates(record)
                or not _same_observed_window(old, record)
                or intake_identity(old) == intake_identity(with_intake_details(record))
                or official_cycle_key(with_intake_details(record)) in records_by_cycle
            ):
                raise ValueError(
                    f"Unmatched or outdated intake correction for {candidate['id']}"
                )
            # Keep saved applications and reminders attached to their stable ID.
            record["id"] = old["id"]
            candidate["correctedRecordId"] = old["id"]
            candidate["reviewNotes"] = (
                f"Reviewed intake correction from {old['intake']} to {record['intake']}; dates unchanged."
            )
        record = with_intake_details(record)
        record["verifiedAt"] = verified_at
        cycle_key = official_cycle_key(record)
        if (
            corrections is None
            and cycle_key not in records_by_cycle
            and any(
                other != intake_identity(record)
                for other in calendar_intakes.get(_scope_dates(record), ())
            )
        ):
            note = "Same scope and dates already published for another intake; review intake and applicant scope before promotion."
            if candidate.get("reviewNotes") != note:
                candidate["reviewNotes"] = note
                candidate_records_changed = True
            continue
        candidates_by_cycle.setdefault(cycle_key, []).append((record, candidate))

    conflict_note = (
        "Official candidates for the same semantic cycle disagree or conflict "
        "with a published window; manual review is required."
    )
    for cycle_key, cycle_candidates in candidates_by_cycle.items():
        if any(c.get("requiresManualReview") for _, c in cycle_candidates):
            continue
        signatures = {
            _observed_window_signature(record) for record, _ in cycle_candidates
        }
        if len(signatures) != 1:
            for _record, candidate in cycle_candidates:
                if candidate.get("reviewNotes") != conflict_note:
                    candidate["reviewNotes"] = conflict_note
                    candidate_records_changed = True
            continue

        record, evidence_candidate = cycle_candidates[0]
        existing = records_by_cycle.get(cycle_key)
        if existing is not None:
            if _same_observed_window(existing, record):
                resolved_candidates.extend(
                    candidate for _record, candidate in cycle_candidates
                )
                continue
            approved_change = next(
                (
                    (candidate_record, candidate)
                    for candidate_record, candidate in cycle_candidates
                    if candidate.get("type") == "adapter-window-change"
                    and candidate_record["id"] == existing["id"]
                ),
                None,
            )
            if approved_change is None:
                for _record, candidate in cycle_candidates:
                    if candidate.get("reviewNotes") != conflict_note:
                        candidate["reviewNotes"] = conflict_note
                        candidate_records_changed = True
                continue
            record, evidence_candidate = approved_change
        # An automatic replacement would invalidate the observation fingerprint
        # and silently discard a hold, exception or applicant requirement.
        review = active_reviews.get(record["id"])
        if review:
            note = (
                f"The published record has an active {review.action} review. "
                "Reconcile its evidence and review before replacing the dates."
            )
            for _, candidate in cycle_candidates:
                if candidate.get("reviewNotes") != note:
                    candidate["reviewNotes"] = note
                    candidate_records_changed = True
            continue
        records_by_id[record["id"]] = record
        records_by_cycle[cycle_key] = record
        promoted.append((record, evidence_candidate))
        resolved_candidates.extend(candidate for _record, candidate in cycle_candidates)

    if corrections is not None and (
        len(promoted) != len(corrections)
        or len(resolved_candidates) != len(corrections)
    ):
        raise ValueError(
            "Not all reviewed corrections match distinct pending official candidates."
        )
    if not promoted and not resolved_candidates:
        if candidate_records_changed:
            candidates.setdefault("meta", {})["updatedAt"] = approved_at.isoformat()
            write_json(candidates_path, candidates)
        return {
            "promotedWindows": 0,
            "remainingPending": _pending_adapter_window_count(
                candidates, university_ids
            ),
        }

    if promoted:
        proposed_payload = {
            **applications,
            "meta": {
                **applications.get("meta", {}),
                "updatedAt": approved_at.isoformat(),
            },
            "applications": sorted(
                records_by_id.values(),
                key=lambda item: (
                    item["universityId"],
                    item["closesAt"],
                    item["id"],
                ),
            ),
        }
        _validate_programme_promotion(programs_payload, proposed_payload)

        write_json(applications_path, proposed_payload)
        if applications_path == APPLICATIONS_PATH:
            write_evidence_snapshots(
                APPLICATIONS_PATH.parent / "evidence",
                [
                    _window_candidate_snapshot(record, candidate, approved_at)
                    for record, candidate in promoted
                ],
            )
    for candidate in resolved_candidates:
        candidate["status"] = "approved"
        candidate["reviewedBy"] = reviewer
        candidate["reviewedAt"] = approved_at.isoformat()
    candidates.setdefault("meta", {})["updatedAt"] = approved_at.isoformat()
    write_json(candidates_path, candidates)
    if promoted:
        prediction_output = (
            PREDICTIONS_PATH
            if applications_path == APPLICATIONS_PATH
            else applications_path.with_name("predictions.json")
        )
        generate_predictions(
            output_path=prediction_output,
            applications_path=applications_path,
        )
    return {
        "promotedWindows": len(promoted),
        "remainingPending": _pending_adapter_window_count(candidates, university_ids),
    }


def _scope_dates(record: dict) -> tuple:
    return tuple(
        record[key]
        for key in ("universityId", "scopeType", "scopeId", "opensAt", "closesAt")
    )


def _same_observed_window(existing: dict, observed: dict) -> bool:
    return _observed_window_signature(existing) == _observed_window_signature(observed)


def _observed_window_signature(record: dict) -> tuple:
    return (
        record.get("opensAt"),
        record.get("closesAt"),
        record.get("deadlineSemantics", "on"),
    )


def approve_programme_candidates(
    *,
    university_id: str,
    reviewer: str,
    parsed_only: bool = True,
    candidates_path: Path = PROGRAMME_CANDIDATES_PATH,
    programs_path: Path = PROGRAMS_PATH,
    applications_path: Path = APPLICATIONS_PATH,
) -> dict[str, int]:
    candidates = read_json(candidates_path)
    programs_payload = read_json(programs_path)
    applications_payload = read_json(applications_path)
    known_program_ids = {item["id"] for item in programs_payload.get("programs", [])}
    known_application_ids = {
        item["id"] for item in applications_payload.get("applications", [])
    }
    approved_at = datetime.now(timezone.utc)
    verified_at = approved_at.date().isoformat()
    promoted_programmes = 0
    promoted_windows = 0
    candidate_records_changed = False
    evidence_records: list[tuple[dict, dict]] = []

    for candidate in candidates.get("items", []):
        if candidate.get("type") != "new-programme":
            continue
        if candidate.get("universityId") != university_id:
            continue
        if candidate.get("status", "pending") != "pending":
            continue
        windows = candidate.get("windows") or []
        exact_windows = [
            window for window in windows if has_official_exact_window(window)
        ]
        if parsed_only and (
            candidate.get("parseStatus") != "parsed" or not exact_windows
        ):
            continue
        programme = copy.deepcopy(candidate.get("programme") or {})
        programme_id = programme.get("id")
        if not programme_id:
            continue
        candidate_before_approval = copy.deepcopy(candidate)
        programme["faculty"] = _dedupe_faculty(programme.get("faculty", ""))
        if programme_id not in known_program_ids:
            programs_payload.setdefault("programs", []).append(programme)
            known_program_ids.add(programme_id)
            promoted_programmes += 1
        for window in exact_windows:
            record_id = programme_window_record_id(
                programme_id,
                window,
                existing_ids=known_application_ids,
            )
            if record_id in known_application_ids:
                continue
            record_payload = {
                "id": record_id,
                "universityId": university_id,
                "scopeType": window.get("scopeType", "programme"),
                "scopeId": window.get("scopeId") or programme_id,
                "intake": window["intake"],
                "round": window.get("round", ""),
                "applicantCategories": window.get("applicantCategories", ["all"]),
                "opensAt": window["opensAt"],
                "closesAt": window["closesAt"],
                "applicationUrl": programme["applicationUrl"],
                "sourceUrl": window.get("sourceUrl") or programme["sourceUrl"],
                "verifiedAt": verified_at,
                "evidence": _programme_window_evidence(
                    programme["name"],
                    window,
                    window.get("sourceUrl") or programme["sourceUrl"],
                ),
            }
            if window.get("deadlineSemantics") == "before":
                record_payload["deadlineSemantics"] = "before"
            record = with_intake_details(record_payload)
            applications_payload.setdefault("applications", []).append(record)
            if applications_path == APPLICATIONS_PATH:
                evidence_records.append(
                    (
                        record,
                        {"evidenceExcerpt": record["evidence"]}
                        if window.get("openingEvidence")
                        and window.get("closingEvidence")
                        else candidate,
                    )
                )
            known_application_ids.add(record_id)
            promoted_windows += 1
        if len(exact_windows) == len(windows):
            candidate["status"] = "approved"
            candidate["reviewedBy"] = reviewer
            candidate["reviewedAt"] = approved_at.isoformat()
        else:
            candidate["reviewNotes"] = (
                "Official exact windows were promoted, but at least one window "
                "is missing an official opening or closing date and still needs "
                "review."
            )
        candidate_records_changed = (
            candidate_records_changed or candidate != candidate_before_approval
        )

    if promoted_programmes == 0 and promoted_windows == 0:
        if candidate_records_changed:
            candidates.setdefault("meta", {})["updatedAt"] = approved_at.isoformat()
            write_json(candidates_path, candidates)
        return {
            "promotedProgrammes": 0,
            "promotedWindows": 0,
            "remainingPending": _pending_count(candidates, university_id),
        }

    programs_payload["programs"].sort(
        key=lambda item: (item["universityId"], item["id"])
    )
    applications_payload["applications"].sort(
        key=lambda item: (item["universityId"], item["closesAt"], item["id"])
    )
    programs_payload["meta"] = {
        **programs_payload.get("meta", {}),
        "updatedAt": approved_at.date().isoformat(),
    }
    applications_payload["meta"] = {
        **applications_payload.get("meta", {}),
        "updatedAt": approved_at.isoformat(),
    }

    _validate_programme_promotion(programs_payload, applications_payload)

    write_json(programs_path, programs_payload)
    write_json(applications_path, applications_payload)
    for record, candidate in evidence_records:
        _write_programme_candidate_evidence(record, candidate, approved_at)
    candidates.setdefault("meta", {})["updatedAt"] = approved_at.isoformat()
    write_json(candidates_path, candidates)
    prediction_output = (
        PREDICTIONS_PATH
        if applications_path == APPLICATIONS_PATH
        else applications_path.with_name("predictions.json")
    )
    generate_predictions(
        output_path=prediction_output,
        applications_path=applications_path,
    )
    return {
        "promotedProgrammes": promoted_programmes,
        "promotedWindows": promoted_windows,
        "remainingPending": _pending_count(candidates, university_id),
    }


def _validate_programme_promotion(
    programs_payload: dict,
    applications_payload: dict,
) -> None:
    suffix = uuid4().hex
    validation_programs_path = PROGRAMS_PATH.with_name(
        f"programs.validation.{suffix}.json"
    )
    validation_applications_path = APPLICATIONS_PATH.with_name(
        f"applications.validation.{suffix}.json"
    )
    validation_predictions_path = APPLICATIONS_PATH.with_name(
        f"predictions.validation.{suffix}.json"
    )
    write_json(validation_programs_path, programs_payload)
    write_json(validation_applications_path, applications_payload)
    try:
        generate_predictions(
            output_path=validation_predictions_path,
            applications_path=validation_applications_path,
        )
        errors, _ = validate_data(
            programs_path=validation_programs_path,
            applications_path=validation_applications_path,
            predictions_path=validation_predictions_path,
        )
    finally:
        validation_programs_path.unlink(missing_ok=True)
        validation_applications_path.unlink(missing_ok=True)
        validation_predictions_path.unlink(missing_ok=True)
    if errors:
        raise ValueError(
            "Programme candidate promotion failed validation: " + "; ".join(errors)
        )


def _programme_window_evidence(
    programme_name: str, window: dict, source_url: str
) -> str:
    if window.get("openingEvidence") and window.get("closingEvidence"):
        return f"{window['openingEvidence']} {window['closingEvidence']}"
    round_label = window.get("round") or "the application window"
    opens_at_basis = window.get("opensAtBasis", "official")
    if str(opens_at_basis).startswith("inferred"):
        opening_text = (
            f"uses {window['opensAt']} as the configured cycle-default opening date"
        )
    else:
        opening_text = f"lists {round_label} opening on {window['opensAt']}"
    closing_text = (
        f"requiring submission before {window['closesAt']}"
        if window.get("deadlineSemantics") == "before"
        else f"closing on {window['closesAt']}"
    )
    return (
        f"The official programme page for {programme_name} lists {round_label} "
        f"{closing_text} and {opening_text}. "
        f"Source: {source_url}"
    )


def _write_programme_candidate_evidence(
    record: dict,
    candidate: dict,
    captured_at: datetime,
) -> None:
    excerpt = (candidate.get("evidenceExcerpt") or record["evidence"]).strip()
    excerpt_hash = hashlib.sha256(excerpt.encode("utf-8")).hexdigest()
    write_evidence_snapshot(
        APPLICATIONS_PATH.parent / "evidence",
        {
            "recordId": record["id"],
            "universityId": record["universityId"],
            "sourceUrl": record["sourceUrl"],
            "finalUrl": record["sourceUrl"],
            "capturedAt": captured_at.isoformat(),
            "contentHash": excerpt_hash,
            "contentType": "text/plain; charset=utf-8",
            "bytesRead": len(excerpt.encode("utf-8")),
            "truncated": False,
            "excerpt": excerpt,
            "excerptHash": excerpt_hash,
            "contentSelector": "programme-discovery-adapter",
            "matchedTextBefore": "",
            "matchedText": excerpt,
            "matchedTextAfter": "",
        },
    )


def _window_candidate_snapshot(
    record: dict,
    candidate: dict,
    captured_at: datetime,
) -> dict:
    excerpt = (
        candidate.get("evidenceExcerpt")
        or record.get("evidence")
        or (
            f"Approved exact application window from {record['opensAt']} to "
            f"{record['closesAt']}."
        )
    ).strip()
    excerpt_hash = hashlib.sha256(excerpt.encode("utf-8")).hexdigest()
    return {
        "recordId": record["id"],
        "universityId": record["universityId"],
        "sourceUrl": record["sourceUrl"],
        "finalUrl": record["sourceUrl"],
        "capturedAt": captured_at.isoformat(),
        "contentHash": excerpt_hash,
        "contentType": "text/plain; charset=utf-8",
        "bytesRead": len(excerpt.encode("utf-8")),
        "truncated": False,
        "excerpt": excerpt,
        "excerptHash": excerpt_hash,
        "contentSelector": "window-approval-candidate",
        "matchedTextBefore": "",
        "matchedText": excerpt,
        "matchedTextAfter": "",
    }


def _dedupe_faculty(value: str) -> str:
    parts = [part.strip() for part in value.split("|") if part.strip()]
    deduped = list(dict.fromkeys(parts))
    return " | ".join(deduped)


def _pending_count(candidates: dict, university_id: str) -> int:
    return sum(
        item.get("type") == "new-programme"
        and item.get("universityId") == university_id
        and item.get("status", "pending") == "pending"
        for item in candidates.get("items", [])
    )


def _pending_adapter_window_count(
    candidates: dict, university_ids: set[str] | None
) -> int:
    return sum(
        item.get("type") in {"adapter-new-window", "adapter-window-change"}
        and item.get("status", "pending") == "pending"
        and (
            university_ids is None
            or (item.get("record") or {}).get("universityId") in university_ids
        )
        for item in candidates.get("items", [])
    )
