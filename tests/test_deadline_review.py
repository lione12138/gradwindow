import json
import sys
from copy import deepcopy
from datetime import date

import pytest

from gradwindow import deadline_review, reviewed_deadlines
from gradwindow.io import read_json, write_json
from gradwindow.programme_adapters.base import DeadlineObservation

TODAY = date(2026, 12, 23)


@pytest.fixture()
def sources(tmp_path, monkeypatch):
    programme = {
        "id": "example-science",
        "name": "Science MS",
        "universityId": "example",
        "sourceUrl": "https://example.edu/science",
        "programmeGroupId": "science-group",
    }
    window = {
        "intake": "Fall 2027",
        "round": "Main deadline",
        "applicantCategories": ["all"],
        "opensAt": None,
        "opensAtBasis": "missing",
        "closesAt": "2027-01-02",
        "sourceUrl": "https://example.edu/deadlines",
    }
    candidate = {
        "id": "known-programme-guidance:example-science",
        "detectedAt": "2026-12-22T12:00:00+00:00",
        "status": "pending",
        "type": "known-programme-window-guidance",
        "universityId": "example",
        "programme": programme,
        "windows": [window],
        "discoveryEvidence": {"evidenceQuality": "official-full-text"},
    }
    data = {
        "NOTES_PATH": {},
        "PROGRAMME_CANDIDATES_PATH": {"items": [candidate]},
        "PROGRAMS_PATH": {"programs": [programme]},
        "APPLICATIONS_PATH": {"applications": []},
        "APPLICANT_CATEGORIES_PATH": {
            "categories": [{"id": "all"}, {"id": "international-students"}]
        },
        "UNIVERSITIES_PATH": {
            "universities": [{"id": "example", "officialDomains": ["example.edu"]}]
        },
        "REVIEWED_DEADLINES_PATH": {"deadlines": []},
    }
    for name, payload in data.items():
        path = tmp_path / f"{name}.json"
        write_json(path, payload)
        for module in (deadline_review, reviewed_deadlines):
            if hasattr(module, name):
                monkeypatch.setattr(module, name, path)
    return candidate


def queue():
    return deadline_review.review_queue(today=TODAY)


def bind_passage(candidate, window, **changes):
    fields = {
        "basis": "exact",
        "excerpt": "Science MS Fall 2027 deadline January 2, 2027.",
        "date_text": "January 2, 2027",
        "source_url": window["sourceUrl"],
    }
    deadline_review.bind_deadline_evidence(
        candidate, window, DeadlineObservation(**{**fields, **changes})
    )


def test_window_proof_only_admits_its_own_round_and_audits_raw_rows(sources):
    sources.pop("discoveryEvidence")
    main = sources["windows"][0]
    other = {**main, "round": "Clearing"}
    unresolved = {**main, "round": "Priority"}
    bind_passage(sources, main)
    bind_passage(sources, other, basis="scope-unconfirmed")
    sources["windows"] += [other, unresolved, deepcopy(main)]
    write_json(deadline_review.PROGRAMME_CANDIDATES_PATH, {"items": [sources]})
    audit = []
    (row,) = deadline_review.review_queue(today=TODAY, evidence_audit=audit)
    assert row["draft"]["round"] == "Main deadline"
    assert row["deadlineEvidence"] == main["deadlineEvidence"]
    assert [(r["round"], r["status"]) for r in audit] == [
        ("Main deadline", "official-full-text"),
        ("Clearing", "scope-unconfirmed"),
        ("Priority", "missing-evidence"),
        ("Main deadline", "official-full-text"),
    ]
    sources["detectedAt"] = "2026-12-23T12:00:00+00:00"
    write_json(deadline_review.PROGRAMME_CANDIDATES_PATH, {"items": [sources]})
    (rescanned,) = queue()
    assert rescanned["draft"]["id"] != row["draft"]["id"]
    assert rescanned["reviewKey"] == row["reviewKey"]


