from unittest.mock import Mock

import pytest

from gradwindow import approvals
from gradwindow.approvals import approve_reviewed_windows
from gradwindow.io import read_json, write_json


def _candidate(number):
    school = "eth-zurich-swiss-federal-institute-of-technology"
    source = "https://ethz.ch/en/studies/master/application/dates.html"
    return {
        "id": f"manual-{number}",
        "type": "manual-official-window",
        "universityId": school,
        "sourceUrl": source,
        "status": "pending",
        "openingBasis": "official",
        "evidenceExcerpt": f"Test round {number}: 1 October 2026 to 1 January 2027",
        "record": {
            "id": f"test-window-{number}",
            "universityId": school,
            "scopeType": "institution",
            "scopeId": school,
            "sourceUrl": source,
            "applicationUrl": "https://ethz.ch/en/studies/master/application.html",
            "intake": "Fall 2027",
            "round": f"Round {number}",
            "applicantCategories": ["all"],
            "opensAt": "2026-10-01",
            "closesAt": "2027-01-01",
            "evidence": f"Fixture for manual round {number}.",
        },
    }


@pytest.fixture
def paths(tmp_path, monkeypatch):
    candidates = tmp_path / "candidates.json"
    applications = tmp_path / "applications.json"
    write_json(candidates, {"items": [_candidate(n) for n in range(3)]})
    write_json(applications, {"meta": {}, "applications": []})
    monkeypatch.setattr(approvals, "APPLICATIONS_PATH", applications)
    monkeypatch.setattr(approvals, "PREDICTIONS_PATH", tmp_path / "predictions.json")
    return candidates, applications


def test_selected_windows_are_validated_and_snapshotted_together(paths, monkeypatch):
    validate = Mock(wraps=approvals.validate_data)
    snapshots = Mock(wraps=approvals.write_evidence_snapshots)
    monkeypatch.setattr(approvals, "validate_data", validate)
    monkeypatch.setattr(approvals, "write_evidence_snapshots", snapshots)
    records = approve_reviewed_windows(["manual-2", "manual-0"], "reviewer", *paths)
    validate.assert_called_once()
    snapshots.assert_called_once()
    assert [r["id"] for r in records] == ["test-window-2", "test-window-0"]
    assert read_json(paths[1])["applications"] == records[::-1]
    assert (paths[1].parent / "predictions.json").exists()
    candidates = read_json(paths[0])["items"]
    assert candidates[1] == _candidate(1)
    for n in (0, 2):
        assert candidates[n]["status"] == "approved"
        assert candidates[n]["reviewedBy"] == "reviewer"
        assert candidates[n]["reviewedAt"][:10] == records[0]["verifiedAt"]
    assert [s["excerpt"] for s in snapshots.call_args.args[1]] == [
        candidates[n]["evidenceExcerpt"] for n in (2, 0)
    ]


@pytest.mark.parametrize(
    ("ids", "reviewer"),
    [
        ([], "reviewer"),
        (["manual-0", "manual-0"], "reviewer"),
        (["manual-0", "unknown"], "reviewer"),
        (["manual-0"], " "),
    ],
)
def test_requires_distinct_explicit_selection_and_reviewer(paths, ids, reviewer):
    with pytest.raises(ValueError):
        approve_reviewed_windows(ids, reviewer, *paths)


@pytest.mark.parametrize(
    "change",
    [
        {"type": "parser-date-change"},
        {"type": "adapter-new-window"},
        {"type": "adapter-window-change"},
        {"type": "reviewed-window-metadata"},
        {"status": "approved"},
        {"status": None},
        {"openingBasis": "inferred"},
        {"openingBasis": None},
        {"evidenceExcerpt": "  "},
        {"universityId": "different-school"},
        {"sourceUrl": "https://ethz.ch/other"},
        {"record": None},
        {"id": "manual-0"},
    ],
)
def test_invalid_or_ambiguous_second_candidate_rejects_whole_batch(paths, change):
    payload = read_json(paths[0])
    payload["items"][1].update(change)
    write_json(paths[0], payload)
    with pytest.raises(ValueError):
        approve_reviewed_windows(["manual-0", "manual-1"], "reviewer", *paths)
    assert read_json(paths[0]) == payload
    assert read_json(paths[1])["applications"] == []


@pytest.mark.parametrize("published", [True, False])
def test_manual_batch_never_replaces_a_record_id(paths, published):
    payload = read_json(paths[0])
    existing = payload["items"][0]["record"]
    if published:
        write_json(paths[1], {"applications": [existing]})
    else:
        payload["items"][1]["record"]["id"] = existing["id"]
        write_json(paths[0], payload)
    before = [path.read_bytes() for path in paths]
    with pytest.raises(ValueError, match="cannot replace|Duplicate application"):
        approve_reviewed_windows(["manual-0", "manual-1"], "reviewer", *paths)
    assert [path.read_bytes() for path in paths] == before


def test_validation_failure_preserves_all_files(paths):
    payload = read_json(paths[0])
    payload["items"][1]["record"]["round"] = "Round 0"
    write_json(paths[0], payload)
    before = [path.read_bytes() for path in paths]
    with pytest.raises(ValueError, match="duplicate semantic application window"):
        approve_reviewed_windows(["manual-0", "manual-1"], "reviewer", *paths)
    assert [path.read_bytes() for path in paths] == before
    assert set(paths[0].parent.iterdir()) == set(paths)
