"""Request at most one full refresh after a failed schedule and a validated push."""

from __future__ import annotations

import json
import os
import subprocess
from datetime import datetime, timezone

from .io import read_json
from .masters_maintenance import full_refresh_status
from .paths import REFRESH_STATUS_PATH


def _gh(*args: str) -> str:
    return subprocess.check_output(["gh", *args], text=True, timeout=60).strip()


def _latest(event: str) -> dict | None:
    runs = json.loads(
        _gh(
            "run",
            "list",
            "--workflow",
            "update-data.yml",
            "--branch",
            "main",
            "--event",
            event,
            "--limit",
            "1",
            "--json",
            "createdAt,status,conclusion",
        )
    )
    return runs[0] if runs else None


def retry_due(scheduled: dict | None, manual: dict | None) -> bool:
    if (
        not scheduled
        or scheduled["status"] != "completed"
        or scheduled["conclusion"] != "failure"
    ):
        return False
    # Any dispatch after the failed schedule consumes this retry, even if
    # it failed or only updated translations. Never race an active dispatch.
    return not manual or (
        manual["status"] == "completed" and manual["createdAt"] < scheduled["createdAt"]
    )


def recover(refresh: dict, *, now: datetime, sha: str) -> None:
    if full_refresh_status(refresh, now)["status"] != "stale":
        return
    if not retry_due(_latest("schedule"), _latest("workflow_dispatch")):
        print("No missed schedule eligible for recovery.")
        return
    if _gh("api", "repos/{owner}/{repo}/commits/main", "--jq", ".sha") != sha:
        print("A newer main commit must pass push validation first.")
        return
    print("Requesting one full refresh after the failed schedule.")
    print(
        _gh(
            "workflow",
            "run",
            "update-data.yml",
            "--ref",
            "main",
            "-f",
            "translation_only=false",
        )
    )


if __name__ == "__main__":
    recover(
        read_json(REFRESH_STATUS_PATH),
        now=datetime.now(timezone.utc),
        sha=os.environ["GITHUB_SHA"],
    )
