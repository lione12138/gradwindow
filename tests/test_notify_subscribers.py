from __future__ import annotations

import hashlib
import importlib.util
import json
from datetime import date, datetime, timezone
from io import BytesIO
from pathlib import Path
from urllib.error import HTTPError

import pytest


def load_module():
    path = Path(__file__).parents[1] / "scripts" / "notify_subscribers.py"
    spec = importlib.util.spec_from_file_location("notify_subscribers", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_recently_opened_events_excludes_old_closed_and_untrusted_windows(monkeypatch):
    module = load_module()
    window = {
        "universityId": "example-university",
        "scopeType": "programme",
        "scopeId": "example-programme",
        "opensAt": "2026-11-20",
        "closesAt": "2026-12-01",
        "applicationUrl": "https://example.edu/apply",
        "sourceUrl": "https://example.edu/dates",
    }
    records = [
        {**window, "id": "today"},
        {**window, "id": "yesterday", "opensAt": "2026-11-19"},
        {**window, "id": "old", "opensAt": "2026-11-18"},
        {**window, "id": "future", "opensAt": "2026-11-21"},
        {
            **window,
            "id": "closed",
            "opensAt": "2026-11-19",
            "closesAt": "2026-11-19",
        },
        {
            **window,
            "id": "closes-before-today",
            "opensAt": "2026-11-19",
            "closesAt": "2026-11-20",
            "deadlineSemantics": "before",
        },
        {**window, "id": "needs-review"},
    ]
    files = {
        "applications.json": {"applications": records},
        "universities.json": {
            "universities": [
                {"id": "example-university", "school": "Example University"}
            ]
        },
        "programs.json": {
            "programs": [{"id": "example-programme", "name": "Example Programme"}]
        },
        "programme-groups.json": {"groups": []},
    }
    monkeypatch.setattr(module, "read_json", files.__getitem__)

    events = module.recently_opened_events(
        date(2026, 11, 20), record_trust_statuses={"needs-review": "needs-review"}
    )

    assert [event["id"] for event in events] == ["today", "yesterday"]
    assert all(event["program"] == "Example Programme" for event in events)
    assert all(event["applicationUrl"] == window["applicationUrl"] for event in events)


def test_empty_digest_succeeds_without_service_configuration(monkeypatch, capsys):
    module = load_module()
    monkeypatch.delenv("GRADWINDOW_SUBSCRIBE_URL", raising=False)
    monkeypatch.delenv("GRADWINDOW_NOTIFY_API_KEY", raising=False)

    assert module.notify([])
    assert "No newly opened" in capsys.readouterr().out


def test_notify_http_error_is_reported(
    monkeypatch,
    capsys,
) -> None:
    module = load_module()
    monkeypatch.setenv("GRADWINDOW_SUBSCRIBE_URL", "https://notify.example")
    monkeypatch.setenv("GRADWINDOW_NOTIFY_API_KEY", "bad-key")

    def fake_urlopen(_request, timeout):
        assert timeout == 45
        raise HTTPError(
            "https://notify.example/admin/notify",
            401,
            "Unauthorized",
            {},
            BytesIO(b'{"ok":false}'),
        )

    monkeypatch.setattr(module, "urlopen", fake_urlopen)

    ok = module.notify(
        [
            {
                "id": "window-1",
                "school": "Example University",
                "program": "MSc Example",
                "opensAt": "2026-07-01",
                "closesAt": "2026-07-31",
                "applicationUrl": "https://example.edu/apply",
                "sourceUrl": "https://example.edu/source",
            }
        ]
    )

    assert ok is False
    assert "HTTP 401 Unauthorized" in capsys.readouterr().err


class FakeResponse:
    def __init__(self, payload: dict) -> None:
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *_args) -> None:
        return None

    def read(self) -> bytes:
        return json.dumps(self.payload).encode("utf-8")


def test_notify_reports_provider_delivery_failures(monkeypatch, capsys) -> None:
    module = load_module()
    monkeypatch.setenv("GRADWINDOW_SUBSCRIBE_URL", "https://notify.example")
    monkeypatch.setenv("GRADWINDOW_NOTIFY_API_KEY", "shared-key")
    monkeypatch.setattr(
        module,
        "urlopen",
        lambda *_args, **_kwargs: FakeResponse({"ok": True, "sent": 1, "failed": 1}),
    )

    ok = module.notify(
        [
            {
                "id": "window-1",
                "school": "Example University",
                "program": "MSc Example",
                "opensAt": "2026-07-01",
                "closesAt": "2026-07-31",
                "applicationUrl": "https://example.edu/apply",
                "sourceUrl": "https://example.edu/source",
            }
        ]
    )

    assert ok is False
    assert "1 deliveries failed" in capsys.readouterr().out


def test_main_exits_nonzero_when_notification_fails(monkeypatch) -> None:
    module = load_module()
    monkeypatch.setattr(module, "recently_opened_events", lambda: [{"id": "window-1"}])
    monkeypatch.setattr(module, "notify", lambda _events: False)
    monkeypatch.setattr(module.sys, "argv", ["notify_subscribers.py"])

    with pytest.raises(SystemExit) as exc_info:
        module.main()

    assert exc_info.value.code == 1


