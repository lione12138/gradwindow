from __future__ import annotations

import json
import re
from datetime import date
from html import escape
from html.parser import HTMLParser
from pathlib import Path

import pytest

import gradwindow.frontend as frontend
import gradwindow.site as site
from gradwindow.io import read_json
from gradwindow.paths import ROOT, SITE_DIR, WEB_DIR
from gradwindow.site import build_site

ANALYTICS_BEACON = "https://static.cloudflareinsights.com/beacon.min.js"


def test_primary_cycle_follows_live_official_dates_before_forecasts():
    today = date(2031, 12, 20)
    current = {
        "opensAt": "2031-12-01",
        "closesAt": "2032-01-01",
        "intakeDetails": {"cycleYear": 2032},
    }
    forecasts = [{**current, "intakeDetails": {"cycleYear": 2033}}] * 10
    assert site.primary_cycle_year(forecasts, today, [current]) == 2032
    expired = {**current, "closesAt": "2031-12-20", "deadlineSemantics": "before"}
    assert site.primary_cycle_year(forecasts, today, [expired]) == 2033
    assert site.primary_cycle_year([], today, []) == 2032


def test_university_calendar_uses_last_submission_day_for_exclusive_deadlines():
    record = {
        "round": "Non-local Applicants",
        "scopeType": "programme",
        "scopeId": "Science",
        "closesAt": "2028-03-01",
        "applicationUrl": "https://example.edu/apply",
        "sourceUrl": "https://example.edu/deadlines",
    }
    calendar = site.render_university_calendar(
        "Example",
        [
            {**record, "id": kind, "deadlineSemantics": kind}
            for kind in ("before", "on")
        ],
        {},
        {},
    )
    _, before, inclusive = calendar.split("BEGIN:VEVENT")
    assert "DTSTART;VALUE=DATE:20280229\r\nDTEND;VALUE=DATE:20280301" in before
    assert (
        "SUMMARY:Example: Science (Non-local Applicants) submit before 2028-03-01"
        in before
    )
    assert (
        "DESCRIPTION:Verified official application deadline. Submit before 2028-03-01."
        in before
    )
    assert "DTSTART;VALUE=DATE:20280301\r\nDTEND;VALUE=DATE:20280302" in inclusive
    assert "SUMMARY:Example: Science application deadline\r\n" in inclusive
    assert "submit before" not in inclusive.lower()


def test_home_snapshot_counts_all_sources_and_labels_the_preview(monkeypatch) -> None:
    schools = [
        {"id": key, "school": key, "qsRank": rank, "qsPosition": rank}
        for rank, key in enumerate(("a", "b", "c", "d"), start=1)
    ]
    schools.append({"id": "other", "school": "Outside the QS view"})
    window = {"opensAt": "2031-01-01", "closesAt": "2031-03-01"}
    official = [
        {**window, "id": key, "universityId": key, "applicationUrl": "#"}
        for key in ("d", "b", "c")
    ]
    fixtures = {
        site.UNIVERSITIES_PATH: {"universities": schools},
        site.APPLICATIONS_PATH: {
            "meta": {"updatedAt": "2031-01-01"},
            "applications": official,
        },
        site.RECURRING_WINDOWS_PATH: {
            "recurringWindows": [
                {**window, "universityId": "a"},
                {**window, "universityId": "b", "opensAt": "2031-01-30"},
            ]
        },
        site.PREDICTIONS_PATH: {
            "predictions": [
                {**window, "universityId": "b"},
                {**window, "universityId": "c"},
                {**window, "universityId": "other"},
                {**window, "universityId": "d", "opensAt": "2031-02-20"},
                {**window, "universityId": "a", "closesAt": "2031-01-10"},
            ]
        },
        site.WINDOW_POLICIES_PATH: {"policies": []},
        site.COVERAGE_PATH: {"universities": []},
    }
    monkeypatch.setattr(site, "read_json", fixtures.get)
    audit = {"recordTrustStatuses": {"b": "current", "d": "current", "c": "review"}}
    snapshot = site.home_snapshot(date(2031, 1, 15), published_audit=audit)
    assert snapshot["open_universities"] == "4"
    assert snapshot["open_windows"] == "5"
    assert snapshot["upcoming_universities"] == "1"
    assert snapshot["future_universities"] == "1"
    assert snapshot["closed_universities"] == "1"
    assert snapshot["official_windows"] == "2"
    assert snapshot["featured_upcoming_links"] == ""
    assert re.findall(r"university/(\w+)/", snapshot["featured_open_links"]) == [
        "b",
        "d",
    ]
    preview = snapshot["open_preview"]
    assert re.findall(
        r'data-preview-school="(\w+)" data-preview-source="(\w+)"', preview
    ) == [
        ("b", "official"),
        ("d", "official"),
        ("a", "recurring"),
        ("b", "predicted"),
        ("c", "predicted"),
    ]
    assert "Recurring policy" in preview and "固定周期" in preview
    assert "Estimate" in preview and "预测" in preview
    assert snapshot["monitoring_health_zh"] == "监控延迟"
    assert '<a href="./university/b/">' in preview
    assert '<time datetime="2031-03-01">2031-03-01</time>' in preview
    assert 'data-preview-date="2031-01-16"' in snapshot["local_previews"]
    assert 'data-preview-date="2031-01-18"' not in snapshot["local_previews"]

    fixtures[site.REFRESH_STATUS_PATH] = {
        "lastSuccessfulMonitoringRun": "2031-01-15T06:00:00Z"
    }
    health = {"updatedAt": "2031-01-15T06:00:00Z"}
    fixtures[site.PROGRAMME_ADAPTER_HEALTH_PATH] = {"meta": health}
    empty = site.home_snapshot(date(2031, 1, 15), published_audit=audit)
    assert empty["monitoring_health"] == "Monitoring delayed"
    assert empty["monitoring_health_zh"] == "监控延迟"
    health["summary"] = {"healthyAdapters": 3, "totalAdapters": 4}
    current = site.home_snapshot(date(2031, 1, 15), published_audit=audit)
    assert current["monitoring_health_zh"] == "适配器 3/4 正常"