@pytest.mark.parametrize(
    "changes,reason",
    [
        ({"basis": "general-calendar"}, "general-calendar"),
        ({"basis": "relative-year"}, "relative-year"),
        ({"basis": "missing-year"}, "missing-year"),
        ({"basis": "academic-year-only"}, "academic-year-only"),
        ({"source_url": "https://example.edu/another"}, "unconfirmed-source"),
        ({"source_url": "https://notexample.edu/deadlines"}, "unconfirmed-source"),
        ({"date_text": "January 2"}, "unconfirmed-date"),
        ({"date_text": "January 3, 2027"}, "missing-passage"),
        ({"excerpt": "Fall 2028 deadline January 2, 2027."}, "intake-unconfirmed"),
        ({"excerpt": "2027-28 deadline January 2, 2027."}, "intake-unconfirmed"),
    ],
)
def test_course_level_quality_cannot_override_weaker_proof(sources, changes, reason):
    bind_passage(sources, sources["windows"][0], **changes)
    write_json(deadline_review.PROGRAMME_CANDIDATES_PATH, {"items": [sources]})
    audit = []
    assert not deadline_review.review_queue(today=TODAY, evidence_audit=audit)
    assert audit[0]["status"] == reason


@pytest.mark.parametrize(
    "change,reason",
    [
        ("closesAt", "changed-evidence"),
        ("sourceUrl", "changed-evidence"),
        ("applicantCategories", "changed-evidence"),
        ("programme", "changed-evidence"),
        ("passage", "changed-evidence"),
        ("snippet", "insufficient-source"),
        ("stale", "not-reobserved"),
    ],
)
def test_observation_must_still_match_its_source_and_route(sources, change, reason):
    main = sources["windows"][0]
    bind_passage(sources, main)
    if change == "closesAt":
        main["closesAt"] = "2027-01-03"
    elif change == "sourceUrl":
        main["sourceUrl"] += "/new"
    elif change == "applicantCategories":
        main["applicantCategories"] = ["international-students"]
    elif change == "programme":
        sources["programme"]["sourceUrl"] += "/new"
    elif change == "passage":
        main["deadlineEvidence"]["excerpt"] += " Doctoral students only."
    elif change == "snippet":
        sources["discoveryEvidence"]["evidenceQuality"] = "search-snippet"
    elif change == "stale":
        sources["evidenceStale"] = True
    write_json(deadline_review.PROGRAMME_CANDIDATES_PATH, {"items": [sources]})
    audit = []
    assert not deadline_review.review_queue(today=TODAY, evidence_audit=audit)
    assert audit[0]["status"] == reason


def test_note_keeps_old_context_but_never_reuses_approval_id(sources):
    original = queue()[0]["draft"]
    note = {
        "id": original["id"],
        "reason": "Conflicting deadlines",
        "sourceUrl": original["sourceUrl"],
    }
    deadline_review.note_reviews([note], "reviewer", today=TODAY)
    sources["detectedAt"] = "2026-12-23T12:00:00+00:00"
    write_json(deadline_review.PROGRAMME_CANDIDATES_PATH, {"items": [sources]})
    row = queue()[0]
    assert row["draft"]["id"] != original["id"]
    assert row["followUp"]["reason"] == note["reason"]
    assert not row["followUp"]["due"]
    assert deadline_review.review_queue(today=date(2026, 12, 30))[0]["followUp"]["due"]
    for key, value in [("closesAt", "2027-01-01"), ("round", "Priority")]:
        updated = deepcopy(sources)
        updated["windows"][0][key] = value
        write_json(deadline_review.PROGRAMME_CANDIDATES_PATH, {"items": [updated]})
        assert "followUp" not in queue()[0]
    sources["discoveryEvidence"]["documentHash"] = "changed"
    write_json(deadline_review.PROGRAMME_CANDIDATES_PATH, {"items": [sources]})
    assert "followUp" not in queue()[0]