def test_notify_normalizes_bearer_api_key(monkeypatch) -> None:
    module = load_module()
    captured: dict[str, str] = {}

    def fake_urlopen(request, timeout=45):
        captured["url"] = request.full_url
        captured["authorization"] = request.get_header("Authorization")
        return FakeResponse({"ok": True, "sent": 1, "failed": 0})

    monkeypatch.setenv("GRADWINDOW_SUBSCRIBE_URL", " https://example.edu/ ")
    monkeypatch.setenv(
        "GRADWINDOW_NOTIFY_API_KEY", "  " + "Bearer " + "demo-token" + " \n"
    )
    monkeypatch.setattr(module, "urlopen", fake_urlopen)

    assert module.notify([{"id": "example-window", "opensAt": "2026-07-10"}]) is True
    assert captured["url"] == "https://example.edu/admin/notify"
    assert captured["authorization"] == "Bearer " + "demo-token"


def test_notify_sends_a_large_event_set_in_one_digest_request(monkeypatch) -> None:
    module = load_module()
    requests: list[list[dict]] = []

    def fake_urlopen(request, timeout=45):
        assert timeout == 45
        requests.append(json.loads(request.data.decode("utf-8"))["events"])
        return FakeResponse({"ok": True, "sent": 1, "failed": 0})

    monkeypatch.setenv("GRADWINDOW_SUBSCRIBE_URL", "https://notify.example")
    monkeypatch.setenv("GRADWINDOW_NOTIFY_API_KEY", "shared-key")
    monkeypatch.setattr(module, "urlopen", fake_urlopen)
    events = [{"id": f"window-{index}"} for index in range(502)]

    assert module.notify(events) is True
    assert requests == [events]


def test_oversized_digest_is_rejected_before_request(monkeypatch, capsys) -> None:
    module = load_module()

    def unexpected_request(*args, **kwargs):
        pytest.fail("An oversized digest must not make a notification request")

    monkeypatch.setenv("GRADWINDOW_SUBSCRIBE_URL", "https://notify.example")
    monkeypatch.setenv("GRADWINDOW_NOTIFY_API_KEY", "shared-key")
    monkeypatch.setattr(module, "urlopen", unexpected_request)
    events = [{"id": f"window-{index}"} for index in range(1001)]

    assert module.notify(events) is False
    assert "digest limit is 1000" in capsys.readouterr().err


def test_deadline_events_require_current_open_windows_and_matching_evidence(
    monkeypatch,
):
    module = load_module()
    base = {
        "universityId": "example-university",
        "scopeType": "programme",
        "scopeId": "example-course",
        "intake": "Autumn 2027",
        "intakeDetails": {
            "label": "Autumn 2027",
            "term": "fall",
            "cycleYear": 2027,
            "startMonth": 9,
        },
        "round": "Round 1",
        "applicantCategories": ["local", "international"],
        "opensAt": "2026-12-30",
        "closesAt": "2026-12-31",
        "sourceUrl": "https://example.edu/dates",
        "applicationUrl": "http://example.edu/apply",
        "verifiedAt": "2026-12-29",
        "evidence": "Published dates for the first round.",
    }
    variants = {
        "tomorrow": {},
        "week": {
            "scopeType": "programme-group",
            "scopeId": "school",
            "closesAt": "2027-01-06",
        },
        "before": {
            "scopeType": "institution",
            "deadlineSemantics": "before",
            "closesAt": "2027-01-01",
        },
        "before-today": {"deadlineSemantics": "before"},
        "later": {"closesAt": "2027-01-01"},
        "future": {"opensAt": "2026-12-31"},
        "unknown": {},
        "untrusted": {},
        "missing": {},
        "mismatched": {},
        "empty": {"evidence": " "},
        "corrupt": {},
        "predicted": {"dataStatus": "predicted"},
    }
    files = {
        "applications.json": {
            "applications": [dict(base, id=k, **v) for k, v in variants.items()]
        },
        "universities.json": {
            "universities": [{"id": "example-university", "school": "Example"}]
        },
        "programs.json": {
            "programs": [{"id": "example-course", "name": "Example MSc"}]
        },
        "programme-groups.json": {"groups": [{"id": "school", "name": "School"}]},
        "applicant-categories.json": {
            "categories": [
                {"id": "local", "labelEn": "Local students"},
                {"id": "international", "labelEn": "International students"},
            ]
        },
    }
    monkeypatch.setattr(module, "read_json", files.__getitem__)
    monkeypatch.setattr(module, "load_checks", lambda: {})
    checksum = hashlib.sha256(base["evidence"].encode()).hexdigest()
    snapshot = {
        "universityId": base["universityId"],
        "sourceUrl": base["sourceUrl"],
        "finalUrl": base["sourceUrl"],
        "capturedAt": "2026-12-29T12:00:00Z",
        "contentType": "text/plain",
        "bytesRead": len(base["evidence"]),
        "truncated": False,
        "contentHash": checksum,
        "excerpt": base["evidence"],
        "excerptHash": checksum,
    }
    snapshots = {k: dict(snapshot, recordId=k) for k in variants if k != "missing"}
    snapshots["corrupt"]["excerpt"] = "Altered."
    snapshots["mismatched"]["sourceUrl"] = "https://example.edu/other"
    monkeypatch.setattr(
        module, "read_evidence_bundle", lambda *_: {"snapshots": snapshots}
    )
    statuses = {k: "current" for k in variants if k != "unknown"}
    statuses["untrusted"] = "needs-review"
    monkeypatch.setattr(module, "_current_record_trust_statuses", lambda day: statuses)

    def cutoff(row):
        assert row["dataStatus"] == "official"
        return "17:00+08:00" if row["id"] == "tomorrow" else None

    monkeypatch.setattr(module, "_official_cutoff", cutoff)
    events = module.deadline_events(date(2026, 12, 30))
    assert [e["id"] for e in events] == ["tomorrow", "week", "before"]
    assert events[0] == {
        "id": "tomorrow",
        "universityId": "example-university",
        "school": "Example",
        "schoolZh": "",
        "program": "Example MSc",
        "opensAt": "2026-12-30",
        "closesAt": "2026-12-31",
        "deadlineSemantics": "on",
        "cutoffTime": "17:00+08:00",
        "intake": "Autumn 2027",
        "round": "Round 1",
        "applicants": "Local students, International students",
        "sourceUrl": base["sourceUrl"],
        "applicationUrl": base["applicationUrl"],
    }
    assert events[1]["program"] == "School"
    assert events[2]["program"] == "Institution-level application window"
    assert events[2]["deadlineSemantics"] == "before"
    assert events[2]["cutoffTime"] == ""
    assert events[2]["closesAt"] == "2027-01-01"


