from __future__ import annotations

import json
import subprocess
import sys

import pytest

from gradwindow import cli
from gradwindow.io import read_json


class FakeAdapter:
    university_id = "example-university"
    catalog_url = "https://example.edu/programmes"


@pytest.mark.parametrize("dry_run", [True, False])
def test_single_school_only_refreshes_partial_health_on_write(monkeypatch, dry_run):
    calls = []
    report = {"status": "ok", "universityId": FakeAdapter.university_id}
    argv = ["gradwindow", "discover-programmes", "--university", "glasgow"]
    monkeypatch.setattr(sys, "argv", argv + (["--dry-run"] if dry_run else []))
    monkeypatch.setitem(cli.PROGRAMME_ADAPTERS, "glasgow", FakeAdapter)
    monkeypatch.setattr(cli, "discover_programmes", lambda adapter, **kw: report)
    monkeypatch.setattr(cli, "generate_recurring_windows", lambda: None)
    monkeypatch.setattr(
        cli,
        "update_adapter_health",
        lambda reports, partial: calls.append((reports, partial)),
    )
    cli.main()
    assert calls == ([] if dry_run else [([{**report, "adapter": "glasgow"}], True)])


def test_pipeline_discovery_report_returns_success_payload(monkeypatch) -> None:
    def fake_discover(adapter, *, dry_run=False):
        assert isinstance(adapter, FakeAdapter)
        assert dry_run is False
        return {"status": "ok", "catalogProgrammes": 3}

    monkeypatch.setattr(cli, "discover_programmes", fake_discover)

    report = cli._pipeline_discovery_report("example", FakeAdapter)

    assert report == {
        "status": "ok",
        "catalogProgrammes": 3,
        "adapter": "example",
    }


def test_pipeline_discovery_report_converts_adapter_failure(monkeypatch) -> None:
    def fake_discover(_adapter, *, dry_run=False):
        assert dry_run is True
        raise RuntimeError("HTTP 403")

    monkeypatch.setattr(cli, "discover_programmes", fake_discover)

    report = cli._pipeline_discovery_report("example", FakeAdapter, dry_run=True)

    assert report.pop("checkedAt")
    assert report == {
        "status": "error",
        "adapter": "example",
        "universityId": "example-university",
        "sourceUrl": "https://example.edu/programmes",
        "errorType": "RuntimeError",
        "message": "HTTP 403",
        "dryRun": True,
    }


def test_pipeline_discovery_report_preserves_transport_diagnostics(monkeypatch) -> None:
    def fake_discover(_adapter, *, dry_run=False):
        error = RuntimeError("HTTP 403")
        error.transport_diagnostics = {
            "directFailures": 1,
            "fallbackAttempts": 1,
            "fallbackFailures": 1,
            "failureKinds": {"blocked": 1},
        }
        raise error

    monkeypatch.setattr(cli, "discover_programmes", fake_discover)

    report = cli._pipeline_discovery_report("example", FakeAdapter)

    assert report["adapterDiagnostics"]["transport"] == {
        "directFailures": 1,
        "fallbackAttempts": 1,
        "fallbackFailures": 1,
        "failureKinds": {"blocked": 1},
    }


def test_run_dedicated_discovery_returns_only_successful_university_ids(
    monkeypatch,
) -> None:
    class FirstAdapter:
        university_id = "first-university"

    class SecondAdapter:
        university_id = "second-university"

    monkeypatch.setattr(
        cli,
        "PROGRAMME_ADAPTERS",
        {"first": FirstAdapter, "second": SecondAdapter},
    )
    monkeypatch.setattr(
        cli,
        "_run_dedicated_adapter_process",
        lambda name, _factory, dry_run=False, timeout_seconds=900: {
            "status": "ok" if name == "first" else "error",
            "universityId": f"{name}-university",
            "dryRun": dry_run,
            "timeoutSeconds": timeout_seconds,
        },
    )

    reports, successful_ids = cli._run_dedicated_discovery(dry_run=True)

    assert [report["status"] for report in reports] == ["ok", "error"]
    assert successful_ids == {"first-university"}