def test_notes_are_atomic_and_do_not_override_intake_checks(sources):
    sources["windows"][0].update(
        intake="Fall", closesAt="2026-12-25", deadlineSemantics="before"
    )
    write_json(deadline_review.PROGRAMME_CANDIDATES_PATH, {"items": [sources]})
    draft = queue()[0]["draft"]
    note = {"id": draft["id"], "reason": "Check year", "sourceUrl": draft["sourceUrl"]}
    for items in (
        [note, note],
        [note, {**note, "id": "obsolete"}],
        [{**note, "sourceUrl": "https://notexample.edu"}],
        [{**note, "reason": " "}],
    ):
        with pytest.raises(ValueError):
            deadline_review.note_reviews(items, "reviewer", today=TODAY)
        assert read_json(deadline_review.NOTES_PATH) == {}
    deadline_review.note_reviews([note], "reviewer", today=TODAY)
    row = queue()[0]
    assert row["followUp"]["due"]
    assert row["reviewBlocker"] == "Missing intake cycle year"
    assert not reviewed_deadlines.load_reviewed_deadlines()["deadlines"]


@pytest.mark.parametrize(
    "patch",
    [
        {"opensAtBasis": "inferred"},
        {"opensAt": "2026-10-01"},
        {"closesAt": "January 2027"},
        {"closesAt": "2026-12-22"},
        {"closesAt": "2026-12-23", "deadlineSemantics": "before"},
        {"sourceUrl": "https://nonexample.edu/deadlines"},
        {"applicantCategories": ["unknown"]},
        {"applicantCategories": ["home"]},
        {"applicantCategories": ["international"]},
        {"intake": "Varies by programme"},
    ],
)
def test_queue_rejects_invalid_or_unsuitable_window(sources, patch):
    sources["windows"][0].update(patch)
    write_json(deadline_review.PROGRAMME_CANDIDATES_PATH, {"items": [sources]})
    assert not queue()


@pytest.mark.parametrize(
    "patch",
    [
        {"status": "approved"},
        {"type": "new-programme"},
        {"discoveryEvidence": {"evidenceQuality": "search-snippet"}},
        {"universityId": "different"},
        {"programme": {"id": "not-in-catalogue"}},
    ],
)
def test_queue_requires_pending_known_official_programme(sources, patch):
    sources.update(patch)
    write_json(deadline_review.PROGRAMME_CANDIDATES_PATH, {"items": [sources]})
    assert not queue()


def test_queue_stable_order_and_conflicts(sources):
    main = sources["windows"][0]
    other = {**main, "round": "Early deadline", "closesAt": "2026-12-25"}
    sources["windows"] = [main, other, deepcopy(other)]
    write_json(deadline_review.PROGRAMME_CANDIDATES_PATH, {"items": [sources]})
    rows = queue()
    assert [r["draft"]["closesAt"] for r in rows] == ["2026-12-25", "2027-01-02"]
    sources["windows"].append({**main, "closesAt": "2027-01-03"})
    write_json(deadline_review.PROGRAMME_CANDIDATES_PATH, {"items": [sources]})
    assert queue() == rows[:1]


def test_explicit_legacy_international_route(sources):
    sources["windows"][0].update(
        applicantCategories=["international"], round="Overseas applicants"
    )
    write_json(deadline_review.PROGRAMME_CANDIDATES_PATH, {"items": [sources]})
    assert queue()[0]["draft"]["applicantCategories"] == ["international-students"]


@pytest.mark.parametrize(
    ("kind", "key"),
    [
        ("programme", "example-science"),
        ("programme-group", "science-group"),
        ("institution", "example"),
    ],
)
def test_existing_official_window_excludes_corresponding_guidance(sources, kind, key):
    application = {
        **sources["windows"][0],
        "scopeType": kind,
        "scopeId": key,
        "universityId": "example",
        "opensAt": "2026-09-01",
        "opensAtBasis": "official",
    }
    write_json(deadline_review.APPLICATIONS_PATH, {"applications": [application]})
    assert not queue()