def test_deadlines_cli_uses_utc_and_never_posts_during_dry_run(monkeypatch, capsys):
    module = load_module()

    class Clock:
        @staticmethod
        def now(tz):
            assert tz == timezone.utc
            return datetime(2026, 12, 31, 23, 59, tzinfo=tz)

    monkeypatch.setattr(module, "datetime", Clock)
    monkeypatch.setattr(module, "deadline_events", lambda day: [{"id": "event"}])
    monkeypatch.setattr(module, "notify", lambda *_a, **_kw: pytest.fail("sent email"))
    monkeypatch.setattr(module.sys, "argv", ["notify", "--deadlines", "--dry-run"])
    module.main()
    assert json.loads(capsys.readouterr().out) == {
        "day": "2026-12-31",
        "events": [{"id": "event"}],
    }


def test_deadlines_page_only_the_recipients_on_the_separate_endpoint(monkeypatch):
    module = load_module()
    monkeypatch.setenv("GRADWINDOW_SUBSCRIBE_URL", "https://notify.example")
    monkeypatch.setenv("GRADWINDOW_NOTIFY_API_KEY", "test-token")
    requests = []

    def send(request, timeout):
        assert request.full_url == "https://notify.example/admin/deadline-reminders"
        assert request.get_method() == "POST"
        assert request.get_header("Authorization") == "Bearer test-token"
        requests.append(json.loads(request.data))
        return FakeResponse(
            {"ok": True, "sent": 1, "failed": 0, "more": len(requests) == 1}
        )

    monkeypatch.setattr(module, "urlopen", send)
    day = date(2026, 12, 30)
    events = [{"id": str(i)} for i in range(1000)]
    assert module.notify([], deadline_day=day)
    assert not module.notify(events + [{"id": "more"}], deadline_day=day)
    assert requests == []
    assert module.notify(events, deadline_day=day)
    assert requests == [{"day": "2026-12-30", "events": events}] * 2


@pytest.mark.parametrize(
    ("response", "expected_requests"),
    [
        ({"ok": True, "sent": 1, "failed": 1, "more": True}, 2),
        ({"ok": True, "sent": 1, "failed": 0, "more": True}, 2),
        ({"ok": True, "sent": 1, "failed": 0}, 1),
    ],
)
def test_deadline_failure_exits_without_unbounded_retry(
    monkeypatch, response, expected_requests
):
    module = load_module()
    monkeypatch.setattr(module, "MAX_DEADLINE_BATCHES", 2)
    monkeypatch.setattr(module, "deadline_events", lambda day: [{"id": "event"}])
    monkeypatch.setenv("GRADWINDOW_SUBSCRIBE_URL", "https://notify.example")
    monkeypatch.setenv("GRADWINDOW_NOTIFY_API_KEY", "test-token")
    monkeypatch.setattr(module.sys, "argv", ["notify", "--deadlines"])
    requests = []

    def send(request, timeout):
        requests.append(request.full_url)
        return FakeResponse(response)

    monkeypatch.setattr(module, "urlopen", send)
    with pytest.raises(SystemExit) as error:
        module.main()
    assert error.value.code == 1
    assert len(requests) == expected_requests
