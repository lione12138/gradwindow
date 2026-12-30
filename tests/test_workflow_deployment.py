import os
import re
import shutil
import subprocess
from pathlib import Path
from textwrap import dedent

import pytest


def _concurrency_group(workflow: str) -> str:
    match = re.search(r"(?m)^concurrency:\s*\n\s+group:\s*(\S+)", workflow)
    assert match is not None
    return match.group(1)


def test_monitor_status_workflow_deploys_the_status_it_publishes() -> None:
    workflow = Path(".github/workflows/publish-monitor-status.yml").read_text(
        encoding="utf-8"
    )

    assert "pages: write" in workflow
    assert "id-token: write" in workflow
    assert "npm ci" in workflow
    assert "gradwindow build-site --bundle" in workflow
    assert "actions/upload-pages-artifact@v5" in workflow
    assert "actions/deploy-pages@v5" in workflow
    assert "gh workflow run tests.yml" not in workflow


def test_browser_tests_and_pages_build_use_the_same_tracker_bundle() -> None:
    workflow = Path(".github/workflows/tests.yml").read_text(encoding="utf-8")
    build, browser = workflow.split("\n  build:\n")[1].split("\n  e2e:\n")
    for job in (build, browser):
        assert job.index("npm ci") < job.index("gradwindow build-site --bundle")


def test_daily_refresh_waits_for_tests_and_pages_deployment() -> None:
    update_workflow = Path(".github/workflows/update-data.yml").read_text(
        encoding="utf-8"
    )
    pages_workflow = Path(".github/workflows/pages.yml").read_text(encoding="utf-8")

    assert "Test and deploy refreshed production site" in update_workflow
    assert 'gh run watch "$tests_run_id"' in update_workflow
    assert "gh workflow run pages.yml" in update_workflow
    assert 'gh run watch "$pages_run_id"' in update_workflow
    assert "workflow_dispatch:" in pages_workflow
    assert "tests_run_id:" in pages_workflow
    assert "github.event.workflow_run.id || inputs.tests_run_id" in pages_workflow


def test_pages_uploads_in_a_separate_job_before_deploying_and_notifying() -> None:
    workflow = Path(".github/workflows/pages.yml").read_text(encoding="utf-8")
    prepare, deploy = workflow.split("\n  deploy:\n")
    assert "\n  prepare:\n" in prepare
    assert "github.event.workflow_run.conclusion == 'success'" in prepare
    assert "github.event.workflow_run.head_branch == 'main'" in prepare
    assert "needs: prepare" in deploy
    assert "name: github-pages" in deploy
    assert "actions/upload-pages-artifact@v5" in prepare
    assert "actions/upload-pages-artifact" not in deploy
    for job in (prepare, deploy):
        assert "name: site-build" in job
        assert (
            "run-id: ${{ github.event.workflow_run.id || inputs.tests_run_id }}" in job
        )
    assert deploy.index("actions/deploy-pages@v5") < deploy.index(
        "python3 scripts/submit_indexnow.py"
    )
    assert "--sitemap site/sitemap.xml" in deploy
    assert "--key-file site/" in deploy


def test_homepage_probe_checks_the_deployed_body_with_bounded_requests() -> None:
    workflow = Path(".github/workflows/pages.yml").read_text(encoding="utf-8")
    publication, probe = workflow.split("- name: Check public homepage delivery")
    assert "actions/deploy-pages@" in publication
    assert "continue-on-error: true" in probe
    assert "--max-time 12" in probe
    assert "https://gradwindow.com/" in probe
    assert "%{time_starttransfer}" in probe
    assert "%{time_total}" in probe
    assert "cmp -s site/index.html" in probe
    assert "::warning::" in probe


@pytest.mark.parametrize(
    (
        "merge_status",
        "api_status",
        "merged",
        "actual_head",
        "expected_head",
        "calls",
        "success",
    ),
    [
        (0, 1, False, "a" * 40, "a" * 40, ["merge"], True),
        (1, 0, True, "a" * 40, "a" * 40, ["merge", "api"], True),
        (1, 0, True, "b" * 40, "a" * 40, ["merge", "api"], False),
        (1, 0, False, "a" * 40, "a" * 40, ["merge", "api"], False),
        (1, 1, True, "a" * 40, "a" * 40, ["merge", "api"], False),
        (1, 0, True, "a" * 40, "", [], False),
    ],
)
def test_merge_step_verifies_the_expected_head_after_an_error(
    merge_status, api_status, merged, actual_head, expected_head, calls, success
) -> None:
    bash = shutil.which("bash")
    if bash is None or "WindowsApps" in Path(bash).parts:
        pytest.skip("Bash is required to exercise the GitHub Actions shell step")

    workflow = Path(".github/workflows/update-data.yml").read_text(encoding="utf-8")
    merge_step = workflow.split("- name: Merge validated data publication", 1)[1].split(
        "- name:", 1
    )[0]
    assert (
        "EXPECTED_HEAD: ${{ steps.data-pr.outputs.pull-request-head-sha }}"
        in merge_step
    )
    run = dedent(merge_step.split("run: |\n", 1)[1])
    fake_gh = """
    gh() {
      case "$1 $2" in
        'pr merge')
          echo merge >&2
          [[ "$*" == "pr merge 259 --repo example/repo --squash --delete-branch --match-head-commit $EXPECTED_HEAD" ]] || exit 70
          return "$MERGE_STATUS"
          ;;
        'api repos/example/repo/pulls/259')
          echo api >&2
          [[ "$3" == --jq && "$4" == 'select(.merged == true) | .head.sha' ]] || exit 70
          if [[ "$MERGED" == True ]]; then
            echo "$ACTUAL_HEAD"
          fi
          return "$API_STATUS"
          ;;
        *) exit 70 ;;
      esac
    }
    """
    result = subprocess.run(
        [bash, "--noprofile", "--norc", "-eo", "pipefail", "-c", fake_gh + run],
        env={
            **os.environ,
            "GITHUB_REPOSITORY": "example/repo",
            "PR_NUMBER": "259",
            "EXPECTED_HEAD": expected_head,
            "MERGE_STATUS": str(merge_status),
            "API_STATUS": str(api_status),
            "MERGED": str(merged),
            "ACTUAL_HEAD": actual_head,
        },
        capture_output=True,
        encoding="utf-8",
        check=False,
    )
    assert result.returncode == (0 if success else 1), result.stderr
    assert [
        line for line in result.stderr.splitlines() if line in {"merge", "api"}
    ] == calls