@pytest.mark.parametrize("day", [1, 2, 3, 4, 11, 12, 13, 21, 22, 23, 31])
def test_ordinal_date_evidence_checks_the_english_suffix_and_year(day):
    closing = date(2027, 1, day)
    suffix = (
        "th" if 11 <= day <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(day % 10, "th")
    )
    wrong = "th" if suffix != "th" else "st"
    assert deadline_review._mentions_deadline(
        f"Apply by {day}{suffix} January 2027", closing
    )
    assert deadline_review._mentions_deadline(f"January {day}{suffix}, 2027", closing)
    assert not deadline_review._mentions_deadline(f"{day}{wrong} January 2027", closing)
    assert not deadline_review._mentions_deadline(
        f"{day}{suffix} January 2026", closing
    )


def reviewed_draft():
    draft = queue()[0]["draft"]
    draft["verifiedAt"] = TODAY.isoformat()
    draft["evidence"] = [
        {
            "sourceUrl": draft["sourceUrl"],
            "excerpt": "Science MS. Fall 2027 deadline January 2, 2027.",
        }
    ]
    return draft


def test_reviewed_restrictions_need_official_proof_and_cannot_rewrite_scope(sources):
    bind_passage(sources, sources["windows"][0])
    write_json(deadline_review.PROGRAMME_CANDIDATES_PATH, {"items": [sources]})
    draft = reviewed_draft()
    draft["restriction"] = {
        "sourceUrl": "https://example.edu/terms",
        "excerpt": "Open only to current students.",
        "en": "Current students only",
        "zh": "仅限在读学生",
    }
    with pytest.raises(ValueError, match="observed official passage"):
        deadline_review.approve_review(draft, "reviewer", today=TODAY)
    draft["evidence"][0]["excerpt"] = sources["windows"][0]["deadlineEvidence"][
        "excerpt"
    ]
    with pytest.raises(ValueError, match="No matching"):
        deadline_review.approve_review(
            {**draft, "round": "Other"}, "reviewer", today=TODAY
        )
    with pytest.raises(ValueError, match="No matching"):
        deadline_review.approve_review(
            {**draft, "applicationUrl": "https://example.edu/other"},
            "reviewer",
            today=TODAY,
        )
    for bad in (
        {"sourceUrl": "https://outside.invalid/terms"},
        {"zh": "  "},
        {"excerpt": ""},
    ):
        with pytest.raises(ValueError):
            deadline_review.approve_review(
                {**draft, "restriction": {**draft["restriction"], **bad}},
                "reviewer",
                today=TODAY,
            )
    result = deadline_review.approve_review(draft, "reviewer", today=TODAY)
    assert result["restriction"] == draft["restriction"]
    assert result["opensAt"] is None