def test_local_preview_checks_each_boundary_and_separates_estimates():
    first = {"universityId": "a", "opensAt": "2031-01-15", "closesAt": "2031-01-16"}
    later = {**first, "closesAt": "2031-01-20"}
    earlier = {**first, "deadlineSemantics": "before"}
    sources = {"official": [later, first, earlier], "predicted": [first]}
    schools = {"a": {"qsRank": 1, "qsPosition": 1, "school": "A & B"}}
    _, counts, nearest, _ = site._preview_day(sources, {"a"}, date(2031, 1, 15))
    assert nearest["official", "a"] == earlier
    assert nearest["predicted", "a"] == first
    html = site.open_school_preview(counts, schools, nearest)
    assert "A &amp; B" in html and html.count("Next deadline before") == 1
    _, counts, nearest, _ = site._preview_day(sources, {"a"}, date(2031, 1, 16))
    assert counts["official"]["a"] == 2 and nearest["official", "a"] == first
    _, counts, nearest, _ = site._preview_day(sources, {"a"}, date(2031, 1, 17))
    assert counts["official"]["a"] == 1 and nearest["official", "a"] == later
    assert not counts["predicted"]


def test_build_site_shows_current_data_and_checks_with_an_older_successful_run(
    tmp_path, monkeypatch
) -> None:
    last_completed = "2026-11-05T13:38:00+00:00"
    data_refreshed = "2026-11-20T15:27:00+00:00"
    source_checked = "2026-11-20T14:22:00+00:00"
    timestamps = {
        site.APPLICATIONS_PATH: {"meta": {"updatedAt": data_refreshed}},
        site.MONITOR_STATE_PATH: {"meta": {"checkedAt": "2026-11-20T14:20:00+00:00"}},
        site.APPLICATION_SOURCE_STATE_PATH: {"meta": {"checkedAt": source_checked}},
        site.REFRESH_STATUS_PATH: {
            "dataRefreshedAt": last_completed,
            "pageCheckedAt": last_completed,
            "lastSuccessfulMonitoringRun": last_completed,
        },
    }

    def fixture_read(path, *args):
        return {**read_json(path, *args), **timestamps.get(path, {})}

    monkeypatch.setattr(site, "read_json", fixture_read)
    monkeypatch.setattr(frontend, "read_json", fixture_read)
    index = build_site(tmp_path).read_text(encoding="utf-8")
    assert "Data refreshed: November 20, 2026" in index
    assert "Page checked: November 20, 2026" in index
    assert "Last successful monitoring run: November 5, 2026" in index
    expected = {
        "dataRefreshedAt": data_refreshed,
        "pageCheckedAt": source_checked,
        "lastSuccessfulMonitoringRun": last_completed,
    }
    standalone = read_json(tmp_path / "data" / "refresh-status.json")
    bundled = read_json(tmp_path / "data" / "frontend-index.json")["meta"][
        "refreshStatus"
    ]
    for key, value in expected.items():
        assert standalone[key] == bundled[key] == value


class MetaDescriptionParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.description = ""
        self.robots = ""

    def handle_starttag(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
    ) -> None:
        values = dict(attrs)
        if tag != "meta":
            return
        if values.get("name") == "description":
            self.description = values.get("content") or ""
        if values.get("name") == "robots":
            self.robots = values.get("content") or ""


@pytest.mark.parametrize("target_name", ["root", "ancestor", "src", "data"])
def test_build_site_rejects_dangerous_output_paths(
    tmp_path,
    monkeypatch,
    target_name,
) -> None:
    project_root = tmp_path / "project"
    project_root.mkdir()
    fake_site_dir = project_root / "site"
    targets = {
        "root": project_root,
        "ancestor": tmp_path,
        "src": project_root / "src",
        "data": project_root / "data",
    }
    target = targets[target_name]
    target.mkdir(parents=True, exist_ok=True)
    marker = target / "must-not-be-deleted.txt"
    marker.write_text("source data", encoding="utf-8")
    monkeypatch.setattr(site, "ROOT", project_root)
    monkeypatch.setattr(site, "SITE_DIR", fake_site_dir)

    with pytest.raises(ValueError, match="Refusing to build"):
        build_site(target)

    assert marker.read_text(encoding="utf-8") == "source data"


