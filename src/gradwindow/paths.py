from __future__ import annotations

import os
from pathlib import Path


def _is_project_root(path: Path) -> bool:
    return (path / "pyproject.toml").is_file() and (
        path / "data" / "applications.json"
    ).is_file()


def _resolve_root() -> Path:
    override = os.environ.get("GRADWINDOW_ROOT")
    if override:
        return Path(override).expanduser().resolve()

    working_directory = Path.cwd().resolve()
    for candidate in (working_directory, *working_directory.parents):
        if _is_project_root(candidate):
            return candidate

    return Path(__file__).resolve().parents[2]


ROOT = _resolve_root()
DATA_DIR = ROOT / "data"
WEB_DIR = ROOT / "web"
EVIDENCE_DIR = DATA_DIR / "evidence"
OPS_DIR = DATA_DIR / "ops"
REPORTS_DIR = OPS_DIR / "reports"
SCHEMA_DIR = ROOT / "docs" / "schemas"
SITE_DIR = ROOT / "site"

UNIVERSITIES_PATH = DATA_DIR / "universities.json"
APPLICATIONS_PATH = DATA_DIR / "applications.json"
PREDICTIONS_PATH = DATA_DIR / "predictions.json"
RECURRING_WINDOWS_PATH = DATA_DIR / "recurring-windows.json"
REFRESH_STATUS_PATH = DATA_DIR / "refresh-status.json"
SOURCES_PATH = DATA_DIR / "sources.json"
MONITOR_STATE_PATH = OPS_DIR / "monitor-state.json"
MONITOR_REPORT_PATH = OPS_DIR / "monitor-report.json"
PROGRAMS_PATH = DATA_DIR / "programs.json"
PROGRAMME_GROUPS_PATH = DATA_DIR / "programme-groups.json"
APPLICANT_CATEGORIES_PATH = DATA_DIR / "applicant-categories.json"
WINDOW_POLICIES_PATH = DATA_DIR / "window-policies.json"
REVIEW_QUEUE_PATH = OPS_DIR / "review-queue.json"
COVERAGE_PATH = DATA_DIR / "coverage.json"
GLOBAL_RANKINGS_PATH = DATA_DIR / "global-rankings.json"
WINDOW_CANDIDATES_PATH = OPS_DIR / "window-candidates.json"
APPLICATION_SOURCE_STATE_PATH = OPS_DIR / "application-source-state.json"
PROGRAMME_CANDIDATES_PATH = OPS_DIR / "programme-candidates.json"
PROGRAMME_CATALOG_STATE_PATH = OPS_DIR / "programme-catalog-state.json"
PROGRAMME_ADAPTER_HEALTH_PATH = OPS_DIR / "programme-adapter-health.json"
PROGRAMME_ADAPTER_HEALTH_REPORT_PATH = REPORTS_DIR / "programme-adapter-health.md"
MASTERS_RENEWAL_PATH = REPORTS_DIR / "masters-renewal.json"
PUBLISHED_DATA_AUDIT_PATH = REPORTS_DIR / "published-data-audit.json"
PUBLISHED_DATA_AUDIT_REPORT_PATH = REPORTS_DIR / "published-data-audit.md"
PUBLISHED_RECONCILIATION_CANDIDATES_PATH = (
    OPS_DIR / "published-reconciliation-candidates.json"
)
GENERIC_PROGRAMME_DISCOVERY_CONFIG_PATH = OPS_DIR / "generic-programme-discovery.json"
GENERIC_PROGRAMME_DISCOVERY_REPORT_PATH = (
    REPORTS_DIR / "generic-programme-discovery-report.json"
)
GENERIC_SEED_DISCOVERY_REPORT_PATH = REPORTS_DIR / "generic-seed-discovery-report.json"