def test_yearless_rows_can_be_followed_up_but_never_approved(sources):
    window = sources["windows"][0]
    bind_passage(
        sources,
        window,
        basis="missing-year",
        excerpt="Science MS January 2",
        date_text="January 2",
    )
    write_json(deadline_review.PROGRAMME_CANDIDATES_PATH, {"items": [sources]})
    audit = []
    assert deadline_review.review_queue(today=TODAY, evidence_audit=audit) == []
    note = {
        "id": audit[0]["observationId"],
        "sourceUrl": window["sourceUrl"],
        "reason": "Check cohort",
    }
    deadline_review.note_reviews([note], "reviewer", today=TODAY)
    audit = []
    assert deadline_review.review_queue(today=TODAY, evidence_audit=audit) == []
    assert audit[0]["followUp"]["reason"] == "Check cohort"
    draft = deadline_review._draft(sources, window)
    draft.update(
        verifiedAt=TODAY.isoformat(),
        evidence=[
            {"sourceUrl": window["sourceUrl"], "excerpt": "Science MS January 2"},
            {
                "sourceUrl": "https://example.edu/course",
                "excerpt": "August 2027. January 2, 2027",
            },
        ],
    )
    with pytest.raises(ValueError, match="exact closing date"):
        deadline_review.approve_review(draft, "reviewer", today=TODAY)
    # A separate official review using the specific programme page is linked
    # only as long as the original catalogue text is still the same.
    draft.update(intake="August 2027", sourceUrl="https://example.edu/course")
    with pytest.raises(ValueError, match="No matching"):
        deadline_review.approve_review(draft, "reviewer", today=TODAY)
    reviewed_deadlines.approve_deadline(draft, "reviewer")
    audit = []
    assert deadline_review.review_queue(today=TODAY, evidence_audit=audit) == []
    assert audit[0]["reviewedIntake"] == "August 2027"
    window["deadlineSemantics"] = "before"
    bind_passage(
        sources,
        window,
        basis="missing-year",
        excerpt="Science MS January 2",
        date_text="January 2",
    )
    write_json(deadline_review.PROGRAMME_CANDIDATES_PATH, {"items": [sources]})
    audit = []
    assert deadline_review.review_queue(today=TODAY, evidence_audit=audit) == []
    assert "reviewedId" not in audit[0]
    window.pop("deadlineSemantics")
    bind_passage(
        sources,
        window,
        basis="missing-year",
        excerpt="Science MS priority January 2",
        date_text="January 2",
    )
    write_json(deadline_review.PROGRAMME_CANDIDATES_PATH, {"items": [sources]})
    audit = []
    assert deadline_review.review_queue(today=TODAY, evidence_audit=audit) == []
    assert "reviewedId" not in audit[0] and "followUp" not in audit[0]


def test_approval_is_one_way_and_never_creates_an_open_window(sources):
    path = reviewed_deadlines.REVIEWED_DEADLINES_PATH
    assert read_json(path)["deadlines"] == []
    draft = reviewed_draft()
    assert read_json(path)["deadlines"] == []
    assert draft["opensAt"] is None
    record = deadline_review.approve_review(draft, "reviewer", today=TODAY)
    assert record["dataStatus"] == "deadline-only"
    assert record["reviewedBy"] == "reviewer"
    assert read_json(path)["deadlines"] == [record]
    assert read_json(deadline_review.APPLICATIONS_PATH)["applications"] == []
    assert read_json(deadline_review.PROGRAMME_CANDIDATES_PATH)["items"] == [sources]
    assert not queue()
    with pytest.raises(ValueError):
        deadline_review.approve_review(draft, "reviewer", today=TODAY)


def test_changed_candidates_or_unsupported_evidence_cannot_be_approved(sources):
    draft = reviewed_draft()
    with pytest.raises(ValueError, match="predates"):
        deadline_review.approve_review(
            {**draft, "verifiedAt": "2026-12-01"}, "reviewer", today=TODAY
        )
    altered = deepcopy(draft)
    altered["evidence"][0]["excerpt"] = "Science MS deadline: January 3, 2027"
    with pytest.raises(ValueError):
        deadline_review.approve_review(altered, "reviewer", today=TODAY)
    with pytest.raises(ValueError):
        deadline_review.approve_review(
            {**draft, "round": "New"}, "reviewer", today=TODAY
        )
    sources["windows"][0]["closesAt"] = "2027-01-03"
    write_json(deadline_review.PROGRAMME_CANDIDATES_PATH, {"items": [sources]})
    with pytest.raises(ValueError):
        deadline_review.approve_review(draft, "reviewer", today=TODAY)
    assert not read_json(reviewed_deadlines.REVIEWED_DEADLINES_PATH)["deadlines"]