def test_build_site_accepts_default_site_directory() -> None:
    assert site._safe_build_output_dir(SITE_DIR) == SITE_DIR.resolve()


def test_seo_aggregate_filter_removes_quarantined_official_and_predictions() -> None:
    official = [
        {"id": "safe"},
        {"id": "suspicious"},
    ]
    predictions = [
        {"id": "prediction-safe", "basedOnRecordId": "safe"},
        {"id": "prediction-suspicious", "basedOnRecordId": "suspicious"},
    ]

    filtered_official, filtered_predictions = site.filter_seo_aggregate_records(
        official,
        predictions,
        {"suspicious"},
    )

    assert filtered_official == [{"id": "safe"}]
    assert filtered_predictions == [
        {"id": "prediction-safe", "basedOnRecordId": "safe"}
    ]


def test_seo_excludes_every_non_current_published_record() -> None:
    assert site.seo_excluded_record_ids(
        {
            "recordTrustStatuses": {
                "safe": "current",
                "date-change": "needs-review",
                "missing": "stale",
                "blocked-source": "source-unavailable",
            }
        }
    ) == {"date-change", "missing", "blocked-source"}


def test_frontend_sources_are_grouped_outside_repository_root() -> None:
    assert (WEB_DIR / "index.html").exists()
    assert (WEB_DIR / "app.js").exists()
    assert (WEB_DIR / "styles.css").exists()
    assert not (ROOT / "index.html").exists()
    assert not (ROOT / "app.js").exists()
    assert not (ROOT / "styles.css").exists()


def test_build_site_only_publishes_public_assets(tmp_path) -> None:
    index = build_site(tmp_path)
    assert index.exists()
    assert (tmp_path / "app.js").exists()
    assert (tmp_path / "frontend-data.js").exists()
    assert (tmp_path / "deadline-semantics.js").exists()
    assert (tmp_path / "status.js").exists()
    assert (tmp_path / "intake-filter.js").exists()
    assert (tmp_path / "ranking-filter.js").exists()
    assert (tmp_path / "university-deep-link.js").exists()
    assert (tmp_path / "window-grouping.js").exists()
    assert (tmp_path / "window-provenance.js").exists()
    assert (tmp_path / "localization.js").exists()
    assert (tmp_path / "i18n.js").exists()
    assert (tmp_path / "turnstile.js").exists()
    assert (tmp_path / "auth.js").exists()
    assert (tmp_path / "application-materials.js").exists()
    assert (tmp_path / "account-focus.js").exists()
    assert (tmp_path / "privacy.html").exists()
    assert (tmp_path / "roadmap.html").exists()
    assert (tmp_path / "roadmap.js").exists()
    assert (tmp_path / "admin.html").exists()
    assert (tmp_path / "admin.js").exists()
    assert (tmp_path / "styles.css").exists()
    assert (tmp_path / "og-image-multiranking.png").exists()
    assert (tmp_path / "favicon.svg").exists()
    assert (tmp_path / "CNAME").read_text(encoding="utf-8").strip() == "gradwindow.com"
    indexnow_key = "ffcdfa5871ff4d52aed733120c248bf8"
    assert (tmp_path / f"{indexnow_key}.txt").read_text(
        encoding="utf-8"
    ).strip() == indexnow_key
    assert (tmp_path / ".nojekyll").exists()
    assert (tmp_path / "sources.html").exists()
    assert (tmp_path / "data" / "universities.json").exists()
    assert (tmp_path / "data" / "programs.json").exists()
    assert (tmp_path / "data" / "programme-groups.json").exists()
    assert (tmp_path / "data" / "applicant-categories.json").exists()
    assert (tmp_path / "data" / "window-policies.json").exists()
    assert (tmp_path / "data" / "coverage.json").exists()
    assert (tmp_path / "data" / "global-rankings.json").exists()
    assert (tmp_path / "data" / "application-source-state.json").exists()
    assert (tmp_path / "data" / "roadmap-proposals.json").exists()
    assert (tmp_path / "data" / "predictions.json").exists()
    assert (tmp_path / "data" / "recurring-windows.json").exists()
    assert (tmp_path / "data" / "refresh-status.json").exists()
    assert (tmp_path / "data" / "frontend-index.json").exists()
    assert (tmp_path / "data" / "frontend-board.json").exists()
    assert (tmp_path / "data" / "frontend-supplement.json").exists()
    assert (tmp_path / "data" / "frontend-closed.json").exists()
    assert (
        tmp_path / "data" / "university" / "national-university-of-singapore-nus.json"
    ).exists()
    assert not (tmp_path / "scripts").exists()
    assert not (tmp_path / "data" / "ror-cache.json").exists()
    assert not (tmp_path / "data" / "admissions-overrides.json").exists()
    assert not (tmp_path / "data" / "review-queue.json").exists()
    assert not (tmp_path / "data" / "window-candidates.json").exists()
    assert not (tmp_path / "data" / "evidence").exists()
    assert (tmp_path / "sitemap.xml").exists()
    assert "admin.html" not in (tmp_path / "sitemap.xml").read_text(encoding="utf-8")
    assert (tmp_path / "robots.txt").exists()
    assert (tmp_path / "university" / "university-of-cambridge" / "index.html").exists()
    assert (tmp_path / "country" / "united-kingdom" / "index.html").exists()
    assert (tmp_path / "deadline" / "2026-02" / "index.html").exists()
    assert (tmp_path / "opening" / "2026-09" / "index.html").exists()
    assert (tmp_path / "intake" / "2027-fall" / "index.html").exists()
    assert (tmp_path / "intake" / "2027-spring" / "index.html").exists()
    index_html = index.read_text(encoding="utf-8")
    app_source = (tmp_path / "app.js").read_text(encoding="utf-8")
    assert re.search(r"\./app\.js\?v=[0-9a-f]{12}", index_html)
    assert re.search(r"\./styles\.css\?v=[0-9a-f]{12}", index_html)
    assert re.search(r"\./frontend-data\.js\?v=[0-9a-f]{12}", app_source)
    assert "202606" not in index_html