def test_adapter_health_issue_is_updated_before_data_pr_cleans_worktree() -> None:
    workflow = Path(".github/workflows/update-data.yml").read_text(encoding="utf-8")

    health_issue_step = workflow.index("- name: Maintain one adapter-health issue")
    data_pr_step = workflow.index(
        "- name: Open or update automated data publication pull request"
    )

    assert health_issue_step < data_pr_step
    assert "notification_due=" in workflow
    assert "notification_reason=" in workflow
    assert 'if [ "$NOTIFICATION_DUE" = "true" ]; then' in workflow
    assert "Weekly consolidated adapter-maintenance reminder" in workflow


def test_data_writing_workflows_share_one_concurrency_lock() -> None:
    update_workflow = Path(".github/workflows/update-data.yml").read_text(
        encoding="utf-8"
    )
    monitor_workflow = Path(".github/workflows/publish-monitor-status.yml").read_text(
        encoding="utf-8"
    )

    assert _concurrency_group(update_workflow) == "application-data-state-writes"
    assert _concurrency_group(monitor_workflow) == "application-data-state-writes"
    assert "cancel-in-progress: false" in update_workflow
    assert "cancel-in-progress: false" in monitor_workflow

    pull_position = monitor_workflow.index("git pull --ff-only origin main")
    scan_position = monitor_workflow.index("gradwindow monitor --workers 16")
    commit_position = monitor_workflow.index(
        'git commit -m "chore: publish daily monitoring status"'
    )
    assert pull_position < scan_position < commit_position
    assert "git pull --rebase origin main" not in monitor_workflow


def test_data_workflows_maintain_failure_issues_without_comment_spam() -> None:
    update_workflow = Path(".github/workflows/update-data.yml").read_text(
        encoding="utf-8"
    )
    monitor_workflow = Path(".github/workflows/publish-monitor-status.yml").read_text(
        encoding="utf-8"
    )

    assert "Maintain update workflow failure issue" in update_workflow
    assert 'title="Application-data refresh failed"' in update_workflow
    assert "timeout-minutes: 240" in update_workflow
    assert 'PYTHONUNBUFFERED: "1"' in update_workflow
    assert 'if [ "$JOB_STATUS" != "success" ]; then' in update_workflow
    assert "Maintain monitoring workflow failure issue" in monitor_workflow
    assert 'title="Monitoring-status publication failed"' in monitor_workflow
    assert "gh issue comment" not in monitor_workflow


def test_pipeline_diagnostics_survive_failure_without_allowing_publication() -> None:
    workflow = Path(".github/workflows/update-data.yml").read_text(encoding="utf-8")
    pipeline = workflow.split("- name: Run daily pipeline", 1)[1].split("- uses:", 1)[0]
    collect = workflow.split("- name: Collect daily pipeline diagnostics", 1)[1].split(
        "- name:", 1
    )[0]
    upload = workflow.split("- name: Retain daily pipeline diagnostics", 1)[1].split(
        "- name:", 1
    )[0]
    publication = workflow.split(
        "- name: Open or update automated data publication pull request", 1
    )[1].split("- name:", 1)[0]

    assert "set -o pipefail" in pipeline
    assert '2>&1 | tee "$RUNNER_TEMP/daily-pipeline.log"' in pipeline
    assert "continue-on-error" not in pipeline
    assert "always() &&" in collect
    assert "steps.daily_pipeline.outcome != 'skipped'" in collect
    assert "always() &&" in upload
    assert "steps.pipeline_diagnostics.outcome == 'success'" in upload
    assert "actions/upload-artifact@v7" in upload
    assert "retention-days: 14" in upload
    assert "path: ${{ runner.temp }}/daily-pipeline-diagnostics/" in upload
    assert "always()" not in publication
    assert "continue-on-error" not in publication
    assert workflow.index("- name: Retain daily pipeline diagnostics") < workflow.index(
        "- name: Open or update automated data publication pull request"
    )
