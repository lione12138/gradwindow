from datetime import date

import pytest

from gradwindow.io import write_json
from gradwindow.masters_maintenance import trust_batches, trust_followups
from gradwindow.window_reviews import (
    observation_fingerprint,
    reviewed_replacements,
    window_reviews,
)

TODAY = date(2026, 12, 27)
UID = "imperial-college-london"
URL = "https://www.imperial.ac.uk/course"
OLD = dict(
    id="old",
    universityId=UID,
    scopeId="programme",
    scopeType="programme",
    sourceUrl=URL,
    opensAt="2026-09-01",
    closesAt="2027-01-10",
    round="Round 2",
    applicantCategories=["all"],
    intake="October 2026",
)
NEW = OLD | dict(id="new", intake="October 2027")
DEADLINE = dict(
    id="closing",
    universityId=UID,
    programmeId="programme",
    sourceUrl=URL,
    dataStatus="deadline-only",
    opensAt=None,
    closesAt=NEW["closesAt"],
    round=OLD["round"],
    applicantCategories=["all"],
    intake=NEW["intake"],
    reviewedBy="staff",
    evidence=[dict(sourceUrl=URL, excerpt="10 January 2027")],
)
TRUST = {"old": "needs-review", "new": "current"}


def reviews(tmp_path, target=NEW, *, record=OLD, action="hold"):
    path = tmp_path / "reviews.json"
    write_json(
        path,
        {
            "reviews": [
                dict(
                    recordId="old",
                    universityId=UID,
                    sourceUrl=URL,
                    reviewedBy="staff",
                    verifiedAt="2026-12-24",
                    recheckOn="2026-12-26",
                    action=action,
                    reason="Programme changed its admission cycle.",
                    fingerprint=observation_fingerprint(OLD),
                    replacement=dict(
                        id=target["id"],
                        kind="deadline-only" if target.get("programmeId") else "window",
                        fingerprint=observation_fingerprint(target),
                    ),
                )
            ]
        },
    )
    return window_reviews([record, NEW], path)


def check(links, *, target=NEW, deadlines=(), trust=TRUST, failed=(), monitors=None):
    if monitors is None:
        monitors = {"new": {"status": "ok", "contentHash": "confirmed"}}
    return reviewed_replacements(
        [OLD, target], deadlines, trust, links, failed, monitors
    )


def test_replacement_requires_both_bound_versions_and_current_trust(tmp_path):
    links = reviews(tmp_path)
    status = check(links)
    assert status == {"old": {"kind": "window", "id": "new"}}
    assert check(links, target=NEW | dict(verifiedAt="2026-12-27")) == status
    assert not check(reviews(tmp_path, record=OLD | dict(round="New round")))
    assert not check(links, target=NEW | dict(opensAt="2026-09-02"))
    assert not check(links, target=NEW | dict(id="other"))
    assert not check(links, trust={"old": "needs-review"})
    assert not check(links, trust={"old": "needs-review", "new": "stale"})
    assert not check(links, monitors={})
    assert not check(
        links,
        monitors={
            "new": {
                "status": "ok",
                "contentHash": "confirmed",
                "pendingContentHash": "new",
            }
        },
    )
    assert not check(links, monitors={"new": {"status": "blocked"}})
    for flag in ("truncated", "changed", "changeDetected"):
        assert not check(
            links, monitors={"new": {"status": "ok", "contentHash": "abc", flag: True}}
        )
    assert not check(links, trust={"old": "current", "new": "current"})
    assert TRUST["old"] == "needs-review"


@pytest.mark.parametrize(
    "change",
    [
        {"closesAt": "2027-01-11"},
        {"deadlineSemantics": "before"},
        {"round": "Round 3"},
        {"universityId": "other"},
    ],
)
def test_even_reviewed_links_must_match_school_round_and_last_day(tmp_path, change):
    target = NEW | change
    assert not check(reviews(tmp_path, target), target=target)


def test_deadline_replaces_review_work_only_while_visible_and_matching(tmp_path):
    links = reviews(tmp_path, DEADLINE)
    assert check(links, deadlines=[DEADLINE]) == {
        "old": {"kind": "deadline-only", "id": "closing"}
    }
    assert not check(links)
    assert not check(links, deadlines=[DEADLINE], failed={"closing"})
    assert not check(
        links, deadlines=[DEADLINE | dict(applicantCategories=["domestic"])]
    )
    assert not check(links, deadlines=[DEADLINE | dict(evidence=[])])
    with pytest.raises(ValueError):
        reviews(tmp_path, action="no-prediction")
    with pytest.raises(ValueError):
        reviews(tmp_path, OLD)


def test_broken_replacement_returns_for_immediate_follow_up(tmp_path):
    links = reviews(tmp_path)
    rows = trust_followups(
        [OLD, NEW], {UID}, TRUST, links, TODAY, replacements=check(links)
    )
    assert not rows
    rows = trust_followups([OLD, NEW], {UID}, TRUST, links, TODAY, replacements={})
    assert rows[0]["recheckOn"] == TODAY.isoformat()
    assert rows[0]["replacementNeedsReview"]


def test_shared_source_groups_preserve_individual_reviews_and_reasons(tmp_path):
    original = reviews(tmp_path)["old"]
    approvals = {key: original for key in ("a", "b", "c", "d", "e")}
    approvals["b"] = original.model_copy(update={"source_url": URL + "/b"})
    approvals["d"] = original.model_copy(update={"reason": "Different intake."})
    row = dict(
        universityId=UID,
        sourceUrl=URL,
        reviewedHold=True,
        status="needs-review",
        lastDay="2027-01-10",
        recheckOn="2027-01-01",
    )
    rows = [row | {"recordId": key} for key in approvals]
    rows[1]["lastDay"] = "2027-01-05"
    rows[2]["sourceUrl"] = URL + "/other"
    rows[4]["recheckOn"] = "2027-01-02"
    batches = trust_batches(rows, approvals)
    assert len(batches) == 4
    assert batches[0]["earliestLastSubmissionDay"] == "2027-01-05"
    assert batches[0]["records"] == [
        {"recordId": "a", "reviewUrl": URL},
        {"recordId": "b", "reviewUrl": URL + "/b"},
    ]
    assert [r["recordId"] for batch in batches for r in batch["records"]] == list(
        approvals
    )