def test_indexable_pages_have_substantial_unique_meta_descriptions(tmp_path) -> None:
    build_site(tmp_path)
    descriptions: list[str] = []

    for path in tmp_path.rglob("*.html"):
        parser = MetaDescriptionParser()
        parser.feed(path.read_text(encoding="utf-8"))
        if "noindex" in parser.robots:
            continue
        assert len(parser.description) >= 120, path.relative_to(tmp_path)
        assert len(parser.description) <= 180, path.relative_to(tmp_path)
        descriptions.append(parser.description)

    assert len(descriptions) == len(set(descriptions))


def test_cloudflare_worker_build_has_a_static_assets_entrypoint() -> None:
    config = json.loads(
        (Path(__file__).resolve().parents[1] / "wrangler.jsonc").read_text(
            encoding="utf-8"
        )
    )

    assert config["name"] == "qs-master-applications"
    assert config["build"]["command"] == "python -m gradwindow.cli build-site"
    assert config["assets"]["directory"] == "./site"


def assert_monthly_applicant_rows(output: Path) -> None:
    # A specific school may leave a month when its source fails a later
    # check. Compare both applicant groups against the published trust state.
    labels = {
        "domestic-students": "Domestic students",
        "international-students": "International students",
    }
    eligible = set()
    for index in ("frontend-index", "frontend-closed"):
        bundle = read_json(output / "data" / f"{index}.json")["records"]
        dictionaries = bundle["dictionaries"]
        for row in bundle["rows"]:
            if dictionaries["statuses"][row[12]] != "official" or (
                dictionaries["trustStatuses"][row[18]] != "current"
            ):
                continue
            identity = row[0]
            if isinstance(identity, int):
                prefix, suffix = dictionaries["predictionIds"][identity]
                identity = prefix + dictionaries["scopes"][row[2]][0] + suffix
            eligible.add(identity)
    names = {p["id"]: p["name"] for p in read_json(site.PROGRAMS_PATH)["programs"]}
    schools = {
        u["id"]: u["school"] for u in read_json(site.UNIVERSITIES_PATH)["universities"]
    }
    # Check each observation separately. Two rounds can have identical dates,
    # programme names and categories but different evidence.
    actual = {}
    for path in (output / "deadline").glob("*/index.html"):
        for row in re.findall(
            r'<li(?: id="next-deadline")?><strong>.*?</li>',
            path.read_text(encoding="utf-8"),
            re.S,
        ):
            if "Verified official deadline" not in row:
                continue
            match = re.search(r'/#window-([^"]+)"', row)
            assert match
            identity = match.group(1)
            assert identity not in actual
            actual[identity] = (path.parent.name, row)
    assert actual.keys() == eligible
    seen = set()
    for record in read_json(site.APPLICATIONS_PATH)["applications"]:
        categories = record["applicantCategories"]
        if record["scopeType"] != "programme" or len(categories) != 1:
            continue
        category = categories[0]
        if category not in labels:
            continue
        if record["id"] not in eligible:
            continue
        month, row = actual[record["id"]]
        assert month == record["closesAt"][:7]
        name = escape(names[record["scopeId"]])
        school = record["universityId"]
        assert (
            f"<strong>{site.deadline_text(record, human=True)} · Verified official deadline</strong>"
            in row
        )
        assert f'href="../../university/{school}/#window-{record["id"]}"' in row
        assert f"{escape(schools[school])} — {name}</a>" in row
        assert (
            f"<br>{escape(record['intake'])} · Round: {escape(record['round'])} · Applicants: {labels[category]}<br>"
            in row
        )
        assert f'href="{escape(record["sourceUrl"])}">Official source</a>' in row
        seen.add(category)
    assert seen == set(labels)


