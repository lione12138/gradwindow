from copy import deepcopy
from datetime import date

import pytest

from gradwindow.review_cycle import forecast_watches, reconcile, workload
from gradwindow.source_monitor import _previous_result, _rechecks, _select_urls
from gradwindow.window_reviews import observation_fingerprint

TODAY = date(2026, 12, 26)
URL = "https://example.edu/programme"
RECORD = {
    "id": "p",
    "universityId": "u",
    "sourceUrl": URL,
    "opensAt": "2026-10-01",
    "closesAt": "2027-01-10",
}
EVENT = {
    "type": "window-source-change",
    "id": "window-source-change:p:0123456789ab",
    "recordId": "p",
    "universityId": "u",
    "url": URL,
    "detectedAt": "2026-12-24T00:00:00Z",
    "status": "pending",
}
ERROR = dict(EVENT, type="window-source-error", id="window-source-error:p")
SUCCESS = {
    "url": URL,
    "checkedAt": "2026-12-26T04:00:00Z",
    "status": "ok",
    "contentHash": "abc",
}


def run(history, event=EVENT, record=RECORD, state=SUCCESS):
    return reconcile(
        [deepcopy(event)],
        {"p": record},
        {"u": {"id": "u"}},
        {"p": state},
        {},
        history,
        TODAY,
    )


def receipt(action="verified", event=EVENT):
    return {
        "reviews": [
            {
                "reviewedBy": "maintainer",
                "checkedAt": "2026-12-25T01:00:00Z",
                "sourceUrl": URL,
                "eventUrl": URL,
                "evidenceUrls": [URL],
                "reason": "Checked the dates",
                "recheckOn": "2026-12-30",
                "observation": observation_fingerprint(RECORD),
                "decision": action,
                "events": {event["id"]: event["detectedAt"]},
            }
        ]
    }


def test_expiry_is_local_day_safe_and_idempotent():
    yesterday = dict(RECORD, closesAt="2026-12-25")
    assert run({}, record=yesterday)
    before = dict(yesterday, deadlineSemantics="before")
    history = {}
    assert not run(history, record=before)
    assert history["archived"][0]["lastSubmissionDay"] == "2026-12-24"
    snapshot = deepcopy(history)
    assert not run(history, record=before)
    assert history == snapshot
    assert run(history, record=RECORD)
    for update in (
        {"status": "investigating"},
        {"universityId": "other"},
        {"id": "unknown"},
        {"detectedAt": "bad"},
    ):
        assert run(history, dict(EVENT, **update), before)
    for update in (
        {"closesAt": "2025-01-01"},
        {"deadlineSemantics": "unknown"},
        {"closesAt": "2026-12"},
    ):
        assert run({}, record=dict(before, **update))
    assert run({}, record=None)


def test_receipt_is_bound_to_source_event_and_observation():
    proof = receipt()
    assert not run(proof)
    assert run(proof, dict(EVENT, detectedAt="2026-12-26T00:00:00Z"))
    assert run(proof, dict(EVENT, url=URL + "/redirect"))
    assert run(proof, dict(EVENT, id="window-source-change:p:aaabbbccc111"))
    assert run(proof, record=dict(RECORD, intake="Fall 2028"))
    assert run(proof, dict(EVENT, status="investigating"))
    proof["reviews"][0].pop("reviewedBy")
    assert run(proof)


@pytest.mark.parametrize("action", ["hold", "wait"])
def test_follow_up_remains_visible_and_becomes_due(action):
    history = receipt(action)
    pending = run(history)
    assert pending[0]["followUp"]["decision"] == action
    assert workload(pending, [], TODAY)["due"] == 0
    assert workload(pending, [], date(2026, 12, 30))["due"] == 1
    assert run(history, pending[0]) == pending
    changed = run(history, pending[0], dict(RECORD, round="new"))
    assert workload(changed, [], TODAY)["unassigned"] == 1


def test_only_fresh_success_can_recover_a_failed_check():
    history = receipt("wait", ERROR)
    for change in (
        {"status": "blocked"},
        {"status": "deferred"},
        {"truncated": True},
        {"contentHash": None},
        {"pendingContentHash": "unconfirmed"},
        {"checkedAt": "2026-12-25T00:00:00Z"},
        {"url": URL + "/new"},
    ):
        assert run(history, ERROR, state=dict(SUCCESS, **change))
    assert not run(history, ERROR)
    assert history["archived"][0]["decision"] == "recovered"
    assert run(history, dict(ERROR, status="investigating"))
    assert run(
        history,
        dict(ERROR, detectedAt="2026-12-27T00:00:00Z"),
        state={"status": "error"},
    )


def test_redirect_rotation_watches_and_retry_budget():
    redirected = dict(SUCCESS, requestedUrl=URL, url=URL + "/final")
    assert _previous_result([RECORD], {"p": redirected}) == redirected
    assert (
        _previous_result([dict(RECORD, sourceUrl=URL + "/new")], {"p": redirected})
        is None
    )
    records = {"p": RECORD}
    rows = [{"id": x, "basedOnRecordId": "p", "closesAt": "2027-02-01"} for x in "ab"]
    assert not forecast_watches(rows, {"p": redirected}, records, TODAY)
    watches = forecast_watches(
        rows, {"p": dict(redirected, status="blocked")}, records, TODAY
    )
    assert len(watches) == 1
    assert watches[0]["predictionIds"] == ["a", "b"]
    assert watches[0]["recheckOn"] == "2027-01-02"
    ordered = ["a", "b", "c", "d", URL]
    assert _select_urls(ordered, 4, watches, "2027-01-01") == set("abcd")
    assert _select_urls(ordered, 4, watches, "2027-01-02") == {"a", "b", "c", URL}
    assert _select_urls(ordered, 0, watches, "2027-01-02") == set()
    assert not forecast_watches(rows, {}, records, date(2027, 2, 2))


def test_due_follow_up_uses_canonical_url_once_per_scheduled_check():
    item = dict(EVENT, url=URL + "/redirect", followUp={"recheckOn": "2027-01-01"})
    queue = {"items": [item]}
    assert _rechecks(queue, [RECORD], {URL: SUCCESS}) == [
        {"url": URL, "recheckOn": "2027-01-01"}
    ]
    assert not _rechecks(
        queue, [RECORD], {URL: dict(SUCCESS, checkedAt="2027-01-01T00:10:00Z")}
    )