def test_dedicated_adapter_process_converts_timeout_to_maintenance_report(
    monkeypatch,
) -> None:
    def fake_run(*args, **kwargs):
        raise subprocess.TimeoutExpired(args[0], timeout=kwargs["timeout"])

    monkeypatch.setattr(cli.subprocess, "run", fake_run)

    report = cli._run_dedicated_adapter_process(
        "example",
        FakeAdapter,
        dry_run=True,
        timeout_seconds=12,
    )

    assert report.pop("checkedAt")
    assert report == {
        "status": "error",
        "adapter": "example",
        "universityId": "example-university",
        "sourceUrl": "https://example.edu/programmes",
        "errorType": "TimeoutError",
        "message": "Dedicated adapter exceeded the 12-second pipeline limit.",
        "dryRun": True,
        "timeoutSeconds": 12,
    }


def test_approve_all_programmes_uses_all_pending_candidate_universities(
    monkeypatch,
    tmp_path,
) -> None:
    approved = []
    candidates_path = tmp_path / "programme-candidates.json"
    candidates_path.write_text(
        json.dumps(
            {
                "items": [
                    {
                        "id": "new-programme:a",
                        "type": "new-programme",
                        "status": "pending",
                        "universityId": "generic-university",
                    },
                    {
                        "id": "new-programme:b",
                        "type": "new-programme",
                        "status": "approved",
                        "universityId": "already-approved-university",
                    },
                    {
                        "id": "other:c",
                        "type": "other",
                        "status": "pending",
                        "universityId": "other-university",
                    },
                    {
                        "id": "new-programme:d",
                        "type": "new-programme",
                        "status": "pending",
                        "universityId": "adapter-university",
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(cli, "PROGRAMME_CANDIDATES_PATH", candidates_path)

    def fake_approve_programme_candidates(*, university_id, reviewer, parsed_only):
        approved.append((university_id, reviewer, parsed_only))
        return {"promotedProgrammes": 1, "promotedWindows": 2}

    monkeypatch.setattr(
        cli,
        "approve_programme_candidates",
        fake_approve_programme_candidates,
    )

    report = cli._approve_all_programmes(reviewer="codex", parsed_only=False)

    assert approved == [
        ("adapter-university", "codex", False),
        ("generic-university", "codex", False),
    ]
    assert report == {
        "adapter-university": {"promotedProgrammes": 1, "promotedWindows": 2},
        "generic-university": {"promotedProgrammes": 1, "promotedWindows": 2},
    }


def test_auto_approve_programmes_isolates_one_university_failure(monkeypatch) -> None:
    calls = []

    def fake_approve_programme_candidates(*, university_id, reviewer, parsed_only):
        calls.append((university_id, reviewer, parsed_only))
        if university_id == "broken-university":
            raise ValueError("source URL is outside official domains")
        return {"promotedProgrammes": 2, "promotedWindows": 1}

    monkeypatch.setattr(
        cli,
        "approve_programme_candidates",
        fake_approve_programme_candidates,
    )

    report = cli._auto_approve_programmes(
        {"healthy-university", "broken-university"},
        reviewer="automated-policy",
    )

    assert calls == [
        ("broken-university", "automated-policy", False),
        ("healthy-university", "automated-policy", False),
    ]
    assert report["broken-university"] == {
        "status": "error",
        "errorType": "ValueError",
        "message": "source URL is outside official domains",
    }
    assert report["healthy-university"] == {
        "promotedProgrammes": 2,
        "promotedWindows": 1,
    }


def test_dedicated_progress_survives_interruption_and_starts_fresh(
    monkeypatch, tmp_path
):
    path = tmp_path / "dedicated-discovery.json"
    monkeypatch.setattr(
        cli, "PROGRAMME_ADAPTERS", {"first": FakeAdapter, "second": FakeAdapter}
    )

    def run(name, _factory, **_kwargs):
        snapshot = read_json(path)
        assert snapshot["activeAdapter"] == name
        if name == "second":
            raise KeyboardInterrupt
        return {"status": "ok", "adapter": name, "universityId": "first-university"}

    monkeypatch.setattr(cli, "_run_dedicated_adapter_process", run)
    with pytest.raises(KeyboardInterrupt):
        cli._run_dedicated_discovery(report_path=path)
    partial = read_json(path)
    assert partial["status"] == "running"
    assert partial["completed"] == 1
    assert partial["activeAdapter"] == "second"
    assert partial["results"][0]["adapter"] == "first"

    monkeypatch.setattr(cli, "PROGRAMME_ADAPTERS", {})
    cli._run_dedicated_discovery(report_path=path)
    finished = read_json(path)
    assert finished["status"] == "completed"
    assert finished["activeAdapter"] is None
    assert finished["results"] == []