def test_built_site_has_complete_directory(tmp_path) -> None:
    build_site(tmp_path)
    payload = json.loads(
        (tmp_path / "data" / "universities.json").read_text(encoding="utf-8")
    )
    assert len(payload["universities"]) == payload["meta"]["recordCount"]
    assert (
        sum(
            university.get("qsPosition") is not None
            for university in payload["universities"]
        )
        == 200
    )
    sources_html = (tmp_path / "sources.html").read_text(encoding="utf-8")
    assert "Sources and coverage" in sources_html
    assert 'lang="en"' in sources_html
    assert 'rel="canonical" href="https://gradwindow.com/sources.html"' in sources_html
    assert 'property="og:image"' in sources_html
    assert '"@type": "BreadcrumbList"' in sources_html
    assert 'aria-label="Breadcrumb"' in sources_html
    assert '"@type": "CollectionPage"' in sources_html
    assert 'href="university/university-of-cambridge/"' in sources_html
    assert 'href="country/united-kingdom/"' in sources_html
    assert 'href="deadline/2026-02/"' in sources_html
    assert 'href="opening/2026-09/"' in sources_html
    assert 'href="intake/2027-fall/"' in sources_html
    assert 'href="intake/2027-spring/"' in sources_html
    assert "Official university website" in sources_html
    index_html = (tmp_path / "index.html").read_text(encoding="utf-8")
    stylesheet = re.search(r'\./styles\.css\?v=([0-9a-f]{12})"', index_html)
    assert stylesheet is not None
    version = stylesheet.group(1)
    assert f'href="./styles.css?v={version}"' in sources_html
    assert 'class="source-directory"' in sources_html
    assert 'data-label="Monitoring"' in sources_html
    for section, slug in (
        ("university", "university-of-cambridge"),
        ("country", "united-kingdom"),
        ("deadline", "2026-02"),
        ("opening", "2026-09"),
        ("intake", "2027-fall"),
    ):
        landing = (tmp_path / section / slug / "index.html").read_text(encoding="utf-8")
        assert f'href="../../styles.css?v={version}"' in landing
        assert 'href="../../calendar.html"' in landing
        assert 'class="page-shell static-page"' in landing
        assert 'aria-current="page"' in landing
    assert 'data-status="predicted"' not in index_html
    assert 'id="language-toggle"' in index_html
    assert 'id="theme-toggle"' in index_html
    assert 'id="ranking-filter"' in index_html
    assert 'id="rank-range-filter"' in index_html
    assert 'class="mobile-dashboard-intro"' not in index_html
    assert 'class="mobile-sort-controls"' in index_html
    assert 'class="hero-visual"' not in index_html
    assert 'class="hero-dashboard"' not in index_html
    assert 'class="quick-filter-panel"' in index_html
    assert 'class="tracker-workspace"' in index_html
    assert 'class="tracker-sidebar"' in index_html
    assert 'class="tracker-results"' in index_html
    assert 'id="results-toolbar"' in index_html
    assert 'id="active-filter-chips"' in index_html
    assert 'id="expand-visible-groups"' in index_html
    assert 'id="collapse-visible-groups"' in index_html
    assert 'class="hero-trust-stats"' in index_html
    assert 'id="mobile-filter-toggle"' in index_html
    assert 'id="hero-search-form"' in index_html
    assert 'id="hero-search-input"' in index_html
    assert 'id="refresh-summary"' in index_html
    assert 'id="my-application-timeline"' not in index_html
    assert 'id="applicant-filter"' in index_html
    assert 'id="deadline-range-filter"' in index_html
    assert 'id="date-type-filter"' in index_html
    assert 'id="saved-status-tab"' in index_html
    assert 'id="data-quality-filter"' in index_html
    assert 'id="browse-universities"' in index_html
    assert 'id="mobile-filter-apply"' in index_html
    assert 'id="window-detail-panel"' in index_html
    assert 'class="mobile-bottom-nav"' in index_html
    assert 'id="mobile-theme-toggle"' in index_html
    assert 'class="mobile-account-menu"' in index_html
    assert 'id="auth-turnstile"' in index_html
    assert 'id="auth-verify-form" hidden' in index_html
    assert 'id="favorites-sync-notice"' in index_html
    assert index_html.count("data-mobile-nav=") == 4
    assert 'data-mobile-nav="calendar"' in index_html
    assert 'data-mobile-nav="search"' not in index_html
    assert 'id="sort-select"' not in index_html
    assert 'id="top100-toggle"' not in index_html
    assert 'id="coverage-batches"' not in index_html
    assert 'lang="en"' in index_html
    assert 'property="og:image"' in index_html
    assert "og-image-multiranking.png" in index_html
    assert 'rel="canonical"\n      href="https://gradwindow.com/"' in index_html
    assert "250+ leading universities" not in index_html
    assert (
        "universities ranked in the global Top 200 by major world rankings"
        in index_html
    )
    assert 'href="./index.html' not in index_html
    assert (
        'name="robots" content="index, follow, max-image-preview:large"' in index_html
    )
    assert 'rel="modulepreload"' in index_html
    assert "application/ld+json" in index_html
    assert '"@type": "Dataset"' in index_html
    assert '"@type": "DataDownload"' in index_html
    snapshot = site.home_snapshot()
    assert f'"dateModified": "{snapshot["dataset_date_modified"]}"' in index_html
    assert '"temporalCoverage": "' in index_html
    assert (
        f"master's application deadlines {snapshot['target_cycle_year']}" in index_html
    )
    assert 'rel="alternate"' in index_html
    assert "./data/applications.json" in index_html
    assert "Source code" in index_html
    assert "AGPL-3.0" in index_html
    assert "Data: CC BY-NC 4.0" in index_html
    assert index_html.count(ANALYTICS_BEACON) == 1
    assert "{{GRADWINDOW_" not in index_html
    assert "Loading data…" not in index_html
    assert "Post anonymously as good people" not in index_html
    assert "Post anonymously" in index_html
    assert (
        f"<title>{snapshot['target_cycle_year']} Master's Application Deadlines "
        "& Opening Dates | GradWindow</title>"
    ) in index_html
    assert (
        f"{snapshot['target_cycle_year']} Master's Application Deadlines"
    ) in index_html
    assert 'class="seo-discovery"' in index_html
    assert index_html.index('id="application-board"') < index_html.index(
        'class="seo-discovery"'
    )
    assert index_html.index('class="seo-discovery"') < index_html.index(
        'id="methodology"'
    )
    assert "Feature voting" in index_html[index_html.index("nav-more-popover") :]
    assert (
        "Feature voting"
        not in index_html[
            index_html.index('<nav class="header-nav"') : index_html.index(
                '<details class="nav-more-menu"'
            )
        ]
    )
    assert index_html.count('href="./university/') >= 10
    assert f'id="total-schools">{snapshot["total_universities"]}</strong>' in index_html
    assert f'id="total-records">{snapshot["official_windows"]}</strong>' in index_html
    assert "NEXT DEADLINE" not in index_html
    assert "Browse application windows" not in index_html
    assert snapshot["data_refreshed_at"] in index_html
    assert snapshot["page_checked_at"] in index_html
    assert snapshot["monitoring_run_at"] in index_html
    assert snapshot["refresh_summary"] in index_html
    assert snapshot["monitoring_health"] in index_html
    assert f'<span lang="zh-CN">{snapshot["monitoring_health_zh"]}</span>' in index_html
    assert "Monitoring healthy" not in index_html
    assert "Needs verification in results" in index_html
    assert "Updated daily at 8:00 AM Beijing time" not in index_html
    app_js = (tmp_path / "app.js").read_text(encoding="utf-8")
    i18n_js = (tmp_path / "i18n.js").read_text(encoding="utf-8")
    styles_css = (tmp_path / "styles.css").read_text(encoding="utf-8")
    assert 'reviewAnonymousMode: "Post anonymously"' in i18n_js
    assert "Post anonymously as good people" not in i18n_js
    assert "openWindowDetail(record" in app_js
    assert "function updateApplicationTimeline" in app_js
    assert "function showSavedApplications" in app_js
    assert 'className: "application-action-summary"' in app_js
    assert "Show {count} universities" in i18n_js
    assert "Monitoring current · {healthy}/{total} adapters healthy" in i18n_js
    assert 'id="hero-deadline-countdown"' not in index_html
    assert "data-mobile-sort" in index_html
    assert ".window-card-row" in styles_css
    assert 'row.className = "university-card-row"' in app_js
    assert ".university-table tr.university-card-row" in styles_css
    assert 'body[data-view-status="unknown"] .mobile-sort-controls' in styles_css
    assert ".mobile-bottom-nav" in styles_css
    assert "grid-template-columns: repeat(4, minmax(0, 1fr))" in styles_css
    assert 'params.set("applicant", state.applicantCategory)' in app_js
    assert 'params.set("deadline", state.deadlineRange)' in app_js
    assert 'params.set("dates", state.dateType)' in app_js
    assert "grid-template-columns: 268px minmax(0, 1fr)" in styles_css
    assert (
        "grid-template-columns: clamp(260px, 18.5vw, 296px) minmax(0, 1fr)"
        in styles_css
    )
    assert "@media (min-width: 1400px)" in styles_css
    assert ".tracker-sidebar .primary-status-tabs" in styles_css
    assert ".tracker-results .application-table tbody tr" in styles_css
    assert "height: 76px" in styles_css
    assert "school-group-summary" in app_js
    assert "university-group-parent--" in app_js
    assert "university-group-child--first" in app_js
    assert "function updateResultsToolbar" in app_js
    assert 'tab.setAttribute("aria-selected", String(active))' in app_js
    assert "function setVisibleUniversityGroups" in app_js
    assert ".university-group-parent--expanded" in styles_css
    assert ".results-toolbar" in styles_css
    assert "tr.university-group-child" in styles_css
    assert (tmp_path / "sources.html").read_text(encoding="utf-8").count(
        ANALYTICS_BEACON
    ) == 1
    assert (
        tmp_path / "university" / "university-of-cambridge" / "index.html"
    ).read_text(encoding="utf-8").count(ANALYTICS_BEACON) == 1
    university_html = (
        tmp_path / "university" / "university-of-cambridge" / "index.html"
    ).read_text(encoding="utf-8")
    assert '"@type": "CollectionPage"' in university_html
    assert '"@type": "BreadcrumbList"' in university_html
    assert 'property="og:image"' in university_html
    assert 'aria-label="GradWindow pages"' in university_html
    assert 'href="../../country/united-kingdom/"' in university_html
    assert 'href="../../deadline/' in university_html
    assert (tmp_path / "country" / "united-kingdom" / "index.html").read_text(
        encoding="utf-8"
    ).count(ANALYTICS_BEACON) == 1
    assert (tmp_path / "deadline" / "2026-02" / "index.html").read_text(
        encoding="utf-8"
    ).count(ANALYTICS_BEACON) == 1
    assert_monthly_applicant_rows(tmp_path)
    uba_html = (
        tmp_path / "university" / "universidad-de-buenos-aires" / "index.html"
    ).read_text(encoding="utf-8")
    assert "Maestría en Explotación de Datos" in uba_html
    assert "Maestr?a" not in uba_html
    assert "university-of-cambridge" in (tmp_path / "sitemap.xml").read_text(
        encoding="utf-8"
    )
    assert "/index.html</loc>" not in (tmp_path / "sitemap.xml").read_text(
        encoding="utf-8"
    )
    assert "roadmap.html" in (tmp_path / "sitemap.xml").read_text(encoding="utf-8")
    contact_html = (tmp_path / "contact.html").read_text(encoding="utf-8")
    assert 'action="mailto:' not in contact_html
    assert 'id="contact-subject"' in contact_html
    assert ANALYTICS_BEACON not in (tmp_path / "admin.html").read_text(encoding="utf-8")
    for page_path in tmp_path.glob("*.html"):
        if page_path.name != "admin.html":
            source = page_path.read_text(encoding="utf-8")
            assert source.count(ANALYTICS_BEACON) == 1, page_path.name
            assert site.analytics_script() in source
    for page_name in (
        "calendar.html",
        "contact.html",
        "roadmap.html",
        "privacy.html",
    ):
        page_html = (tmp_path / page_name).read_text(encoding="utf-8")
        assert 'rel="canonical"' in page_html
        assert 'property="og:image"' in page_html
        assert 'type="application/ld+json"' in page_html


