from datetime import date

import pytest

from gradwindow.io import read_json, write_json
from gradwindow.paths import APPLICATIONS_PATH
from gradwindow.published_data_audit import audit_published_data
from gradwindow.published_reconciliation import _candidate_for_record
from gradwindow.window_reviews import PATH, window_reviews


def test_observation_review_change_and_source_guards(tmp_path):
    payload = read_json(PATH)
    review = next(x for x in payload["reviews"] if x["action"] == "prerequisite")
    original = next(
        x
        for x in read_json(APPLICATIONS_PATH)["applications"]
        if x["id"] == review["recordId"]
    )
    review_file = tmp_path / "reviews.json"
    write_json(review_file, {"reviews": [review]})
    assert window_reviews([original], review_file)[
        original["id"]
    ].prerequisite.short_text_zh
    assert window_reviews([{**original, "verifiedAt": "2027-01-01"}], review_file)
    for field in (
        "scopeId",
        "opensAt",
        "closesAt",
        "intake",
        "applicationUrl",
        "sourceUrl",
        "evidence",
    ):
        assert not window_reviews([{**original, field: "changed"}], review_file)
    for rows in (
        [review, review],
        [{**review, "sourceUrl": "https://example.org/"}],
        [{**review, "prerequisite": None}],
    ):
        write_json(review_file, {"reviews": rows})
        with pytest.raises(ValueError):
            window_reviews([original], review_file)


def test_review_holds_keep_history_out_of_trusted_windows():
    rows = read_json(APPLICATIONS_PATH)["applications"]
    by_id = {x["id"]: x for x in rows}
    active = window_reviews(rows)
    held = [by_id[k] for k, v in active.items() if v.action == "hold"]
    assert held
    audit = audit_published_data(held)
    assert set(audit["recordTrustStatuses"].values()) == {"needs-review"}
    for issue in audit["issues"]:
        assert (
            issue["type"] == "reviewed-window-hold"
            and issue["seoDisposition"] == "quarantine"
        )
        assert (
            _candidate_for_record(by_id[issue["recordId"]], [issue], date.today())[
                "action"
            ]
            == "intake-mismatch-review"
        )
