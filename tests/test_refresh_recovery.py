import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from gradwindow import refresh_recovery

NOW = datetime(2026, 12, 24, 6, tzinfo=timezone.utc)
FAILED = {
    "createdAt": "2026-12-23T11:30:39Z",
    "status": "completed",
    "conclusion": "failure",
}


@pytest.mark.parametrize(
    ("scheduled", "manual", "expected"),
    [
        (FAILED, None, True),
        (FAILED, {**FAILED, "createdAt": "2026-12-20T10:00:00Z"}, True),
        (None, None, False),
        ({**FAILED, "status": "queued"}, None, False),
        ({**FAILED, "conclusion": "success"}, None, False),
        ({**FAILED, "conclusion": "cancelled"}, None, False),
        (FAILED, FAILED, False),
        (FAILED, {**FAILED, "createdAt": "2026-12-24T01:00:00Z"}, False),
        (
            FAILED,
            {**FAILED, "status": "pending", "createdAt": "2026-12-18T10:00:00Z"},
            False,
        ),
    ],
)
def test_one_retry_per_failed_schedule(scheduled, manual, expected):
    assert refresh_recovery.retry_due(scheduled, manual) is expected


@pytest.mark.parametrize(
    ("age", "head", "expected"),
    [(48, "abc", False), (49, "def", False), (49, "abc", True)],
)
def test_dispatch_only_from_current_validated_main(monkeypatch, age, head, expected):
    from datetime import timedelta

    calls = []

    def fake_gh(*args):
        calls.append(args)
        if args[0] == "api":
            return head
        if args[0] == "run":
            assert "--branch" in args and args[args.index("--branch") + 1] == "main"
            return json.dumps([FAILED] if "schedule" in args else [])
        assert args == (
            "workflow",
            "run",
            "update-data.yml",
            "--ref",
            "main",
            "-f",
            "translation_only=false",
        )
        return ""

    monkeypatch.setattr(refresh_recovery, "_gh", fake_gh)
    refresh_recovery.recover(
        {"lastSuccessfulMonitoringRun": (NOW - timedelta(hours=age)).isoformat()},
        now=NOW,
        sha="abc",
    )
    assert sum(call[0] == "workflow" for call in calls) == int(expected)
    if age == 48:
        assert not calls


def test_only_validated_push_can_request_recovery():
    workflow = Path(".github/workflows/update-data.yml").read_text("utf-8")
    before, after = workflow.split("      - name: Recover a missed full refresh")
    assert "- name: Validate pushed data" in before
    step = after.split("      - uses:", 1)[0]
    assert "if: github.event_name == 'push'" in step
    assert "python -m gradwindow.refresh_recovery" in step
    assert "always()" not in step