def test_search_landing_pages_and_thin_university_indexing(tmp_path) -> None:
    build_site(tmp_path)

    sitemap = (tmp_path / "sitemap.xml").read_text(encoding="utf-8")
    nus_html = (
        tmp_path / "university" / "national-university-of-singapore-nus" / "index.html"
    ).read_text(encoding="utf-8")
    nus_calendar = (
        tmp_path
        / "university"
        / "national-university-of-singapore-nus"
        / "deadlines.ics"
    ).read_text(encoding="utf-8")
    # Pick a genuinely empty school; a real university may gain dates over time.
    schools_with_dates = {
        record["universityId"]
        for path, key in (
            (site.APPLICATIONS_PATH, "applications"),
            (site.PREDICTIONS_PATH, "predictions"),
            (site.RECURRING_WINDOWS_PATH, "recurringWindows"),
        )
        for record in site.read_json(path)[key]
    }
    empty_school_id = next(
        school["id"]
        for school in site.read_json(site.UNIVERSITIES_PATH)["universities"]
        if school["id"] not in schools_with_dates
    )
    empty_school_html = (
        tmp_path / "university" / empty_school_id / "index.html"
    ).read_text(encoding="utf-8")
    aalto_html = (
        tmp_path / "university" / "aalto-university" / "index.html"
    ).read_text(encoding="utf-8")
    opening_html = (tmp_path / "opening" / "2026-09" / "index.html").read_text(
        encoding="utf-8"
    )
    fall_html = (tmp_path / "intake" / "2027-fall" / "index.html").read_text(
        encoding="utf-8"
    )

    year = site.home_snapshot()["target_cycle_year"]
    assert (
        f"National University of Singapore (NUS) Master's Application Deadlines {year}"
        in nus_html
    )
    assert "Application-window summary" in nus_html
    assert "tracked windows" in nus_html
    assert "Last checked or verified" in nus_html
    assert "Applicants:" in nus_html
    assert "Round:" in nus_html
    assert "View National University of Singapore (NUS) in GradWindow" in nus_html
    assert (
        'href="../../?university=national-university-of-singapore-nus#application-board"'
        in nus_html
    )
    assert 'href="deadlines.ics" download>Add deadlines to calendar</a>' in nus_html
    assert (
        'href="../../?university=national-university-of-singapore-nus&amp;action=save#application-board"'
        in nus_html
    )
    assert 'href="../../#subscribe">Get sitewide opening alerts</a>' in nus_html
    assert 'class="static-header"' in nus_html
    assert "PRODID:-//GradWindow//University Application Deadlines//EN" in nus_calendar
    assert "BEGIN:VEVENT" in nus_calendar
    assert "DTSTART;VALUE=DATE:" in nus_calendar
    assert "Verified official application deadline." in nus_calendar
    assert "unofficial calendar-shift" not in nus_calendar
    assert "DTSTART;VALUE=DATE:20251015" not in nus_calendar
    assert 'content="index, follow, max-image-preview:large"' in nus_html
    assert (
        "https://gradwindow.com/university/national-university-of-singapore-nus/"
        in sitemap
    )

    assert 'content="noindex, follow"' in empty_school_html
    assert (
        "no verified, recurring-policy, or estimated application windows"
        in empty_school_html
    )
    assert f"https://gradwindow.com/university/{empty_school_id}/" not in sitemap
    assert 'href="../../intake/2027-fall/"' in aalto_html

    assert "Master's Applications Opening in September 2026" in opening_html
    assert "Verified dates come from official university pages" in opening_html
    assert 'href="../../university/' in opening_html
    assert "Fall 2027 Master's Application Deadlines" in fall_html
    assert "unofficial calendar-shift reference" in fall_html
    assert "https://gradwindow.com/opening/2026-09/" in sitemap
    assert "https://gradwindow.com/intake/2027-fall/" in sitemap
    assert "<lastmod>" in sitemap
    assert 'href="../../">Back to tracker</a>' in nus_html
    assert "Source used for estimate" in aalto_html
    assert "Official source" in aalto_html
    assert "Source used for estimate" in fall_html
    assert "Official policy source" in fall_html