def test_batch_reviews_all_or_nothing_and_only_once(sources, monkeypatch):
    sources["windows"].append({**sources["windows"][0], "round": "Second round"})
    write_json(deadline_review.PROGRAMME_CANDIDATES_PATH, {"items": [sources]})
    first = reviewed_draft()
    second = {**first, **queue()[1]["draft"]}
    path = reviewed_deadlines.REVIEWED_DEADLINES_PATH
    for bad in [
        [],
        [first, first],
        [first, {**second, "intake": "Fall 2028"}],
        [first, {**second, "evidence": []}],
        [first, {**second, "verifiedAt": "2026-12-20"}],
        [first, {**second, "verifiedAt": "2026-12-24"}],
    ]:
        with pytest.raises(ValueError):
            deadline_review.approve_reviews(bad, "reviewer", today=TODAY)
        assert read_json(path) == {"deadlines": []}

    original = deadline_review.review_queue
    calls = []

    def counted(**kwargs):
        calls.append(kwargs)
        return original(**kwargs)

    monkeypatch.setattr(deadline_review, "review_queue", counted)
    approved = deadline_review.approve_reviews([first, second], "reviewer", today=TODAY)
    assert len(calls) == 1
    assert [d["round"] for d in approved] == [first["round"], second["round"]]
    assert read_json(path)["deadlines"] == approved
    assert not read_json(deadline_review.APPLICATIONS_PATH)["applications"]
    assert not queue()
    with pytest.raises(ValueError, match="matching pending"):
        deadline_review.approve_reviews([first, second], "reviewer", today=TODAY)


def test_review_blocks_unspecified_intake_year_even_with_full_closing_date(sources):
    sources["windows"][0]["intake"] = "Fall admission"
    write_json(deadline_review.PROGRAMME_CANDIDATES_PATH, {"items": [sources]})
    with pytest.raises(ValueError, match="cycle year"):
        deadline_review.approve_review(reviewed_draft(), "reviewer", today=TODAY)
    assert not read_json(reviewed_deadlines.REVIEWED_DEADLINES_PATH)["deadlines"]


def test_maintenance_exposes_changed_deadlines_without_republishing(sources):
    draft = reviewed_draft()
    deadline_review.approve_review(draft, "reviewer", today=TODAY)
    path = reviewed_deadlines.REVIEWED_DEADLINES_PATH
    original = read_json(path)
    assert not queue()
    reviewed = deadline_review.review_queue(today=TODAY, include_reviewed=True)
    assert reviewed[0]["reviewedId"] == draft["id"]
    assert "previousValues" not in reviewed[0]
    sources["windows"][0].update(closesAt="2026-12-21", deadlineSemantics="before")
    write_json(deadline_review.PROGRAMME_CANDIDATES_PATH, {"items": [sources]})
    (change,) = deadline_review.review_queue(today=TODAY, include_reviewed=True)
    assert change["previousValues"] == {
        "closesAt": "2027-01-02",
        "deadlineSemantics": "on",
    }
    assert not queue()
    assert original == read_json(path)


def test_review_blocks_stale_intake_even_when_deadline_is_still_ahead(sources):
    sources["windows"][0]["intake"] = "September 2026"
    write_json(deadline_review.PROGRAMME_CANDIDATES_PATH, {"items": [sources]})
    assert "later than" in queue()[0]["reviewBlocker"]
    with pytest.raises(ValueError, match="later than"):
        deadline_review.approve_review(reviewed_draft(), "reviewer", today=TODAY)
    assert not read_json(reviewed_deadlines.REVIEWED_DEADLINES_PATH)["deadlines"]


def test_review_command_only_writes_on_explicit_approval(
    sources, monkeypatch, tmp_path, capsys
):
    class Today(date):
        @classmethod
        def today(cls):
            return TODAY

    monkeypatch.setattr(deadline_review, "date", Today)
    monkeypatch.setattr(sys, "argv", ["review", "list", "--limit", "1"])
    deadline_review.main()
    row = json.loads(capsys.readouterr().out)[0]
    assert "evidence" not in row["draft"]
    assert not read_json(reviewed_deadlines.REVIEWED_DEADLINES_PATH)["deadlines"]
    path = tmp_path / "review.json"
    write_json(path, reviewed_draft())
    monkeypatch.setattr(
        sys, "argv", ["review", "approve", str(path), "--reviewer", "reviewer"]
    )
    deadline_review.main()
    assert "deadline only" in capsys.readouterr().out
    assert read_json(reviewed_deadlines.REVIEWED_DEADLINES_PATH)["deadlines"]