def test_build_site_uses_configured_public_url(tmp_path, monkeypatch) -> None:
    public_url = "https://gradwindow.pages.dev"
    monkeypatch.setenv("GRADWINDOW_SITE_URL", public_url)

    build_site(tmp_path)

    index_html = (tmp_path / "index.html").read_text(encoding="utf-8")
    sitemap = (tmp_path / "sitemap.xml").read_text(encoding="utf-8")
    robots = (tmp_path / "robots.txt").read_text(encoding="utf-8")
    university_page = (
        tmp_path / "university" / "university-of-cambridge" / "index.html"
    ).read_text(encoding="utf-8")

    assert f'href="{public_url}/"' in index_html
    assert f"<loc>{public_url}</loc>" in sitemap
    undergraduate_html = (tmp_path / "undergraduate.html").read_text(encoding="utf-8")
    assert (
        f'rel="canonical" href="{public_url}/undergraduate.html"' in undergraduate_html
    )
    assert f"<loc>{public_url}/undergraduate.html</loc>" in sitemap
    business_html = (tmp_path / "business-schools.html").read_text(encoding="utf-8")
    assert f'rel="canonical" href="{public_url}/business-schools.html"' in business_html
    assert f"<loc>{public_url}/business-schools.html</loc>" in sitemap
    assert 'href="./business-schools.html"' in index_html
    assert 'href="./business-schools.html"' in undergraduate_html
    medical_html = (tmp_path / "medical-schools.html").read_text(encoding="utf-8")
    assert f'rel="canonical" href="{public_url}/medical-schools.html"' in medical_html
    assert f"<loc>{public_url}/medical-schools.html</loc>" in sitemap
    assert 'id="medical-data"' in medical_html
    assert "<!-- MEDICAL_SCHOOLS -->" not in medical_html
    assert medical_html.count('<article class="medical-school">') >= 80
    assert (tmp_path / "medical-schools.js").exists()
    for board in (index_html, undergraduate_html, business_html):
        assert 'href="./medical-schools.html"' in board
    assert 'href="https://www.hec.edu/en/bachelor-programs/admissions"' in business_html
    assert "Bachelor in Data, Society and Organisations (with Bocconi)" in business_html
    assert f"Sitemap: {public_url}/sitemap.xml" in robots
    assert f'href="{public_url}/university/university-of-cambridge/"' in university_page
    for page_name in (
        "calendar.html",
        "contact.html",
        "roadmap.html",
        "privacy.html",
        "sources.html",
    ):
        page_html = (tmp_path / page_name).read_text(encoding="utf-8")
        assert public_url in page_html
        assert "https://gradwindow.com/" not in page_html


def test_build_site_injects_private_subscription_endpoint(
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.setenv(
        "GRADWINDOW_SUBSCRIBE_URL",
        "https://subscriptions.example.workers.dev",
    )
    monkeypatch.setenv("GRADWINDOW_TURNSTILE_SITE_KEY", "public-site-key")

    build_site(tmp_path)

    index_html = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert '"subscribeUrl": "https://subscriptions.example.workers.dev"' in index_html
    assert '"turnstileSiteKey": "public-site-key"' in index_html
    assert "EMAIL_ENCRYPTION_KEY" not in index_html


def test_build_site_injects_roadmap_endpoint_into_roadmap_page(
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.setenv("GRADWINDOW_ROADMAP_URL", "https://api.example.workers.dev")
    monkeypatch.setenv("GRADWINDOW_TURNSTILE_SITE_KEY", "public-site-key")

    build_site(tmp_path)

    roadmap_html = (tmp_path / "roadmap.html").read_text(encoding="utf-8")
    roadmap_js = (tmp_path / "roadmap.js").read_text(encoding="utf-8")
    assert '"roadmapUrl": "https://api.example.workers.dev"' in roadmap_html
    assert '"turnstileSiteKey": "public-site-key"' in roadmap_html
    assert 'data-action", "turnstile-spin-v1"' in roadmap_js
    assert "roadmapTurnstileError" in roadmap_js
    assert "EMAIL_ENCRYPTION_KEY" not in roadmap_html


def test_build_site_injects_endpoint_into_unindexed_admin_page(
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.setenv("GRADWINDOW_ROADMAP_URL", "https://api.example.workers.dev")

    build_site(tmp_path)

    admin_html = (tmp_path / "admin.html").read_text(encoding="utf-8")
    assert '"roadmapUrl": "https://api.example.workers.dev"' in admin_html
    assert 'name="robots" content="noindex, nofollow"' in admin_html
    assert "roadmap-admin-secret" not in admin_html
