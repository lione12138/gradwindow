from __future__ import annotations

import hashlib
import html
import json
import os
import re
import shutil
import subprocess
from collections import Counter, defaultdict
from datetime import date, timedelta
from functools import cache
from pathlib import Path
from urllib.parse import quote

from .application_guides import (
    CHECKLIST,
    DATA_SCIENCE,
    PROGRAMME_GUIDE_LINKS,
    comparison_guide,
    guide_directory,
    school_guide_link,
)
from .business_schools import render_business_schools
from .deadline_guide import render_deadline_guide
from .frontend import (
    LIVE_RANKINGS,
    build_frontend_payloads,
    official_prerequisites,
    write_compact_json,
    write_startup_indexes,
)
from .io import read_json
from .medical_schools import load_medical_schools, render_medical_schools
from .paths import (
    APPLICANT_CATEGORIES_PATH,
    APPLICATION_SOURCE_STATE_PATH,
    APPLICATIONS_PATH,
    COVERAGE_PATH,
    GLOBAL_RANKINGS_PATH,
    MONITOR_STATE_PATH,
    PREDICTIONS_PATH,
    PROGRAMME_ADAPTER_HEALTH_PATH,
    PROGRAMME_CATALOG_STATE_PATH,
    PROGRAMME_GROUPS_PATH,
    PROGRAMS_PATH,
    RECURRING_WINDOWS_PATH,
    REFRESH_STATUS_PATH,
    ROOT,
    SITE_DIR,
    UNIVERSITIES_PATH,
    WEB_DIR,
    WINDOW_POLICIES_PATH,
)
from .programme_guides import COMPARISONS
from .published_data_audit import audit_published_data
from .refresh_status import published_refresh_status
from .reviewed_deadlines import deadline_only_records, load_reviewed_deadlines
from .subject_preparation import PREPARATION
from .subject_topics import SUBJECT_AREAS, TOPICS, topic_for_programme
from .undergraduate import load_undergraduate_guides, load_undergraduate_windows

PUBLIC_FILES = (
    "CNAME",
    "ffcdfa5871ff4d52aed733120c248bf8.txt",
    "index.html",
    "undergraduate.html",
    "business-schools.html",
    "medical-schools.html",
    "calendar.html",
    "contact.html",
    "roadmap.html",
    "admin.html",
    "privacy.html",
    "app.js",
    "undergraduate.js",
    "business-schools.js",
    "medical-schools.js",
    "calendar.js",
    "contact.js",
    "roadmap.js",
    "admin.js",
    "exception-status.js",
    "frontend-data.js",
    "programme-search.js",
    "deadline-semantics.js",
    "status.js",
    "subject-directory.js",
    "subject-filters.js",
    "tracker-table.js",
    "intake-filter.js",
    "ranking-filter.js",
    "university-deep-link.js",
    "university-windows.js",
    "window-grouping.js",
    "window-provenance.js",
    "localization.js",
    "i18n.js",
    "dom.js",
    "state.js",
    "strings.js",
    "calendar-export.js",
    "turnstile.js",
    "auth.js",
    "account.js",
    "account-focus.js",
    "application-materials.js",
    "review.js",
    "styles.css",
    "og-image-multiranking.png",
    "og-image-undergraduate.png",
    "og-image-business-schools.png",
    "favicon.svg",
    "campus.svg",
    "cat-avatar.svg",
)
LEGACY_SITE_URL = "https://lione12138.github.io/qs-master-applications"
DEFAULT_SITE_URL = "https://gradwindow.com"
UPCOMING_WINDOW_DAYS = 30
MIN_SEARCH_LANDING_RECORDS = 3
FEATURED_UNIVERSITY_LIMIT = 8
MONTH_NAMES = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)
PUBLIC_DATA = (
    UNIVERSITIES_PATH,
    APPLICATIONS_PATH,
    PREDICTIONS_PATH,
    RECURRING_WINDOWS_PATH,
    MONITOR_STATE_PATH,
    PROGRAMS_PATH,
    PROGRAMME_GROUPS_PATH,
    APPLICANT_CATEGORIES_PATH,
    ROOT / "data" / "programme-translations.json",
    WINDOW_POLICIES_PATH,
    COVERAGE_PATH,
    GLOBAL_RANKINGS_PATH,
    APPLICATION_SOURCE_STATE_PATH,
    ROOT / "data" / "roadmap-proposals.json",
)


def site_url() -> str:
    return os.environ.get("GRADWINDOW_SITE_URL", DEFAULT_SITE_URL).rstrip("/")


@cache
def analytics_script() -> str:
    # Inline the origin check so preview builds never fetch a third-party script.
    loader = (WEB_DIR / "analytics.js").read_text(encoding="utf-8")
    return f"<script>{loader}</script>"


def _safe_build_output_dir(output_dir: Path) -> Path:
    resolved_output = output_dir.expanduser().resolve()
    resolved_root = ROOT.resolve()
    resolved_site = SITE_DIR.resolve()

    if resolved_output == resolved_root or resolved_root.is_relative_to(
        resolved_output
    ):
        raise ValueError(
            f"Refusing to build into project root or its ancestor: {resolved_output}"
        )
    if resolved_output.is_relative_to(resolved_root) and not (
        resolved_output == resolved_site
        or resolved_output.is_relative_to(resolved_site)
    ):
        raise ValueError(
            f"Refusing to build over project source files: {resolved_output}"
        )
    return resolved_output


def build_site(output_dir: Path = SITE_DIR, *, bundle: bool = False) -> Path:
    reviewed = load_reviewed_deadlines()
    undergraduate_windows = load_undergraduate_windows()
    guides = json.dumps(
        load_undergraduate_guides(), ensure_ascii=False, separators=(",", ":")
    ).replace("<", "\\u003c")
    business_school_list = render_business_schools()
    output_dir = _safe_build_output_dir(output_dir)
    public_site_url = site_url()
    build_date = date.today()
    public_config = {
        "subscribeUrl": os.environ.get("GRADWINDOW_SUBSCRIBE_URL", "").rstrip("/"),
        "turnstileSiteKey": os.environ.get(
            "GRADWINDOW_TURNSTILE_SITE_KEY",
            "",
        ),
        "roadmapUrl": os.environ.get("GRADWINDOW_ROADMAP_URL", "").rstrip("/"),
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    for child in output_dir.iterdir():
        if child.is_dir():
            shutil.rmtree(child)
        else:
            child.unlink()

    for filename in PUBLIC_FILES:
        shutil.copy2(WEB_DIR / filename, output_dir / filename)
    # Keep page rules separate in source, but ship one versioned stylesheet.
    with (output_dir / "styles.css").open("a", encoding="utf-8") as stylesheet:
        for module in sorted((WEB_DIR / "styles").glob("*.css")):
            stylesheet.write("\n" + module.read_text(encoding="utf-8"))
    for page_name in (
        "index.html",
        "undergraduate.html",
        "business-schools.html",
        "medical-schools.html",
        "calendar.html",
        "contact.html",
        "roadmap.html",
        "admin.html",
        "privacy.html",
    ):
        page_path = output_dir / page_name
        analytics = "" if page_name == "admin.html" else analytics_script()
        page_path.write_text(
            page_path.read_text(encoding="utf-8")
            .replace(
                f"{LEGACY_SITE_URL}/",
                f"{public_site_url}/",
            )
            .replace(
                f"{DEFAULT_SITE_URL}/",
                f"{public_site_url}/",
            )
            .replace(
                "window.GRADWINDOW_CONFIG = {};",
                f"window.GRADWINDOW_CONFIG = {json.dumps(public_config)};",
            )
            .replace("</body>", f"{analytics}</body>"),
            encoding="utf-8",
        )
    undergraduate_path = output_dir / "undergraduate.html"
    undergraduate_path.write_text(
        undergraduate_path.read_text(encoding="utf-8").replace(
            "<!-- UNDERGRADUATE_GUIDES -->", guides
        ),
        encoding="utf-8",
    )
    business_schools_path = output_dir / "business-schools.html"
    business_schools_path.write_text(
        business_schools_path.read_text(encoding="utf-8").replace(
            "<!-- BUSINESS_SCHOOLS -->", business_school_list
        ),
        encoding="utf-8",
    )
    medical_path = output_dir / "medical-schools.html"
    medical_path.write_text(
        medical_path.read_text(encoding="utf-8").replace(
            "<!-- MEDICAL_SCHOOLS -->",
            render_medical_schools(load_medical_schools(undergraduate_windows)),
        ),
        encoding="utf-8",
    )
    data_dir = output_dir / "data"
    data_dir.mkdir()
    for source in PUBLIC_DATA:
        shutil.copy2(source, data_dir / source.name)
    write_compact_json(
        data_dir / "undergraduate-applications.json", undergraduate_windows
    )
    applications = read_json(APPLICATIONS_PATH)["applications"]
    published_audit = audit_published_data(
        applications,
        catalog_state=read_json(
            PROGRAMME_CATALOG_STATE_PATH,
            {"universities": {}},
        ).get("universities", {}),
        adapter_health=read_json(
            PROGRAMME_ADAPTER_HEALTH_PATH,
            {"universities": {}},
        ).get("universities", {}),
        source_state=read_json(
            APPLICATION_SOURCE_STATE_PATH,
            {"applications": {}},
        ).get("applications", {}),
        today=build_date,
    )
    index_path = output_dir / "index.html"
    index_path.write_text(
        render_home_snapshot(
            index_path.read_text(encoding="utf-8"),
            build_date,
            published_audit=published_audit,
        ),
        encoding="utf-8",
    )
    frontend_index, frontend_closed, university_details = build_frontend_payloads(
        build_date,
        published_audit=published_audit,
        tracker_dir=data_dir,
        reviewed_deadlines=deadline_only_records(
            reviewed["deadlines"],
            applications,
            trust_statuses=published_audit["recordTrustStatuses"],
        ),
    )
    write_compact_json(
        data_dir / REFRESH_STATUS_PATH.name, frontend_index["meta"]["refreshStatus"]
    )
    write_compact_json(data_dir / "frontend-index.json", frontend_index)
    write_startup_indexes(
        data_dir,
        frontend_index,
        read_json(data_dir / "programme-translations.json", {}).get("translations", {}),
    )
    write_compact_json(data_dir / "frontend-closed.json", frontend_closed)
    university_data_dir = data_dir / "university"
    for university_id, details in university_details.items():
        write_compact_json(university_data_dir / f"{university_id}.json", details)

    (output_dir / ".nojekyll").write_text("", encoding="utf-8")
    # Use the same publication boundary on every static route, including
    # university calendars. Missing audit entries are not verified windows.
    excluded_ids = seo_excluded_record_ids(published_audit, applications)
    (output_dir / "sources.html").write_text(
        render_sources_page(public_site_url, excluded_ids, today=build_date),
        encoding="utf-8",
    )
    if bundle:
        # Fingerprint the actual output, including any changes to the bundler.
        subprocess.run(
            ["node", str(ROOT / "scripts" / "bundle-tracker.mjs"), str(output_dir)],
            check=True,
        )
    # Version the shared stylesheet as nested pages are written, avoiding a
    # second read and rewrite of every university and date listing.
    asset_version = version_public_assets(output_dir)
    generated_urls = generate_index_pages(
        output_dir,
        public_site_url,
        build_date,
        asset_version=asset_version,
        quarantined_record_ids=excluded_ids,
        # Use the board's de-duplicated, trust-filtered rows and reviewed times.
        reviewed_deadlines=read_json(data_dir / "reviewed-deadlines.json")["deadlines"],
    )
    data_lastmod = public_data_lastmod()
    sitemap_urls: list[str | tuple[str, str | None]] = [
        (public_site_url, data_lastmod),
        f"{public_site_url}/undergraduate.html",
        f"{public_site_url}/business-schools.html",
        f"{public_site_url}/medical-schools.html",
        (f"{public_site_url}/calendar.html", data_lastmod),
        f"{public_site_url}/contact.html",
        f"{public_site_url}/roadmap.html",
        f"{public_site_url}/privacy.html",
        (f"{public_site_url}/sources.html", data_lastmod),
        *generated_urls,
    ]
    (output_dir / "sitemap.xml").write_text(
        render_sitemap(sitemap_urls), encoding="utf-8"
    )
    (output_dir / "robots.txt").write_text(
        f"User-agent: *\nAllow: /\nSitemap: {public_site_url}/sitemap.xml\n",
        encoding="utf-8",
    )
    return output_dir / "index.html"


def version_public_assets(output_dir: Path) -> str:
    assets = sorted(
        path
        for path in output_dir.iterdir()
        if path.is_file() and path.suffix in {".js", ".css"}
    )
    digest = hashlib.sha256()
    for asset in assets:
        digest.update(asset.name.encode("utf-8"))
        digest.update(asset.read_bytes())
    version = digest.hexdigest()[:12]
    pattern = re.compile(
        r'(?P<quote>["\'])(?P<path>\./[^"\'?#]+\.(?:js|css))'
        r'(?:\?v=[^"\']*)?(?P=quote)'
    )
    for path in [*output_dir.glob("*.html"), *output_dir.glob("*.js")]:
        source = path.read_text(encoding="utf-8")
        versioned = pattern.sub(
            lambda match: (
                f"{match.group('quote')}{match.group('path')}?v={version}"
                f"{match.group('quote')}"
            ),
            source,
        )
        path.write_text(versioned, encoding="utf-8")
    return version


def application_status(item: dict, today: date) -> str:
    opens_at = date.fromisoformat(item["opensAt"])
    closes_at = date.fromisoformat(item["closesAt"])
    if today > closes_at or (
        item.get("deadlineSemantics") == "before" and today >= closes_at
    ):
        return "closed"
    if today >= opens_at:
        return "open"
    if (opens_at - today).days <= UPCOMING_WINDOW_DAYS:
        return "upcoming"
    return "future"


def iso_date(value: str | None) -> str | None:
    if not value:
        return None
    match = re.match(r"^(\d{4}-\d{2}-\d{2})", value)
    return match.group(1) if match else None


def latest_date(*values: str | None) -> str | None:
    dates = [value for value in (iso_date(item) for item in values) if value]
    return max(dates, default=None)


def record_lastmod(item: dict) -> str | None:
    return latest_date(
        item.get("verifiedAt"),
        item.get("policyCheckedAt"),
        item.get("basedOnVerifiedAt"),
    )


def records_lastmod(items: list[dict]) -> str | None:
    return max(
        (value for item in items if (value := record_lastmod(item))),
        default=None,
    )


def public_data_lastmod() -> str:
    applications = read_json(APPLICATIONS_PATH)["meta"]
    recurring = read_json(RECURRING_WINDOWS_PATH)["meta"]
    monitor = read_json(MONITOR_STATE_PATH, {}).get("meta", {})
    return (
        latest_date(
            applications.get("updatedAt"),
            recurring.get("updatedAt"),
            monitor.get("checkedAt"),
        )
        or date.today().isoformat()
    )


def human_date(value: str) -> str:
    parsed = date.fromisoformat(value[:10])
    return f"{MONTH_NAMES[parsed.month - 1]} {parsed.day}, {parsed.year}"


def deadline_text(item: dict, *, human: bool = False) -> str:
    value = human_date(item["closesAt"]) if human else item["closesAt"]
    return f"Before {value}" if item.get("deadlineSemantics") == "before" else value


def month_label(value: str) -> str:
    year, month = (int(part) for part in value.split("-", 1))
    return f"{MONTH_NAMES[month - 1]} {year}"


def intake_slug(item: dict) -> str | None:
    details = item.get("intakeDetails") or {}
    cycle_year = details.get("cycleYear")
    term = details.get("term")
    if cycle_year and term in {"fall", "spring"}:
        return f"{cycle_year}-{term}"
    return None


def intake_page_label(slug: str) -> str:
    year, term = slug.split("-", 1)
    return f"{term.title()} {year}"


def primary_cycle_year(
    predictions: list[dict], today: date, official: list[dict] | None = None
) -> int:
    """Keep next-cycle forecasts from displacing an ongoing admissions cycle."""
    for records in (official or [], predictions):
        counts = Counter(
            details["cycleYear"]
            for item in records
            if (details := item.get("intakeDetails") or {}).get("cycleYear")
            and details["cycleYear"] >= today.year
            and (
                not item.get("closesAt") or application_status(item, today) != "closed"
            )
        )
        if counts:
            return max(counts, key=lambda year: (counts[year], -year))
    return today.year + 1


def featured_university_links(
    items: list[dict],
    universities_by_id: dict[str, dict],
) -> str:
    university_ids = sorted(
        {item["universityId"] for item in items},
        key=lambda university_id: (
            universities_by_id.get(university_id, {}).get("qsPosition") is None,
            universities_by_id.get(university_id, {}).get("qsPosition") or 10_000,
            universities_by_id.get(university_id, {}).get("school", university_id),
        ),
    )[:FEATURED_UNIVERSITY_LIMIT]
    return "".join(
        f'<li><a href="./university/{university_id}/">'
        f"{html.escape(universities_by_id[university_id]['school'])}</a></li>"
        for university_id in university_ids
        if university_id in universities_by_id
    )


def search_landing_links(
    rows: list[dict],
    target_cycle_year: int,
    today: date,
) -> str:
    opening_counts = Counter(item["opensAt"][:7] for item in rows)
    current_month = today.isoformat()[:7]
    future_opening_months = sorted(
        month
        for month, count in opening_counts.items()
        if month > current_month and count >= MIN_SEARCH_LANDING_RECORDS
    )
    links: list[tuple[str, str]] = []
    if future_opening_months:
        month = future_opening_months[0]
        links.append(
            (
                f"./opening/{month}/",
                f"{month_label(month)} application openings",
            )
        )
    intake_counts = Counter(
        slug for item in rows if (slug := intake_slug(item)) is not None
    )
    for term in ("fall", "spring"):
        slug = f"{target_cycle_year}-{term}"
        if intake_counts[slug] >= MIN_SEARCH_LANDING_RECORDS:
            links.append((f"./intake/{slug}/", f"{intake_page_label(slug)} intake"))
    links.extend(
        [
            ("./calendar.html", f"{target_cycle_year} application calendar"),
            ("./sources.html", "Official sources and coverage"),
        ]
    )
    return "".join(
        f'<a href="{html.escape(url, quote=True)}">{html.escape(label)}</a>'
        for url, label in links
    )


def home_snapshot(
    today: date | None = None, *, published_audit: dict | None = None
) -> dict[str, str]:
    today = today or date.today()
    university_payload = read_json(UNIVERSITIES_PATH)
    application_payload = read_json(APPLICATIONS_PATH)
    universities = university_payload["universities"]
    applications = application_payload["applications"]
    predictions = read_json(PREDICTIONS_PATH)["predictions"]
    recurring_windows = read_json(RECURRING_WINDOWS_PATH)["recurringWindows"]
    policies = read_json(WINDOW_POLICIES_PATH)["policies"]
    coverage = read_json(COVERAGE_PATH)["universities"]
    monitor = read_json(MONITOR_STATE_PATH, {})
    source_monitor = read_json(APPLICATION_SOURCE_STATE_PATH, {"applications": {}})
    refresh_status = published_refresh_status(
        read_json(REFRESH_STATUS_PATH, {}), application_payload, monitor, source_monitor
    )
    adapter_health = read_json(PROGRAMME_ADAPTER_HEALTH_PATH, {"meta": {}})
    published_audit = published_audit or audit_published_data(
        applications,
        catalog_state=read_json(PROGRAMME_CATALOG_STATE_PATH, {"universities": {}}).get(
            "universities", {}
        ),
        adapter_health=adapter_health.get("universities", {}),
        source_state=source_monitor.get("applications", {}),
        today=today,
    )
    trusted_ids = {
        record_id
        for record_id, status in published_audit["recordTrustStatuses"].items()
        if status == "current"
    }
    trusted_applications = [item for item in applications if item["id"] in trusted_ids]

    qs_universities = [
        item for item in universities if item.get("qsPosition") is not None
    ]
    qs_ids = {item["id"] for item in qs_universities}
    target_cycle_year = primary_cycle_year(predictions, today, trusted_applications)
    # Match the board's source order. Each school counts once per status even
    # when its windows appear in more than one source section.
    sources = {
        "official": trusted_applications,
        "recurring": recurring_windows,
        "predicted": predictions,
    }
    schools_by_status, open_counts, nearest, featured = _preview_day(
        sources, qs_ids, today
    )
    # Time zones and delayed deployments can put readers on a different day.
    # Only use summaries recalculated for their exact date.
    previews = {
        day: _preview_day(sources, qs_ids, day)
        for day in (today + timedelta(days=offset) for offset in (-1, 1, 2))
    }

    coverage_by_university = {item["universityId"]: item for item in coverage}
    policies_by_university = {item["universityId"]: item for item in policies}
    manual_policy_statuses = {
        "official-entry-protected",
        "dynamic-listing-dates-not-captured",
        "official-route-current-dates-not-captured",
    }

    def needs_manual_check(university: dict) -> bool:
        university_id = university["id"]
        next_action = coverage_by_university.get(university_id, {}).get("nextAction")
        policy_status = (
            policies_by_university.get(university_id, {})
            .get("cycleGuidance", {})
            .get("status", "")
        )
        return (
            next_action in {"locate-official-entry", "verify-window-policy"}
            or university.get("admissionsDiscovery")
            in {"low-confidence", "not-found", "pending", "error"}
            or policy_status in manual_policy_statuses
        )

    next_deadline = min(
        (
            item
            for item in trusted_applications
            if date.fromisoformat(item["closesAt"]) >= today
        ),
        key=lambda item: item["closesAt"],
        default=None,
    )
    universities_by_id = {item["id"]: item for item in universities}
    university_names = {
        university_id: item["school"]
        for university_id, item in universities_by_id.items()
    }
    if next_deadline:
        deadline_date = date.fromisoformat(next_deadline["closesAt"])
        deadline_day = f"{deadline_date.day:02d}"
        deadline_month = "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split()[
            deadline_date.month - 1
        ]
        deadline_school = university_names[next_deadline["universityId"]]
        deadline_mobile_date = (
            f"{deadline_date.day} {deadline_month.title()} {deadline_date.year}"
        )
        deadline_url = next_deadline["applicationUrl"]
        deadline_note = "Official application deadline"
    else:
        deadline_day = str(len(qs_universities))
        deadline_month = "SCHOOLS"
        deadline_school = "Official admissions directory"
        deadline_mobile_date = f"TOP {len(qs_universities)}"
        deadline_url = "#application-groups"
        deadline_note = ""

    data_refreshed_at = refresh_status["dataRefreshedAt"]
    page_checked_at = refresh_status["pageCheckedAt"]
    monitoring_run_at = refresh_status.get("lastSuccessfulMonitoringRun")
    refreshed_date = date.fromisoformat(data_refreshed_at[:10])
    refresh_age_days = max((today - refreshed_date).days, 0)
    refresh_summary = (
        "Updated today"
        if refresh_age_days == 0
        else f"Updated {refresh_age_days} day{'s' if refresh_age_days != 1 else ''} ago"
    )
    monitoring_age_days = (
        max((today - date.fromisoformat(monitoring_run_at[:10])).days, 0)
        if monitoring_run_at
        else None
    )
    adapter_health_meta = adapter_health.get("meta", {})
    adapter_health_updated_at = adapter_health_meta.get("updatedAt")
    adapter_health_age_days = (
        max((today - date.fromisoformat(adapter_health_updated_at[:10])).days, 0)
        if adapter_health_updated_at
        else None
    )
    adapter_health_summary = adapter_health_meta.get("summary", {})
    total_adapters = int(adapter_health_summary.get("totalAdapters", 0))
    healthy_adapters = int(adapter_health_summary.get("healthyAdapters", 0))
    monitoring_current = (
        monitoring_age_days is not None
        and monitoring_age_days <= 2
        and adapter_health_age_days is not None
        and adapter_health_age_days <= 2
    )
    if monitoring_current and total_adapters:
        monitoring_health = (
            f"Monitoring current · {healthy_adapters}/{total_adapters} adapters healthy"
        )
        monitoring_health_zh = f"适配器 {healthy_adapters}/{total_adapters} 正常"
    else:
        monitoring_health = "Monitoring delayed"
        monitoring_health_zh = "监控延迟"
    official_start = min(item["opensAt"] for item in applications)
    official_end = max(item["closesAt"] for item in applications)

    return {
        "data_refreshed_at": f"Data refreshed: {human_date(data_refreshed_at)}",
        "page_checked_at": (
            f"Page checked: {human_date(page_checked_at)}"
            if page_checked_at
            else "Page checked: unavailable"
        ),
        "monitoring_run_at": (
            f"Last successful monitoring run: {human_date(monitoring_run_at)}"
            if monitoring_run_at
            else "Last successful monitoring run: unavailable"
        ),
        "refresh_summary": refresh_summary,
        "monitoring_health": monitoring_health,
        "monitoring_health_zh": monitoring_health_zh,
        "deadline_day": deadline_day,
        "deadline_month": deadline_month,
        "deadline_school": deadline_school,
        "deadline_mobile_date": deadline_mobile_date,
        "deadline_url": deadline_url,
        "deadline_note": deadline_note,
        "total_universities": str(len(universities)),
        "official_windows": str(len(trusted_applications)),
        "estimated_windows": str(len(predictions)),
        "open_universities": str(len(schools_by_status["open"])),
        "upcoming_universities": str(len(schools_by_status["upcoming"])),
        "future_universities": str(len(schools_by_status["future"])),
        "closed_universities": str(len(schools_by_status["closed"])),
        "manual_check_universities": str(
            sum(needs_manual_check(item) for item in qs_universities)
        ),
        "directory_universities": str(len(qs_universities)),
        "open_windows": str(sum(counts.total() for counts in open_counts.values())),
        "target_cycle_year": str(target_cycle_year),
        "dataset_date_modified": iso_date(application_payload["meta"]["updatedAt"])
        or today.isoformat(),
        "dataset_temporal_coverage": f"{official_start}/{official_end}",
        "featured_open_links": featured_university_links(
            featured["open"], universities_by_id
        ),
        "featured_upcoming_links": featured_university_links(
            featured["upcoming"], universities_by_id
        ),
        "search_landing_links": search_landing_links(
            [
                *trusted_applications,
                *recurring_windows,
                *(
                    row
                    for row in predictions
                    if row.get("basedOnRecordId") in trusted_ids
                ),
            ],
            target_cycle_year,
            today,
        ),
        "preview_date": today.isoformat(),
        "open_preview": open_school_preview(open_counts, universities_by_id, nearest),
        "local_previews": "".join(
            f'<template data-preview-date="{day}" data-open="{len(statuses["open"])}" '
            f'data-upcoming="{len(statuses["upcoming"])}" data-future="{len(statuses["future"])}" '
            f'data-windows="{sum(c.total() for c in counts.values())}">'
            f"{open_school_preview(counts, universities_by_id, deadlines)}</template>"
            for day, (statuses, counts, deadlines, _) in previews.items()
        ),
    }


def _preview_day(sources, qs_ids, day):
    """Count each school once per status and keep deadlines within their source."""
    schools_by_status: dict[str, set[str]] = defaultdict(set)
    open_counts: dict[str, Counter[str]] = {}
    nearest: dict[tuple[str, str], dict] = {}
    featured: dict[str, list[dict]] = {"open": [], "upcoming": []}
    for source, records in sources.items():
        open_counts[source] = Counter()
        for item in records:
            university_id = item["universityId"]
            if university_id not in qs_ids:
                continue
            status = application_status(item, day)
            schools_by_status[status].add(university_id)
            if status == "open":
                open_counts[source][university_id] += 1
                key = (source, university_id)
                if key not in nearest or _deadline_sort_key(item) < _deadline_sort_key(
                    nearest[key]
                ):
                    nearest[key] = item
            if source == "official" and status in featured:
                featured[status].append(item)
    return schools_by_status, open_counts, nearest, featured


def _deadline_sort_key(item: dict) -> tuple[str, bool]:
    return item["closesAt"], item.get("deadlineSemantics") != "before"


def open_school_preview(
    open_counts: dict[str, Counter[str]],
    universities: dict[str, dict],
    nearest: dict[tuple[str, str], dict],
) -> str:
    labels = {
        "official": ("Verified", "已核验"),
        "recurring": ("Recurring policy", "固定周期"),
        "predicted": ("Estimate", "预测"),
    }
    rows = []
    for source, counts in open_counts.items():
        label, label_zh = labels[source]
        for key in sorted(counts, key=lambda key: universities[key]["qsPosition"]):
            if len(rows) == 10:
                return "".join(rows)
            school = universities[key]
            name = html.escape(school["school"])
            translated = html.escape(school.get("schoolZh") or school["school"])
            rank = str(school.get("rankDisplay") or school["qsRank"])
            rank = html.escape(rank if rank.startswith("=") else f"#{rank}")
            count = counts[key]
            deadline = nearest[source, key]
            day = date.fromisoformat(deadline["closesAt"]).isoformat()
            before = deadline.get("deadlineSemantics") == "before"
            school_id = html.escape(key, quote=True)
            suffix = '<span lang="zh-CN"> 之前</span>' if before else ""
            rows.append(
                f'<li data-preview-school="{school_id}" data-preview-source="{source}">'
                f'<a href="./university/{school_id}/">'
                f'<span><strong><span lang="en">{name}</span><span lang="zh-CN">{translated}</span></strong>'
                f'<span class="preview-info">QS {rank} · '
                f'<span lang="en">{count} window{"s" if count != 1 else ""}</span>'
                f'<span lang="zh-CN">{count} 个窗口</span></span></span>'
                f'<span><span class="preview-source"><span lang="en">{label} · Next deadline'
                f'{" before" if before else ""}</span><span lang="zh-CN">{label_zh} · 最近截止</span></span>'
                f'<time datetime="{day}">{day}{suffix}</time></span></a></li>'
            )
    return "".join(rows)


def render_home_snapshot(
    source: str, today: date | None = None, *, published_audit: dict | None = None
) -> str:
    snapshot = home_snapshot(today, published_audit=published_audit)
    rendered = source
    raw_html_keys = {
        "open_preview",
        "local_previews",
        "featured_open_links",
        "featured_upcoming_links",
        "search_landing_links",
    }
    for key, value in snapshot.items():
        rendered = rendered.replace(
            f"{{{{GRADWINDOW_{key.upper()}}}}}",
            value if key in raw_html_keys else html.escape(value, quote=True),
        )
    unresolved = sorted(set(re.findall(r"\{\{GRADWINDOW_[A-Z_]+\}\}", rendered)))
    if unresolved:
        raise ValueError(f"Unresolved home snapshot tokens: {', '.join(unresolved)}")
    return rendered


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "other"


def _directory_rankings() -> dict[str, str]:
    """Use published ranking rows, including tied ranks and rank bands."""
    labels: dict[str, list[str]] = defaultdict(list)
    for key, ranking in read_json(GLOBAL_RANKINGS_PATH)["rankings"].items():
        if key not in LIVE_RANKINGS or ranking.get("available") is False:
            continue
        for row in ranking["rows"]:
            if row.get("universityId") and row.get("rankDisplay"):
                labels[row["universityId"]].append(
                    f"{ranking['shortLabel']} {row['rankDisplay']} ({ranking['edition']})"
                )
    return {key: " · ".join(values) for key, values in labels.items()}


def _admissions_label(university: dict) -> str:
    if university.get("undergraduateOnly"):
        return "Undergraduate admissions"
    return "Admissions entry"


def university_links(university: dict) -> str:
    homepage = html.escape(university["homepageUrl"], quote=True)
    links = f'<a href="{homepage}">University website</a>'
    if admissions := university.get("admissionsUrl"):
        links += (
            f' · <a href="{html.escape(admissions, quote=True)}">'
            f"{_admissions_label(university)}</a>"
        )
    return links


def deadline_month_title(month: str, *, archived: bool, estimates_only: bool) -> str:
    kind = "Deadline Estimates" if estimates_only else "Deadlines"
    suffix = " (Archive)" if archived else ""
    return f"{month_label(month)} Master's Application {kind}{suffix}"


def deadline_navigation(month: str, active_months: list[str]) -> str:
    """Link to actual remaining official or policy rows, never inferred cycles."""
    if not active_months:
        return ""
    links = []
    if month in active_months:
        links.append('<a href="#next-deadline">Jump to the next deadline</a>')
        later = next((key for key in active_months if key > month), None)
        if later:
            links.append(
                f'<a href="../{later}/#next-deadline">Next month with dates · {month_label(later)}</a>'
            )
    else:
        nearest = active_months[0]
        links.append(
            f'<a href="../{nearest}/#next-deadline">Nearest deadlines · {month_label(nearest)}</a>'
        )
        same_month = next(
            (key for key in active_months if key > month and key[5:] == month[5:]),
            None,
        )
        if same_month and same_month != nearest:
            links.append(
                f'<a href="../{same_month}/#next-deadline">Compare {month_label(same_month)}</a>'
            )
    return (
        '<nav class="intake-links" aria-label="Upcoming deadlines">'
        + "".join(links)
        + "</nav>"
    )


def active_school_deadlines(
    deadlines: list[dict], programs: list[dict], today: date
) -> dict[str, list[dict]]:
    """Keep partial dates separate from the calendar and full window indexes."""
    if not deadlines:
        return {}
    eligible = {
        (p["universityId"], p["id"])
        for p in programs
        if p.get("admissionStatus") != "paused"
    }
    result = defaultdict(list)
    day = today.isoformat()
    for row in sorted(deadlines, key=_deadline_sort_key):
        if (
            row.get("dataStatus") != "deadline-only"
            or row.get("opensAt")
            or (row["universityId"], row["programmeId"]) not in eligible
            or row["closesAt"] < day
            or (row["closesAt"] == day and row.get("deadlineSemantics") == "before")
        ):
            continue
        result[row["universityId"]].append(row)
    return result


def _timeline_schools(
    school_events: dict[str, dict[str, list[dict]]], schools: dict[str, str]
) -> str:
    """Link each university's first listed event of each kind in this month."""
    if len(school_events) < 2:
        return ""
    entries = []
    for uid in sorted(school_events, key=lambda key: schools[key]):
        links = []
        for kind, rows in school_events[uid].items():
            href = f"../../university/{uid}/#window-{rows[0]['id']}"
            count = f"{len(rows)} {kind}{'s' if len(rows) != 1 else ''}"
            links.append(f'<a href="{html.escape(href, quote=True)}">{count}</a>')
        entries.append(
            f"<li><b>{html.escape(schools[uid])}</b> {' · '.join(links)}</li>"
        )
    return (
        '<details class="timeline-schools">'
        f"<summary>Browse all {len(entries)} universities this month</summary>"
        "<p>Each count links to that university’s first matching round this month.</p>"
        f"<ul>{''.join(entries)}</ul></details>"
    )


def render_country_timeline(
    official: list[dict],
    today: date,
    schools: dict[str, str],
    programmes: dict[str, str],
    groups: dict[str, str],
    categories: dict[str, str],
    prerequisites: dict[str, dict],
) -> str:
    """Group each verified window once, by the next action for its round."""
    if not official:
        return ""
    as_of = today.isoformat()
    events: dict[str, dict[str, list[dict]]] = {}
    for row in official:
        opening = row["opensAt"] > as_of
        month = row["opensAt" if opening else "closesAt"][:7]
        kind = "opening" if opening else "deadline"
        events.setdefault(month, {}).setdefault(kind, []).append(row)

    months = []
    for month, kinds in sorted(events.items()):
        examples = []
        school_events: dict[str, dict[str, list[dict]]] = defaultdict(dict)
        for kind, rows in kinds.items():
            opening = kind == "opening"
            field = "opensAt" if opening else "closesAt"
            rows.sort(key=lambda r: (r[field], _deadline_sort_key(r), r["id"]))
            for item in rows:
                school_events[item["universityId"]].setdefault(kind, []).append(item)
            row = rows[0]
            day = row[field]
            label = "Opens" if opening else "Deadline"
            when = human_date(day) if opening else deadline_text(row, human=True)
            uid = row["universityId"]
            href = f"../../university/{uid}/#window-{row['id']}"
            scope = scope_name(row, programmes, groups)
            evidence = window_evidence(row, "official", prerequisites.get(row["id"]))
            count = f"{len(rows)} {kind}{'s' if len(rows) != 1 else ''}"
            example = (
                f'<p data-event="{kind}"><b>{label} · <time datetime="{day}">{when}</time></b><br>'
                f'<a href="{html.escape(href, quote=True)}">{html.escape(schools[uid])} · '
                f"{html.escape(scope)}</a> · {html.escape(row['intake'])}<br>"
                f"<small>{window_context(row, categories)}<br>{evidence}</small></p>"
            )
            examples.append((day, kind, count, example))
        examples.sort()
        expanded = " open" if not months else ""
        months.append(
            f"<details{expanded}><summary><strong>{month_label(month)}</strong> · "
            f"{' · '.join(count for _, _, count, _ in examples)}</summary>"
            f"{''.join(example for _, _, _, example in examples)}"
            f"{_timeline_schools(school_events, schools)}</details>"
        )
    return (
        '<section class="country-timeline"><h2>Application timeline</h2>'
        "<p>Each verified round counts once. Open rounds appear under their deadline "
        "month, future rounds under their opening month. Expand a month for the "
        "earliest example of each kind. A “before” deadline excludes the day shown. "
        '<a href="#university-directory">Skip to universities</a></p>'
        f"{''.join(months)}</section>"
    )


def generate_index_pages(
    output_dir: Path,
    public_site_url: str,
    today: date | None = None,
    *,
    asset_version: str | None = None,
    quarantined_record_ids: set[str] | None = None,
    reviewed_deadlines: list[dict] | None = None,
) -> list[tuple[str, str | None]]:
    today = today or date.today()
    universities = read_json(UNIVERSITIES_PATH)["universities"]
    applications = read_json(APPLICATIONS_PATH)["applications"]
    predictions = read_json(PREDICTIONS_PATH)["predictions"]
    aggregate_applications, aggregate_predictions = filter_seo_aggregate_records(
        applications,
        predictions,
        quarantined_record_ids or set(),
    )
    recurring_windows = read_json(RECURRING_WINDOWS_PATH)["recurringWindows"]
    monitor_entries = read_json(MONITOR_STATE_PATH, {"universities": {}}).get(
        "universities", {}
    )
    programs = read_json(PROGRAMS_PATH)["programs"]
    groups = read_json(PROGRAMME_GROUPS_PATH)["groups"]
    applicant_categories = read_json(APPLICANT_CATEGORIES_PATH)["categories"]
    program_names = {item["id"]: item["name"] for item in programs}
    group_names = {item["id"]: item["name"] for item in groups}
    applicant_category_names = {
        item["id"]: item["labelEn"] for item in applicant_categories
    }
    university_names = {item["id"]: item["school"] for item in universities}
    indexed_countries = {
        item["country"] for item in universities if item.get("qsPosition") is not None
    }
    target_cycle_year = primary_cycle_year(
        aggregate_predictions, today, aggregate_applications
    )
    prerequisites = official_prerequisites(aggregate_applications)
    pending: dict[str, set[str]] = defaultdict(set)
    for row in applications:
        if quarantined_record_ids and row["id"] in quarantined_record_ids:
            pending[row["universityId"]].add(
                scope_name(row, program_names, group_names)
            )
    generated_urls = generate_application_guides(
        output_dir, public_site_url, asset_version
    )
    subjects = subject_windows(aggregate_applications, program_names, today)
    generated_urls.extend(
        generate_subject_pages(
            output_dir,
            public_site_url,
            subjects,
            university_names,
            program_names,
            applicant_category_names,
            prerequisites,
            today,
            asset_version,
        )
    )
    comparisons: dict[str, list[str]] = defaultdict(list)
    # Index the exact same verified rounds published on the subject pages.
    # A programme or even a deadline can be shared by multiple applicant groups.
    round_topics: dict[str, tuple[str, int]] = {}
    for slug, windows in subjects.items():
        participating = {item["universityId"] for item in windows}
        for item in windows:
            round_topics[item["id"]] = (slug, len(participating))
        for school_id in participating:
            comparisons[school_id].append(
                f'<a href="../../subjects/{slug}/">{TOPICS[slug]}</a>'
            )
    all_records = [
        *aggregate_applications,
        *recurring_windows,
        *aggregate_predictions,
    ]
    intake_counts = Counter(
        slug for item in all_records if (slug := intake_slug(item)) is not None
    )
    valid_intake_slugs = {
        slug
        for slug, count in intake_counts.items()
        if count >= MIN_SEARCH_LANDING_RECORDS
    }
    official_by_university: dict[str, list[dict]] = defaultdict(list)
    recurring_by_university: dict[str, list[dict]] = defaultdict(list)
    predicted_by_university: dict[str, list[dict]] = defaultdict(list)
    partials = active_school_deadlines(reviewed_deadlines or [], programs, today)
    programme_links = {p["id"]: p.get("applicationUrl") for p in programs}
    for item in aggregate_applications:
        official_by_university[item["universityId"]].append(item)
    for item in recurring_windows:
        recurring_by_university[item["universityId"]].append(item)
    for item in aggregate_predictions:
        predicted_by_university[item["universityId"]].append(item)

    directory_rankings = _directory_rankings()
    for university in universities:
        university_dir = output_dir / "university" / university["id"]
        university_dir.mkdir(parents=True, exist_ok=True)
        university_id = university["id"]
        official = official_by_university[university_id]
        estimated = predicted_by_university[university_id]
        recurring = recurring_by_university[university_id]
        deadlines = partials.get(university_id, [])
        all_records = [*official, *recurring, *estimated]
        sources = {
            key
            for key, rows in (
                ("official", official),
                ("deadline-only", deadlines),
                ("recurring", recurring),
                ("predicted", estimated),
            )
            if rows
        }
        calendar_records = [
            item
            for item in [*official, *recurring]
            if application_status(item, today) != "closed"
        ]
        if calendar_records:
            (university_dir / "deadlines.ics").write_text(
                render_university_calendar(
                    university["school"],
                    calendar_records,
                    program_names,
                    group_names,
                    prerequisites=prerequisites,
                ),
                encoding="utf-8",
                newline="",
            )
        indexable = bool(all_records)
        canonical = f"{public_site_url}/university/{university['id']}/"
        if university.get("rankDisplay"):
            ranking_label = f"QS {university['rankDisplay']}"
        elif university.get("undergraduateOnly"):
            ranking_label = "Undergraduate directory"
        else:
            ranking_label = directory_rankings.get(
                university_id, "University directory"
            )
        country_label = html.escape(university["country"])
        if university["country"] in indexed_countries:
            country_label = (
                f'<a href="../../country/{slugify(university["country"])}/">'
                f"{country_label}</a>"
            )
        monitor_item = monitor_entries.get(university_id, {})
        organization = {
            "@type": "CollegeOrUniversity",
            "name": university["school"],
            "url": university["homepageUrl"],
        }
        alternate = ""
        if (
            university.get("schoolZh")
            and university["schoolZh"] != university["school"]
        ):
            organization["alternateName"] = university["schoolZh"]
            alternate = (
                f'<span lang="zh-CN">{html.escape(university["schoolZh"])}</span> · '
            )
        body = (
            f'<p class="back"><a href="../../">Back to tracker</a></p>'
            f"<p>{alternate}{html.escape(ranking_label)} · "
            f"{country_label}</p>"
            f"<p>{university_links(university)}</p>"
            + (
                '<p><a href="../../undergraduate.html">Browse undergraduate applications</a></p>'
                if university.get("undergraduateOnly") and not indexable
                else render_university_product_actions(
                    university_id,
                    university["school"],
                    has_calendar=bool(calendar_records),
                )
            )
            + school_guide_link(university_id)
            + render_pending_scopes(pending.get(university_id))
            + render_university_summary(
                official,
                recurring,
                estimated,
                monitor_item,
                today,
                valid_intake_slugs,
                program_names,
                group_names,
                applicant_category_names,
                prerequisites,
                deadlines=deadlines,
            )
            + (
                '<p class="intake-links"><strong>Compare deadlines</strong>'
                + "".join(comparisons[university_id])
                + "</p>"
                if university_id in comparisons
                else ""
            )
            + (
                university_window_finder(asset_version, sources, today)
                if len(all_records) + len(deadlines) > 1
                else ""
            )
            + render_window_list(
                official,
                "Verified official windows",
                program_names,
                group_names,
                applicant_category_names,
                valid_intake_slugs,
                prerequisites=prerequisites,
                today=today,
                round_topics=round_topics,
            )
            + render_school_deadlines(
                deadlines, program_names, applicant_category_names, programme_links
            )
            + render_window_list(
                recurring,
                "Official recurring policies (cycle year mapped by GradWindow)",
                program_names,
                group_names,
                applicant_category_names,
                valid_intake_slugs,
                recurring=True,
                today=today,
            )
            + render_window_list(
                estimated,
                "Next-cycle calendar-shift references",
                program_names,
                group_names,
                applicant_category_names,
                valid_intake_slugs,
                predicted=True,
                today=today,
            )
        )
        if indexable:
            school_year = university_cycle_year(all_records, target_cycle_year, today)
            title = university_page_title(university["school"], school_year)
            description = university_meta_description(
                university["school"],
                official,
                recurring,
                estimated,
                school_year,
                deadline_count=len(deadlines),
            )
        elif deadlines:
            title = university_page_title(university["school"], None)
            description = trim_description(
                f"Check master's deadlines and applicant requirements for {university['school']}. "
                "Confirm opening dates with the university."
            )
        else:
            title = f"{university['school']} Admissions Sources"
            description = trim_description(
                f"Find official admissions information for {university['school']}. "
                "Check the university website for current requirements, application routes and deadlines."
            )
        modified = latest_date(
            records_lastmod(all_records),
            records_lastmod(deadlines),
            monitor_item.get("checkedAt"),
        )
        (university_dir / "index.html").write_text(
            render_static_page(
                title,
                description,
                body,
                canonical,
                [
                    ("GradWindow", f"{public_site_url}/"),
                    (university["school"], canonical),
                ],
                indexable=indexable,
                about=organization if indexable else None,
                asset_version=asset_version,
                date_modified=modified,
            ),
            encoding="utf-8",
        )
        if indexable:
            generated_urls.append((canonical, modified))

    by_country: dict[str, list[dict]] = {}
    for university in universities:
        if university.get("qsPosition") is None:
            continue
        by_country.setdefault(university["country"], []).append(university)
    for country, items in by_country.items():
        country_slug = slugify(country)
        country_dir = output_dir / "country" / country_slug
        country_dir.mkdir(parents=True, exist_ok=True)
        official_dates = [
            row
            for school in items
            for row in official_by_university[school["id"]]
            if application_status(row, today) != "closed"
        ]
        country_windows = official_dates + [
            row
            for school in items
            for row in recurring_by_university[school["id"]]
            if application_status(row, today) != "closed"
        ]
        timeline = render_country_timeline(
            official_dates,
            today,
            university_names,
            program_names,
            group_names,
            applicant_category_names,
            prerequisites,
        )
        modified = records_lastmod(country_windows)
        deadlines: dict[str, dict] = {}
        for row in sorted(country_windows, key=_deadline_sort_key):
            deadlines.setdefault(row["universityId"], row)

        def country_entry(school: dict, row: dict | None, *, has_dates: bool) -> str:
            url = f"../../university/{school['id']}/"
            link = f'<a href="{url}">{html.escape(school["school"])}</a>'
            if row:
                scope = html.escape(scope_name(row, program_names, group_names))
                when = html.escape(deadline_text(row, human=True))
                recurring_policy = bool(row.get("policyCheckedAt"))
                basis = (
                    "Recurring policy, year mapped" if recurring_policy else "Verified"
                )
                evidence = window_evidence(
                    row,
                    "recurring" if recurring_policy else "official",
                    prerequisites.get(row["id"]),
                )
                link += (
                    f'<br><small>{basis} · <a href="{url}#window-{html.escape(row["id"], quote=True)}">'
                    f"{when} · {scope}</a> · {html.escape(row['intake'])} · "
                    f"{window_context(row, applicant_category_names)}<br>{evidence}</small>"
                )
            elif has_dates:
                link += "<br><small>No upcoming verified or recurring-policy deadline listed.</small>"
            link += f"<br><small>{university_links(school)}</small>"
            return f"<li><strong>QS {html.escape(school['rankDisplay'])}</strong><div>{link}</div></li>"

        rows = "".join(
            country_entry(item, deadlines.get(item["id"]), has_dates=bool(deadlines))
            for item in sorted(items, key=lambda value: value["qsPosition"])
        )
        canonical = f"{public_site_url}/country/{country_slug}/"
        location = country
        if country in {
            "United Kingdom",
            "United States",
            "Netherlands",
            "United Arab Emirates",
        }:
            location = f"the {country}"
        if deadlines:
            summary = (
                f"Upcoming master's deadlines are listed for {len(deadlines)} of "
                f"{len(items)} QS Top 200 universities in {location}."
                if len(items) > 1
                else f"Find the next master's deadline for {items[0]['school']} in {location}."
            )
            guidance = (
                "The directory shows each university’s earliest verified or recurring "
                "deadline. Check the applicant group and intake for your programme."
            )
            description = (
                f"{summary} Check official sources, round details and admissions links."
            )
        else:
            summary = "No upcoming verified or recurring-policy deadline listed."
            guidance = (
                "Applications may still be open. Check the university links below "
                "for current dates and entry requirements."
            )
            scope = items[0]["school"] if len(items) == 1 else "QS Top 200 universities"
            description = f"Find official master's admissions information for {scope} in {location}. {summary}"
        body = (
            '<p class="back"><a href="../../">Back to tracker</a></p>'
            f"<p>{html.escape(summary)}</p>"
            f'<p class="trust-note">As of {human_date(today.isoformat())}</p>'
            f'{timeline}<h2 id="university-directory">University directory</h2><p>{guidance}</p>'
            f'<ul class="country-schools">{rows}</ul>'
        )
        (country_dir / "index.html").write_text(
            render_static_page(
                f"QS Top 200 master's applications in {location}",
                trim_description(description),
                body,
                canonical,
                [
                    ("GradWindow", f"{public_site_url}/"),
                    (country, canonical),
                ],
                asset_version=asset_version,
                date_modified=modified,
            ),
            encoding="utf-8",
        )
        generated_urls.append((canonical, modified))

    by_month: dict[str, list[tuple[dict, str]]] = {}
    for item in aggregate_applications:
        by_month.setdefault(item["closesAt"][:7], []).append((item, "official"))
    for item in recurring_windows:
        by_month.setdefault(item["closesAt"][:7], []).append((item, "recurring"))
    for item in aggregate_predictions:
        by_month.setdefault(item["closesAt"][:7], []).append((item, "predicted"))
    remaining = {
        month: {
            row["id"]
            for row, status in items
            if status != "predicted" and application_status(row, today) != "closed"
        }
        for month, items in by_month.items()
    }
    active_months = sorted(month for month, ids in remaining.items() if ids)
    for month, items in by_month.items():
        month_dir = output_dir / "deadline" / month
        month_dir.mkdir(parents=True, exist_ok=True)
        label = month_label(month)
        rows = []
        counts = Counter(status for _, status in items)
        estimates_only = counts["predicted"] == len(items)
        archived = all(application_status(row, today) == "closed" for row, _ in items)
        title = deadline_month_title(
            month, archived=archived, estimates_only=estimates_only
        )
        if archived:
            summary = (
                f"All listed dates for {label} have passed. "
                "Use this archive to compare earlier application rounds, applicant groups and sources."
            )
        elif estimates_only:
            summary = (
                f"All dates for {label} are unofficial estimates based on earlier cycles. "
                "Check the university website for a confirmed deadline before applying."
            )
        elif not remaining[month]:
            summary = (
                f"Only unofficial estimates remain for {label}. "
                "The verified deadlines and dates based on recurring university policies have passed."
            )
        else:
            summary = (
                f"Compare master's application deadlines in {label}. "
                "Check the programme, intake, round, applicant group and official source for each date."
            )
        target_set = False
        schools = len({row["universityId"] for row, _ in items})
        for item, status in sorted(
            items,
            key=lambda pair: (_deadline_sort_key(pair[0]), pair[0]["universityId"]),
        ):
            school_id = item["universityId"]
            school = html.escape(university_names[school_id])
            anchor = html.escape(item["id"], quote=True)
            source_type = {
                "official": "Verified official deadline",
                "recurring": "Official recurring policy, year mapped by GradWindow",
                "predicted": "Unofficial estimate from a prior cycle",
            }[status]
            evidence = window_evidence(item, status, prerequisites.get(item["id"]))
            scope = html.escape(scope_name(item, program_names, group_names))
            target = ""
            if not target_set and item["id"] in remaining[month]:
                target = ' id="next-deadline"'
                target_set = True
            rows.append(
                f"<li{target}><strong>{html.escape(deadline_text(item, human=True))} · {source_type}</strong>"
                f'<a href="../../university/{school_id}/#window-{anchor}">{school} — {scope}</a>'
                f"<br>{html.escape(item['intake'])} · {window_context(item, applicant_category_names)}"
                f"<br><small>{evidence}</small></li>"
            )
        canonical = f"{public_site_url}/deadline/{month}/"
        modified = records_lastmod([item for item, _ in items])
        body = (
            '<p class="back"><a href="../../">Back to tracker</a></p>'
            f"<p>{summary}</p>"
            f"{deadline_navigation(month, active_months)}"
            f"<p>{schools} {'universities' if schools != 1 else 'university'} · "
            f"{counts['official']} verified · {counts['recurring']} recurring · "
            f"{counts['predicted']} unofficial estimates</p>"
            f'<p class="trust-note">As of {human_date(today.isoformat())}</p>'
            f'<ul class="month-deadlines">{"".join(rows)}</ul>'
        )
        (month_dir / "index.html").write_text(
            render_static_page(
                title,
                summary,
                body,
                canonical,
                [
                    ("GradWindow", f"{public_site_url}/"),
                    (f"Deadlines in {label}", canonical),
                ],
                asset_version=asset_version,
                date_modified=modified,
            ),
            encoding="utf-8",
        )
        generated_urls.append((canonical, modified))

    by_opening_month: dict[str, list[tuple[dict, str]]] = defaultdict(list)
    by_intake: dict[str, list[tuple[dict, str]]] = defaultdict(list)
    for data_status, records in (
        ("official", aggregate_applications),
        ("recurring", recurring_windows),
        ("predicted", aggregate_predictions),
    ):
        for item in records:
            by_opening_month[item["opensAt"][:7]].append((item, data_status))
            if slug := intake_slug(item):
                by_intake[slug].append((item, data_status))

    school_info = {u["id"]: u for u in universities}
    for mode, pages in (("opening", by_opening_month), ("intake", by_intake)):
        eligible = {
            key: rows
            for key, rows in sorted(pages.items())
            if len(rows) >= MIN_SEARCH_LANDING_RECORDS
        }
        states = {key: landing_focus(rows, today)[0] for key, rows in eligible.items()}
        for key, items in eligible.items():
            folder = output_dir / mode / key
            folder.mkdir(parents=True, exist_ok=True)
            canonical = f"{public_site_url}/{mode}/{key}/"
            label = month_label(key) if mode == "opening" else intake_page_label(key)
            title, description = landing_metadata(label, mode, states[key])
            crumb = (
                f"Applications opening in {label}"
                if mode == "opening"
                else f"{label} intake"
            )
            body = render_landing_summary(
                items,
                school_info,
                mode,
                today,
                program_names,
                group_names,
                applicant_category_names,
                prerequisites,
                asset_version,
            )
            modified = records_lastmod([item for item, _ in items])
            (folder / "index.html").write_text(
                render_static_page(
                    title,
                    description,
                    '<p class="back"><a href="../../">Back to tracker</a></p>'
                    + landing_navigation(key, mode, states)
                    + body,
                    canonical,
                    [("GradWindow", f"{public_site_url}/"), (crumb, canonical)],
                    asset_version=asset_version,
                    date_modified=modified,
                ),
                encoding="utf-8",
            )
            generated_urls.append((canonical, modified))
    return generated_urls


def subject_windows(
    reviewed: list[dict], names: dict[str, str], today: date
) -> dict[str, list[dict]]:
    """Keep individual, verified programme rounds with enough schools to compare."""
    groups: dict[str, list[dict]] = defaultdict(list)
    for row in reviewed:
        if (
            row["scopeType"] != "programme"
            or application_status(row, today) == "closed"
        ):
            continue
        slug = topic_for_programme(names.get(row["scopeId"], ""))
        if slug:
            groups[slug].append(row)
    return {
        slug: sorted(rows, key=lambda r: (_deadline_sort_key(r), r["id"]))
        for slug, rows in sorted(groups.items())
        if len({r["universityId"] for r in rows}) >= 3
    }


def subject_filters(
    rows: list[dict], schools: dict[str, str], categories: dict[str, str]
) -> str:
    """Offer exact source labels, including distinct terms within the same year."""

    def select(name: str, label: str, options: dict[str, str]) -> str:
        empty = (
            "Choose a second university"
            if name == "compare"
            else f"Any {label.lower()}"
        )
        choices = "".join(
            f'<option value="{html.escape(key, quote=True)}">{html.escape(value)}</option>'
            for key, value in sorted(
                options.items(), key=lambda pair: pair[1].casefold()
            )
        )
        return (
            f'<label>{label}<select name="{name}">'
            f'<option value="">{empty}</option>{choices}</select></label>'
        )

    universities = {r["universityId"]: schools[r["universityId"]] for r in rows}
    intakes = {r["intake"]: r["intake"] for r in rows}
    groups = {
        key: categories.get(key, key)
        for row in rows
        for key in row["applicantCategories"]
    }
    return (
        '<form class="subject-filters" aria-label="Filter application windows" hidden>'
        + select("university", "University", universities)
        + select("compare", "Compare with", universities)
        + select("intake", "Intake", intakes)
        + select("applicant", "Applicant group", groups)
        + '<output aria-live="polite"></output>'
        '<button type="reset">Clear filters</button></form>'
    )


def subject_entry_years(rows: list[dict]) -> str:
    years = {(r.get("intakeDetails") or {}).get("cycleYear") for r in rows}
    if None in years or not 1 <= len(years) <= 2:
        return ""
    return " for " + " and ".join(map(str, sorted(years))) + " Entry"


def subject_directory(cards: dict[str, str], cache_key: str) -> str:
    if not cards:
        return (
            "<p>No subjects currently have enough verified windows for comparison.</p>"
        )
    links = []
    sections = []
    for area, (label, topics) in SUBJECT_AREAS.items():
        entries = [cards[slug] for slug in topics if slug in cards]
        if not entries:
            continue
        title = html.escape(label)
        links.append(f'<a href="#area-{area}">{title}</a>')
        sections.append(
            f'<section data-area id="area-{area}" aria-labelledby="heading-{area}">'
            f'<div class="area-heading"><h2 id="heading-{area}">{title}</h2>'
            '<a href="#browse-subjects">Back to top</a></div>'
            f'<div class="landing-grid">{"".join(entries)}</div></section>'
        )
    return (
        '<div id="browse-subjects">'
        '<form class="subject-search" role="search" hidden>'
        '<label for="find-subject">Find a subject</label>'
        '<input type="search" id="find-subject" autocomplete="off" '
        'placeholder="Try finance, AI or physics">'
        '<button type="reset">Clear</button>'
        '<output aria-live="polite"></output></form>'
        '<nav class="subject-areas" aria-label="Browse by area">'
        + "".join(links)
        + "</nav></div>"
        + "".join(sections)
        + f'<script type="module" src="../subject-directory.js{cache_key}"></script>'
    )


def generate_application_guides(
    output: Path, base: str, asset_version: str | None
) -> list[tuple[str, str | None]]:
    urls = []
    guides = (
        CHECKLIST,
        DATA_SCIENCE,
        *(comparison_guide(item) for item in COMPARISONS),
    )
    hub = ("Application guides", f"{base}/guides/")
    for guide in guides:
        folder = output / "guides" / guide.slug
        folder.mkdir(parents=True, exist_ok=True)
        canonical = f"{base}/guides/{guide.slug}/"
        reviewed = (
            '<p class="trust-note">Official guidance checked on '
            f'<time datetime="{guide.reviewed}">{human_date(guide.reviewed)}</time>. '
            "Recheck the linked instructions for your intake.</p>"
        )
        (folder / "index.html").write_text(
            render_static_page(
                guide.title,
                guide.description,
                reviewed + guide.body,
                canonical,
                [("GradWindow", f"{base}/"), hub, (guide.label, canonical)],
                page_type="WebPage",
                asset_version=asset_version,
                date_modified=guide.reviewed,
            ),
            encoding="utf-8",
        )
        urls.append((canonical, guide.reviewed))
    modified = max(guide.reviewed for guide in guides)
    (output / "guides" / "index.html").write_text(
        render_static_page(
            "Master’s Application Guides by Subject",
            "Compare master’s entry requirements by subject, check prior coursework and work "
            "experience, then prepare your references and transcripts for the right round.",
            guide_directory(),
            hub[1],
            [("GradWindow", f"{base}/"), hub],
            asset_root="../",
            asset_version=asset_version,
            date_modified=modified,
        ),
        encoding="utf-8",
    )
    urls.append((hub[1], modified))
    return urls


def subject_preparation(slug: str) -> str:
    question, advice = PREPARATION[slug]
    example = (
        f'<p><a href="../../guides/{DATA_SCIENCE.slug}/">'
        "Compare prerequisites at Helsinki, ETH Zurich and UCL</a></p>"
        if slug == "data-science"
        else ""
    )
    for item in COMPARISONS:
        if slug in item.subjects:
            example += (
                f'<p><a href="../../guides/{item.slug}/">'
                f"{html.escape(item.label)} · {html.escape(item.question)}</a></p>"
            )
    return (
        f'{example}<details class="subject-preparation">'
        f"<summary>{html.escape(question)}</summary>"
        f"<p>{html.escape(advice)}</p>"
        f'<p><a href="../../guides/{CHECKLIST.slug}/">Prepare transcripts and references</a></p>'
        "</details>"
    )


def generate_subject_pages(
    output: Path,
    base: str,
    subjects: dict[str, list[dict]],
    schools: dict[str, str],
    programmes: dict[str, str],
    categories: dict[str, str],
    prerequisites: dict[str, dict],
    today: date,
    asset_version: str | None,
) -> list[tuple[str, str | None]]:
    """Link exact dates back to the same rounds and evidence as school pages."""
    urls = []
    root = ("GradWindow", f"{base}/")
    hub = ("Subjects", f"{base}/subjects/")
    guide = "guides/masters-application-deadlines"
    stamp = human_date(today.isoformat())

    def publish(
        path: str,
        label: str,
        title: str,
        description: str,
        content: str,
        records: list[dict],
        *,
        indexable: bool = True,
    ) -> None:
        canonical = f"{base}/{path}/"
        folder = output / path
        folder.mkdir(parents=True, exist_ok=True)
        parents = [root, hub] if path.startswith("subjects/") else [root]
        if path == guide:
            parents.append(("Application guides", f"{base}/guides/"))
        modified = records_lastmod(records)
        page = render_static_page(
            title,
            description,
            content,
            canonical,
            [*parents, (label, canonical)],
            indexable=indexable,
            page_type="WebPage" if path == guide else "CollectionPage",
            date_modified=modified,
            asset_version=asset_version,
            asset_root="../" if path == "subjects" else "../../",
        )
        (folder / "index.html").write_text(page, encoding="utf-8")
        if indexable:
            urls.append((canonical, modified))

    def highlight(item: dict, kind: str) -> str:
        deadline = kind == "deadline"
        value = item["closesAt" if deadline else "opensAt"]
        label = deadline_text(item, human=True) if deadline else human_date(value)
        context = window_context(item, categories)
        if condition := prerequisites.get(item["id"]):
            context += f" · Requirement: {html.escape(condition['text'])}"
        return (
            f'<p data-next="{kind}"><b>Next {kind} · '
            f'<time datetime="{value}">{label}</time></b>'
            f'<a href="#round-{html.escape(item["id"], quote=True)}">'
            f"{html.escape(programmes[item['scopeId']])}</a>"
            f"<span>{html.escape(schools[item['universityId']])} · "
            f"{html.escape(item['intake'])}</span>"
            f"<small>{context}</small></p>"
        )

    def entry(item: dict, *, filterable: bool = False) -> str:
        school = html.escape(schools[item["universityId"]])
        name = html.escape(programmes[item["scopeId"]])
        opening = "Opened" if item["opensAt"] < today.isoformat() else "Opens"
        link = html.escape(
            f"../../university/{item['universityId']}/#window-{item['id']}", quote=True
        )
        condition = prerequisites.get(item["id"])
        evidence = window_evidence(item, "official", condition)
        attributes = ""
        if filterable:
            attributes = (
                f' id="round-{html.escape(item["id"], quote=True)}"'
                f' data-university="{html.escape(item["universityId"], quote=True)}"'
                f' data-programme="{html.escape(item["scopeId"], quote=True)}"'
                f' data-intake="{html.escape(item["intake"], quote=True)}"'
                f' data-applicants="{html.escape(" ".join(item["applicantCategories"]), quote=True)}"'
            )
            if condition:
                attributes += (
                    f' data-requirement="{html.escape(condition["text"], quote=True)}"'
                )
            application = item.get("applicationUrl")
            if application and application != item["sourceUrl"]:
                evidence += f' · <a href="{html.escape(application, quote=True)}">Application page</a>'
            evidence += track_round_link(item["id"])
            guide_link = PROGRAMME_GUIDE_LINKS.get(
                (item["universityId"], item["scopeId"])
            )
            if guide_link:
                evidence += f" · {guide_link}"
        return (
            f'<li class="subject-entry"{attributes}><div class="subject-programme">'
            f"<strong>{school} · {html.escape(item['intake'])}</strong>"
            f'<a href="{link}">{name}</a>'
            f"<br><span>{window_context(item, categories)}</span></div>"
            '<div class="subject-dates">'
            f'<b>Deadline · <time datetime="{item["closesAt"]}">{deadline_text(item, human=True)}</time></b>'
            f'<span>{opening} <time datetime="{item["opensAt"]}">{human_date(item["opensAt"])}</time></span></div>'
            f"<small>{evidence}</small></li>"
        )

    cards = {}
    all_rows = []
    cache_key = f"?v={asset_version}" if asset_version else ""
    for slug, rows in subjects.items():
        name = TOPICS[slug]
        all_rows.extend(rows)
        count = len({row["universityId"] for row in rows})
        courses = len({(row["universityId"], row["scopeId"]) for row in rows})
        opened = [r for r in rows if application_status(r, today) == "open"]
        later = sorted(
            (r for r in rows if r["opensAt"] > today.isoformat()),
            key=lambda r: r["opensAt"],
        )
        featured = opened[0] if opened else later[0]
        action = (
            f"Next deadline · {deadline_text(featured, human=True)}"
            if opened
            else f"Next opening · {human_date(featured['opensAt'])}"
        )
        cards[slug] = (
            f'<article class="landing-card"><h3><a href="./{slug}/">{name}</a></h3>'
            f"<p>{count} universities · {courses} programmes · "
            f"{len(opened)} of {len(rows)} windows open</p>"
            f'<p><a href="./{slug}/#round-{html.escape(featured["id"], quote=True)}">{action}</a>'
            f"<br>{html.escape(schools[featured['universityId']])} · {html.escape(featured['intake'])}"
            f"<br><small>{window_context(featured, categories)}</small></p></article>"
        )
        sections = []
        highlights = []
        for kind, label, items in (
            ("deadline", "Open now", opened),
            ("opening", "Opening later", later),
        ):
            if items:
                # Use the order of the list itself, including exclusive deadlines.
                highlights.append(highlight(items[0], kind))
                sections.append(
                    f'<section data-rounds="{kind}"><h2>{label} (<span>{len(items)}</span>)</h2>'
                    f'<ul class="month-deadlines">{"".join(entry(row, filterable=True) for row in items)}</ul></section>'
                )
        years = subject_entry_years(rows)
        heading = "TESOL" if slug == "tesol" else name
        publish(
            f"subjects/{slug}",
            name,
            f"{heading} Master's Application Deadlines{years}",
            trim_description(
                f"Compare verified {heading} master's deadlines{years.lower()} at {count} universities. "
                "Check each intake, round, applicant group and official source."
            ),
            f'<p class="subject-counts">As of {stamp} · <span>{courses} programmes · '
            f"{count} universities · {len(rows)} verified windows</span></p>"
            f'<p class="trust-note">Applicant groups use each university’s rules. '
            f'<a href="../../{guide}/">Check eligibility and local cutoff times</a>.</p>'
            + subject_preparation(slug)
            + subject_filters(rows, schools, categories)
            + f'<div class="subject-highlights">{"".join(highlights)}</div>'
            + "".join(sections)
            + f'<script defer src="../../subject-filters.js{cache_key}"></script>',
            rows,
        )

    # Preserve old bookmarks as coverage changes. Only active comparisons
    # appear in the directory, the sitemap and university cross-links.
    for slug in sorted(TOPICS.keys() - subjects.keys()):
        name = TOPICS[slug]
        publish(
            f"subjects/{slug}",
            name,
            f"{name} Master's Applications",
            f"Find {name} programmes and official sources in the application tracker.",
            "<p>Fewer than three universities have verified, unexpired windows "
            "for this subject. Applications may still be open.</p>"
            f'<p><a href="../../?q={quote(name)}#application-board">Search the tracker for {name}</a>'
            ' · <a href="../">Browse available comparisons</a></p>'
            + subject_preparation(slug),
            [],
            indexable=False,
        )

    publish(
        "subjects",
        "Subjects",
        "Master’s Application Deadlines by Subject",
        "Find verified master’s application windows by subject and compare open and upcoming "
        "rounds across universities, with applicant requirements and links to official sources.",
        f"<p>As of {stamp}, compare {len(all_rows)} verified application windows across "
        f"{len(subjects)} subjects and {len({r['universityId'] for r in all_rows})} universities.</p>"
        '<p class="trust-note">Each subject includes matching programme titles at three or more '
        "universities. Combined titles are listed separately. Estimates are excluded.</p>"
        + '<p><a href="../guides/">Compare entry requirements by subject</a>'
        + f' · <a href="../guides/{CHECKLIST.slug}/">Application checklist</a></p>'
        + subject_directory(cards, cache_key)
        + '<p>For other titles, <a href="../#application-board">search all programmes</a>.</p>',
        all_rows,
        indexable=bool(subjects),
    )
    examples = [
        row
        for row in all_rows
        if row["id"] in prerequisites and application_status(row, today) == "open"
    ]
    example = min(examples, key=_deadline_sort_key, default=None)
    body = render_deadline_guide()
    if example:
        body += (
            "<section><h2>Example of a submission requirement</h2>"
            f"<p>As of {stamp}, check what this round requires alongside the form.</p>"
            f'<ul class="month-deadlines">{entry(example)}</ul></section>'
        )
    publish(
        guide,
        "Application window guide",
        "What Is a Master’s Application Window?",
        "Learn how to check a master’s application deadline, match the intake and round "
        "to your applicant group, and confirm which documents and fees must arrive on time.",
        body,
        [example] if example else [],
    )
    return urls


def filter_seo_aggregate_records(
    applications: list[dict],
    predictions: list[dict],
    quarantined_record_ids: set[str],
) -> tuple[list[dict], list[dict]]:
    current = [
        item for item in applications if item["id"] not in quarantined_record_ids
    ]
    current_ids = {row["id"] for row in current}
    return (
        current,
        [item for item in predictions if item.get("basedOnRecordId") in current_ids],
    )


def seo_excluded_record_ids(
    published_audit: dict, applications: list[dict] | None = None
) -> set[str]:
    statuses = published_audit.get("recordTrustStatuses", {})
    ids = (
        statuses.keys() if applications is None else (row["id"] for row in applications)
    )
    return {key for key in ids if statuses.get(key) != "current"}


def trim_description(value: str, limit: int = 180) -> str:
    if len(value) <= limit:
        return value
    shortened = value[: limit - 1].rsplit(" ", 1)[0].rstrip(" ,.;:")
    return f"{shortened}…"


def university_cycle_year(
    records: list[dict], preferred: int, today: date
) -> int | None:
    """Use only intake years supported by this school's records."""
    active = [row for row in records if application_status(row, today) != "closed"]
    years = {
        year
        for row in active or records
        if (year := (row.get("intakeDetails") or {}).get("cycleYear"))
    }
    if preferred in years:
        return preferred
    return (min if active else max)(years, default=None)


def university_meta_description(
    school: str,
    official: list[dict],
    recurring: list[dict],
    estimated: list[dict],
    target_cycle_year: int | None,
    *,
    deadline_count: int = 0,
) -> str:
    if deadline_count:
        return trim_description(
            f"Check master's deadlines at {school}, including {deadline_count} "
            "with no confirmed opening date. Compare rounds, eligibility and official sources."
        )
    cycle = (
        f"including {target_cycle_year} intake dates"
        if target_cycle_year
        else "including intake dates"
    )
    return trim_description(
        f"Track {len(official)} verified, {len(recurring)} recurring-policy, and "
        f"{len(estimated)} estimated master's application windows for {school}, "
        f"{cycle}, deadlines, applicant groups, and official sources."
    )


def university_page_title(school: str, target_cycle_year: int | None) -> str:
    year = f" {target_cycle_year}" if target_cycle_year else ""
    title = f"{school} Master's Application Deadlines{year}"
    if len(f"{title} · GradWindow") <= 100:
        return title
    return f"{school} Master's Deadlines{year}"


def track_round_link(record_id: str) -> str:
    # Preserve the comparison and its filters. The tracker only opens the
    # details, so following a shared link never changes someone's favourites.
    # Keep the bound in sync with normalizeFavoriteKey in subscriptions/worker.js.
    if len(record_id) > 320:
        return ""
    return (
        f' · <a class="track-round" href="../../#round-{html.escape(record_id, quote=True)}" '
        'target="_blank" rel="noopener" title="Open this round in a new tab">'
        'Save or add to calendar <span aria-hidden="true">↗</span></a>'
    )


def render_university_product_actions(
    university_id: str,
    school: str,
    *,
    has_calendar: bool,
) -> str:
    escaped_id = html.escape(university_id, quote=True)
    escaped_school = html.escape(school)
    calendar_action = (
        '<a href="deadlines.ics" download>Add deadlines to calendar</a>'
        if has_calendar
        else (
            f'<a href="../../calendar.html?university={escaped_id}">'
            "View dates in calendar</a>"
        )
    )
    return (
        '<section class="product-actions" aria-label="GradWindow actions">'
        '<p class="product-actions-kicker">Continue in GradWindow</p>'
        f'<a class="primary-action" href="../../?university={escaped_id}#application-board">'
        f'View {escaped_school} in GradWindow <span aria-hidden="true">→</span></a>'
        '<div class="secondary-actions">'
        f"{calendar_action}"
        f'<a href="../../?university={escaped_id}&amp;action=save#application-board">Save university</a>'
        '<a href="../../#subscribe">Get sitewide opening alerts</a>'
        "</div></section>"
    )


def render_university_calendar(
    school: str,
    records: list[dict],
    program_names: dict[str, str],
    group_names: dict[str, str],
    *,
    prerequisites: dict[str, dict] | None = None,
) -> str:
    events = []
    for item in sorted(records, key=lambda value: (value["closesAt"], value["id"])):
        closes_at = date.fromisoformat(item["closesAt"])
        before = item.get("deadlineSemantics") == "before"
        # All-day iCalendar events end on the first excluded civil day.
        start_at = closes_at - timedelta(days=1) if before else closes_at
        end_at = start_at + timedelta(days=1)
        recurring = (
            bool(item.get("recurrence"))
            or item.get("dateBasis") == "official-recurring-policy"
        )
        scope = scope_name(item, program_names, group_names)
        provenance = " (recurring policy)" if recurring else ""
        if before and item.get("round"):
            scope = f"{scope} ({item['round']})"
        deadline_wording = (
            f"submit before {closes_at}" if before else "application deadline"
        )
        evidence_note = (
            "Official recurring day/month policy mapped to this cycle by GradWindow."
            if recurring
            else "Verified official application deadline."
        )
        if before:
            evidence_note += f" Submit before {closes_at}."
        if condition := (prerequisites or {}).get(item["id"]):
            evidence_note += (
                f"\nRequirement: {condition['text']}\n{condition['sourceUrl']}"
            )
        verified_at = record_lastmod(item) or item["closesAt"]
        events.extend(
            [
                "BEGIN:VEVENT",
                f"UID:{_ics_escape(item['id'])}-deadline@gradwindow.com",
                f"DTSTAMP:{verified_at.replace('-', '')}T000000Z",
                f"DTSTART;VALUE=DATE:{start_at.strftime('%Y%m%d')}",
                f"DTEND;VALUE=DATE:{end_at.strftime('%Y%m%d')}",
                f"SUMMARY:{_ics_escape(f'{school}: {scope} {deadline_wording}{provenance}')}",
                "DESCRIPTION:"
                + _ics_escape(
                    f"{evidence_note}\nApplication: {item['applicationUrl']}\n"
                    f"Official source: {item['sourceUrl']}"
                ),
                f"URL:{_ics_escape(item['applicationUrl'])}",
                "END:VEVENT",
            ]
        )
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//GradWindow//University Application Deadlines//EN",
        "CALSCALE:GREGORIAN",
        f"X-WR-CALNAME:{_ics_escape(f'{school} application deadlines')}",
        *events,
        "END:VCALENDAR",
    ]
    return "\r\n".join(lines) + "\r\n"


def _ics_escape(value: str) -> str:
    return (
        str(value)
        .replace("\\", "\\\\")
        .replace("\r\n", "\n")
        .replace("\r", "\n")
        .replace("\n", "\\n")
        .replace(",", "\\,")
        .replace(";", "\\;")
    )


def render_pending_scopes(names: set[str] | None) -> str:
    """Retain catalogue context without exposing disputed dates or evidence."""
    if not names:
        return ""
    labels = "".join(f"<li>{html.escape(name)}</li>" for name in sorted(names))
    return (
        '<p class="trust-note">Some application dates are under review and are '
        "excluded from this page and calendar. Check the university website before applying.</p>"
        "<details><summary>Programmes and routes with dates under review</summary>"
        f"<ul>{labels}</ul></details>"
    )


def render_university_summary(
    official: list[dict],
    recurring: list[dict],
    estimated: list[dict],
    monitor_item: dict,
    today: date,
    valid_intake_slugs: set[str],
    program_names: dict[str, str],
    group_names: dict[str, str],
    applicant_category_names: dict[str, str],
    prerequisites: dict[str, dict],
    *,
    deadlines: list[dict],
) -> str:
    all_records = [*official, *recurring, *estimated]
    if not all_records and not deadlines:
        checked_at = iso_date(monitor_item.get("checkedAt"))
        checked_note = (
            f" The official admissions route was last checked on {human_date(checked_at)}."
            if checked_at
            else ""
        )
        return (
            '<section class="record-summary"><h2>Application-window coverage</h2>'
            "<p>GradWindow has no verified, recurring-policy, or estimated application "
            f"windows for this university yet.{checked_note}</p>"
            "<p>Use the official links above to check the application route and dates for your intake.</p>"
            "</section>"
        )

    official_status_rows = [*official, *recurring]
    active = [
        item
        for item in official_status_rows
        if application_status(item, today) == "open"
    ]
    next_deadline = min(active, key=_deadline_sort_key, default=None)
    next_opening = min(
        (
            item
            for item in official_status_rows
            if date.fromisoformat(item["opensAt"]) > today
        ),
        key=lambda item: item["opensAt"],
        default=None,
    )
    if next_opening is None:
        next_opening = min(
            (item for item in estimated if date.fromisoformat(item["opensAt"]) > today),
            key=lambda item: item["opensAt"],
            default=None,
        )
    checked_at = latest_date(
        monitor_item.get("checkedAt"),
        records_lastmod(all_records),
        records_lastmod(deadlines),
    )
    intake_slugs = sorted(
        {
            slug
            for item in all_records
            if (slug := intake_slug(item)) in valid_intake_slugs
        }
    )
    intake_links = "".join(
        f'<a href="../../intake/{slug}/">{html.escape(intake_page_label(slug))}</a>'
        for slug in intake_slugs
    )

    def highlight(row: dict, event: str) -> str:
        status = (
            "recurring"
            if row in recurring
            else "predicted"
            if row in estimated
            else "official"
        )
        basis = {
            "official": "verified date",
            "recurring": "recurring policy, year mapped by GradWindow",
            "predicted": "unofficial estimate from the previous cycle",
        }[status]
        scope = html.escape(scope_name(row, program_names, group_names))
        value = (
            deadline_text(row, human=True)
            if event == "deadline"
            else human_date(row["opensAt"])
        )
        if event == "deadline":
            tied = sum(_deadline_sort_key(r) == _deadline_sort_key(row) for r in active)
        else:
            pool = estimated if status == "predicted" else official_status_rows
            tied = sum(r["opensAt"] == row["opensAt"] for r in pool)
        shared = f" · {tied} rounds share this date" if tied > 1 else ""
        condition = prerequisites.get(row["id"])
        evidence = window_evidence(row, status, condition)
        return (
            f'<li class="window-highlight">Next {event} ({basis}) · <strong>{html.escape(value)}</strong> '
            f'for <a href="#window-{html.escape(row["id"], quote=True)}">{scope}</a> · '
            f"{html.escape(row['intake'])} · {window_context(row, applicant_category_names)}{shared}"
            f"<br><small>{evidence}</small></li>"
        )

    facts = []
    if all_records:
        verified_now = sum(application_status(r, today) == "open" for r in official)
        estimated_now = sum(application_status(r, today) == "open" for r in estimated)
        facts.extend(
            [
                f"<li><strong>{len(all_records)}</strong> tracked windows · "
                f"{len(official)} verified · {len(recurring)} recurring · {len(estimated)} estimated</li>",
                f"<li>Date ranges including {human_date(today.isoformat())} · "
                f"<strong>{verified_now}</strong> verified · "
                f"<strong>{len(active) - verified_now}</strong> recurring · "
                f"<strong>{estimated_now}</strong> estimated</li>",
            ]
        )
        if estimated_now and not active:
            first = min(
                (r for r in estimated if application_status(r, today) == "open"),
                key=_deadline_sort_key,
            )
            facts.append(
                "<li>Only estimates include this date. "
                f'<a href="#window-{html.escape(first["id"], quote=True)}">'
                "Check the earliest estimate</a> against the university website.</li>"
            )
        elif estimated_now or len(active) > verified_now:
            facts.append(
                "<li>Confirm estimates and recurring dates with the university before applying.</li>"
            )
    if next_deadline:
        facts.append(highlight(next_deadline, "deadline"))
    elif (
        all_records
        and not deadlines
        and all(application_status(row, today) == "closed" for row in all_records)
    ):
        facts.append(
            "<li>These windows have closed. Check the university for the next cycle.</li>"
        )
    if next_opening:
        facts.append(highlight(next_opening, "opening"))
    if deadlines:
        row = deadlines[0]
        label = "deadline" if len(deadlines) == 1 else "deadlines"
        facts.append(
            f'<li class="window-highlight"><strong>{len(deadlines)}</strong> verified {label} '
            f"with no confirmed opening date. Check availability for "
            f'<a href="#window-{html.escape(row["id"], quote=True)}">'
            f"{html.escape(program_names[row['programmeId']])}</a> · "
            f"{reviewed_deadline_details(row, applicant_category_names)}"
            f"<br><small>{window_evidence(row, 'official')}</small></li>"
        )
    if checked_at:
        facts.append(f"<li>Last checked or verified on {human_date(checked_at)}.</li>")
    intake_html = (
        f'<p class="intake-links"><strong>Browse intakes:</strong> {intake_links}</p>'
        if intake_links
        else ""
    )
    return (
        '<section class="record-summary"><h2>Application-window summary</h2>'
        f"<ul>{''.join(facts)}</ul>{intake_html}</section>"
    )


def landing_focus(
    items: list[tuple[dict, str]],
    today: date,
) -> tuple[str, tuple[dict, str] | None]:
    """Prefer an open round, then the next opening. Never feature an estimate."""
    active = []
    forecasts = False
    for row, kind in items:
        status = application_status(row, today)
        if status == "closed":
            continue
        if kind == "predicted":
            forecasts = True
            continue
        order = (
            status != "open",
            row["opensAt"] if status != "open" else "",
            _deadline_sort_key(row),
            kind != "official",
            row["id"],
        )
        active.append((order, row, kind))
    if not active:
        return ("estimates" if forecasts else "past"), None
    _, row, kind = min(active, key=lambda entry: entry[0])
    return ("open" if application_status(row, today) == "open" else "later"), (
        row,
        kind,
    )


def landing_metadata(label: str, mode: str, state: str) -> tuple[str, str]:
    opening = mode == "opening"
    title = (
        f"Master's Applications Opening in {label}"
        if opening
        else f"{label} Master's Application Deadlines"
    )
    topic = f"openings in {label}" if opening else f"deadlines for {label}"
    if state == "past":
        return title + " (Archive)", (
            f"All listed windows for master's {topic} have closed. "
            "Review previous rounds by university and check the official sources for new dates."
        )
    if state == "estimates":
        return title + " (Estimates only)", (
            f"Only unofficial estimates remain for master's {topic}. "
            "Compare prior cycle references by university and confirm new dates before applying."
        )
    return title, (
        f"Compare master's application {topic} by university. "
        "Check opening and closing dates, eligible applicants, rounds and official sources."
    )


def landing_navigation(key: str, mode: str, states: dict[str, str]) -> str:
    if states[key] not in {"past", "estimates"}:
        return ""
    notice = (
        "All listed windows have closed."
        if states[key] == "past"
        else "Only unofficial estimates remain. Confirm dates with the university."
    )
    candidates = [
        k
        for k, state in states.items()
        if state in {"open", "later"}
        and (mode == "opening" or k.split("-")[1] == key.split("-")[1])
    ]
    if candidates:
        target = min((k for k in candidates if k > key), default=max(candidates))
        label = (
            f"Applications opening in {month_label(target)}"
            if mode == "opening"
            else f"{intake_page_label(target)} intake"
        )
        notice += f' <a href="../{target}/">{label}</a>'
    return f"<p><strong>{notice}</strong></p>"


def render_landing_summary(
    items: list[tuple[dict, str]],
    schools: dict[str, dict],
    mode: str,
    today: date,
    program_names: dict[str, str],
    group_names: dict[str, str],
    applicant_categories: dict[str, str],
    prerequisites: dict[str, dict],
    asset_version: str | None = None,
) -> str:
    labels = {
        "official": ("verified window", "Official source"),
        "recurring": ("recurring-policy window", "Official policy source"),
        "predicted": (
            "unofficial calendar-shift reference",
            "Source used for estimate",
        ),
    }
    grouped: dict[str, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
    for item, data_status in items:
        grouped[item["universityId"]][data_status].append(item)

    def render_range(rows: list[dict], status: str) -> str:
        label, source_label = labels[status]
        if len(rows) != 1:
            label += "s"
        opening_start = min(item["opensAt"] for item in rows)
        opening_end = max(item["opensAt"] for item in rows)
        if opening_start == opening_end:
            openings = f"Opening date · {human_date(opening_start)}"
        else:
            openings = f"Opening dates · {human_date(opening_start)} to {human_date(opening_end)}"

        # A deadline before a given day precedes an inclusive deadline on it.
        first = min(rows, key=_deadline_sort_key)
        last = max(rows, key=_deadline_sort_key)
        earliest = deadline_text(first, human=True)
        latest = deadline_text(last, human=True)
        deadlines = (
            f"Deadline · {earliest}"
            if earliest == latest
            else f"Earliest deadline · {earliest}<br>Latest deadline · {latest}"
        )
        dates = (
            f"{openings}<br>{deadlines}"
            if mode == "opening"
            else f"{deadlines}<br>{openings}"
        )
        intake_labels = sorted({item["intake"] for item in rows})
        visible_intakes = ", ".join(intake_labels[:4])
        if len(intake_labels) > 4:
            visible_intakes += f", and {len(intake_labels) - 4} more"
        source = first["sourceUrl"]
        if any(item["sourceUrl"] != source for item in rows):
            source_label += " (example)"
        return (
            f"<p><strong>{len(rows)} {label}</strong><br>{dates}<br>"
            f"Intake · {html.escape(visible_intakes)}<br>"
            f'<a href="{html.escape(source, quote=True)}">{source_label}</a></p>'
        )

    def example(row: dict, kind: str) -> str:
        target = html.escape(
            f"../../university/{row['universityId']}/#window-{row['id']}", quote=True
        )
        scope = html.escape(scope_name(row, program_names, group_names))
        evidence = window_evidence(row, kind, prerequisites.get(row["id"]))
        if row["applicationUrl"] != row["sourceUrl"]:
            evidence += f' · <a href="{html.escape(row["applicationUrl"], quote=True)}">Application page</a>'
        if kind == "recurring":
            evidence = "Recurring policy, year mapped by GradWindow · " + evidence
        verb = "Opened" if row["opensAt"] <= today.isoformat() else "Opens"
        opening = f"{verb} {human_date(row['opensAt'])}"
        deadline = f"Deadline · {deadline_text(row, human=True)}"
        dates = (
            (opening, deadline)
            if mode == "opening" or row["opensAt"] > today.isoformat()
            else (deadline, opening)
        )
        return (
            f'<div class="season-example"><strong>{dates[0]}</strong> · {dates[1]}'
            f'<br><a href="{target}">{scope}</a> · {html.escape(row["intake"])}'
            f"<br>{window_context(row, applicant_categories)}"
            f"<br><small>{evidence}</small></div>"
        )

    headings = {
        "open": "Open now",
        "later": "Opening later",
        "estimates": "Only estimates remain",
        "past": "Past dates",
    }
    groups = defaultdict(list)
    for university_id, records in sorted(
        grouped.items(), key=lambda pair: schools[pair[0]]["school"]
    ):
        university = schools[university_id]
        rows = [(row, kind) for kind, entries in records.items() for row in entries]
        state, focus = landing_focus(rows, today)
        ranges = "".join(
            render_range(records[status], status)
            for status in labels
            if status in records
        )
        content = ranges
        if focus:
            content = example(*focus)
            if len(rows) > 1:
                content += (
                    f"<details><summary>Date ranges for all {len(rows):,} windows</summary>"
                    f"{ranges}</details>"
                )
        alternate = html.escape(university.get("schoolZh") or "", quote=True)
        groups[state].append(
            f'<article class="landing-card" data-alternate="{alternate}">'
            f'<h3><a href="../../university/{university_id}/">'
            f"{html.escape(university['school'])}</a></h3>"
            f'<small class="school-country">{html.escape(university["country"])}</small>'
            f"{content}</article>"
        )

    sections = []
    links = []
    for state, heading in headings.items():
        cards = groups[state]
        if not cards:
            continue
        links.append(f'<a href="#area-{state}">{heading}</a>')
        sections.append(
            f'<section id="area-{state}" data-season="{state}" aria-labelledby="heading-{state}">'
            f'<div class="area-heading"><h2 id="heading-{state}">{heading}</h2>'
            '<a href="#area-schools">Back to top</a></div>'
            f'<div class="landing-grid">{"".join(cards)}</div></section>'
        )
    windows = "window" if len(items) == 1 else "windows"
    noun = "university" if len(grouped) == 1 else "universities"
    version = f"?v={asset_version}" if asset_version else ""
    note = ""
    if groups["open"] or groups["later"]:
        note = (
            " Each school shows its nearest deadline for an open round or its next opening, "
            "where available."
        )
    return (
        f"<p>{len(items):,} application {windows} across {len(grouped)} {noun} "
        f"as of {human_date(today.isoformat())}.{note}</p>"
        '<p class="trust-note">Verified dates come from official university pages. '
        "GradWindow maps recurring policies to a cycle year. Estimates are unofficial.</p>"
        '<div id="area-schools">'
        '<form class="subject-search season-search" role="search" hidden>'
        '<label for="find-school">Find a university or country</label>'
        '<input type="search" id="find-school" autocomplete="off">'
        '<button type="reset">Clear</button><output aria-live="polite"></output></form>'
        '<nav class="subject-areas" aria-label="Browse by availability">'
        + "".join(links)
        + "</nav></div>"
        + "".join(sections)
        + f'<script type="module" src="../../subject-directory.js{version}"></script>'
    )


def scope_name(
    item: dict,
    program_names: dict[str, str],
    group_names: dict[str, str],
) -> str:
    if item["scopeType"] == "programme":
        return program_names.get(item["scopeId"], item["scopeId"])
    if item["scopeType"] == "programme-group":
        return group_names.get(item["scopeId"], item["scopeId"])
    return "Institution-level window"


def applicant_text(item: dict, category_names: dict[str, str]) -> str:
    applicants = ", ".join(
        category_names.get(key, key) for key in item["applicantCategories"]
    )
    if not applicants.startswith("Applicants "):
        applicants = f"Applicants: {applicants}"
    return html.escape(applicants)


def window_context(item: dict, category_names: dict[str, str]) -> str:
    return (
        f"Round: {html.escape(item['round'])} · {applicant_text(item, category_names)}"
    )


def window_evidence(item: dict, status: str, condition: dict | None = None) -> str:
    label, checked = {
        "official": ("Official source", "Verified"),
        "recurring": ("Official policy source", "Policy checked"),
        "predicted": ("Source used for estimate", "Prior cycle verified"),
    }[status]
    link = f'<a href="{html.escape(item["sourceUrl"], quote=True)}">{label}</a>'
    if stamp := record_lastmod(item):
        link += f' · {checked} <time datetime="{stamp}">{human_date(stamp)}</time>'
    if condition:
        note = html.escape(condition["text"])
        if condition["sourceUrl"] != item["sourceUrl"]:
            note += f' <a href="{html.escape(condition["sourceUrl"], quote=True)}">Requirement source</a>'
        link = f"Requirement: {note}<br>{link}"
    return link


def reviewed_deadline_details(item: dict, category_names: dict[str, str]) -> str:
    date_label = human_date(item["closesAt"])
    prefix = "Before" if item.get("deadlineSemantics") == "before" else "Due"
    time = f'<time datetime="{item["closesAt"]}">{date_label}</time>'
    if cutoff := item.get("cutoffTime"):
        time += f" at {html.escape(cutoff[:5])} UTC{html.escape(cutoff[5:])}"
    restriction = item.get("restriction")
    context = [html.escape(item["intake"]), html.escape(item["round"])]
    if not restriction or "all" not in item["applicantCategories"]:
        context.append(applicant_text(item, category_names))
    if restriction:
        link = html.escape(restriction["sourceUrl"], quote=True)
        context.append(f'<a href="{link}">{html.escape(restriction["en"])}</a>')
    return f"<b>{prefix} {time}</b> · " + " · ".join(context)


def render_school_deadlines(
    deadlines: list[dict],
    program_names: dict[str, str],
    category_names: dict[str, str],
    programme_links: dict[str, str | None],
) -> str:
    if not deadlines:
        return ""
    groups: dict[str, list[str]] = defaultdict(list)
    for item in deadlines:
        pid = item["programmeId"]
        url = item.get("applicationUrl") or programme_links.get(pid)
        evidence = window_evidence(item, "official")
        if url and url != item["sourceUrl"]:
            evidence = f'<a href="{html.escape(url, quote=True)}">Application page</a> · {evidence}'
        groups[pid].append(
            f'<li id="window-{html.escape(item["id"], quote=True)}" data-status="unknown">'
            f"{reviewed_deadline_details(item, category_names)}"
            f"<br><small>Opening date unconfirmed · {evidence}</small></li>"
        )
    large = len(groups) >= 50
    rows = []
    for pid, rounds in groups.items():
        size = (
            f' style="--round-count:{len(rounds)}"' if large and len(rounds) > 1 else ""
        )
        rows.append(
            f"<li{size}><strong>{html.escape(program_names[pid])}</strong>"
            f'<ul class="window-rounds">{"".join(rounds)}</ul></li>'
        )
    layout = " data-long-list" if large else ""
    return (
        f'<section id="reviewed-deadlines" data-windows="deadline-only"{layout}>'
        "<h2>Verified deadlines · opening date unconfirmed</h2>"
        "<p>Check the official source to see if you can apply. "
        "Some programmes close early. These dates are excluded from the calendar.</p>"
        f"<ul>{''.join(rows)}</ul></section>"
    )


def university_window_finder(
    asset_version: str | None, sources: set[str], today: date
) -> str:
    version = f"?v={asset_version}" if asset_version else ""
    options = "".join(
        f'<option value="{key}">{label}</option>'
        for key, label in (
            ("official", "Verified windows"),
            ("deadline-only", "Deadline only"),
            ("recurring", "Recurring policy"),
            ("predicted", "Estimates"),
        )
        if key in sources
    )
    unknown = (
        '<option value="unknown">Start unknown</option>'
        if "deadline-only" in sources
        else ""
    )
    single = " hidden" if len(sources) == 1 else ""
    partial_only = " hidden" if sources == {"deadline-only"} else ""
    day = f"{MONTH_NAMES[today.month - 1][:3]} {today.day}"
    return (
        '<form class="window-finder" role="search" hidden>'
        '<label for="find-window">Find a programme or route</label>'
        '<input id="find-window" type="search" autocomplete="off">'
        f'<label for="filter-window-status"{partial_only}>Date range</label>'
        f'<select id="filter-window-status" name="status"{partial_only}>'
        '<option value="">All dates</option>'
        f'<option value="open">Includes {day}</option>'
        '<option value="future">Starts later</option>'
        f'<option value="closed">Ended</option>{unknown}</select>'
        f'<label for="filter-window-source"{single}>Source</label>'
        f'<select id="filter-window-source" name="source"{single}>'
        f'<option value="">All sources</option>{options}</select>'
        '<button type="reset">Clear</button>'
        '<output aria-live="polite"></output></form>'
        f'<script type="module" src="../../university-windows.js{version}"></script>'
    )


def render_window_list(
    items: list[dict],
    heading: str,
    program_names: dict[str, str],
    group_names: dict[str, str],
    applicant_category_names: dict[str, str],
    valid_intake_slugs: set[str],
    predicted: bool = False,
    recurring: bool = False,
    *,
    prerequisites: dict[str, dict] | None = None,
    today: date | None = None,
    round_topics: dict[str, tuple[str, int]] | None = None,
) -> str:
    if not items:
        return ""
    status = "predicted" if predicted else "recurring" if recurring else "official"
    note = {
        "predicted": "<br><small>Shifted by one calendar year; not an official published date.</small>",
        "recurring": "<br><small>Official recurring day/month policy; the cycle year is mapped by GradWindow.</small>",
        "official": "",
    }[status]
    # Multiple rounds often repeat very long application URLs. Group only
    # identical evidence and eligibility within this source type. Every round
    # retains its own date, wording and linkable fragment.
    groups: dict[tuple, list[dict]] = defaultdict(list)
    requirements = prerequisites or {}
    as_of = today or date.today()
    # Keep each evidence group intact while placing current rounds first.
    # Upcoming and more distant openings share one filter.
    timing = {
        row["id"]: application_status(row, as_of).replace("upcoming", "future")
        for row in items
    }
    labels = {"open": "Open now", "future": "Opening later", "closed": "Closed"}
    if predicted:
        labels = {
            "open": "Unofficial estimate · Check if open",
            "future": "Unofficial estimate · Future dates",
            "closed": "Unofficial estimate · Past dates",
        }
    elif recurring:
        labels = {key: f"Recurring policy · {label}" for key, label in labels.items()}
    order = {key: i for i, key in enumerate(labels)}
    for row in sorted(
        items, key=lambda r: (order[timing[r["id"]]], _deadline_sort_key(r))
    ):
        condition = requirements.get(row["id"], {})
        key = (
            row["scopeType"],
            row["scopeId"],
            row["intake"],
            intake_slug(row),
            tuple(row["applicantCategories"]),
            row["applicationUrl"],
            row["sourceUrl"],
            record_lastmod(row),
            condition.get("text"),
            condition.get("sourceUrl"),
        )
        groups[key].append(row)

    def round_actions(row: dict) -> str:
        if status != "official" or timing[row["id"]] == "closed":
            return ""
        track = track_round_link(row["id"])
        topic = (round_topics or {}).get(row["id"])
        if not topic:
            return track
        slug, count = topic
        anchor = html.escape(row["id"], quote=True)
        return (
            f' · <a class="compare-round" href="../../subjects/{slug}/#round-{anchor}">'
            f"Compare {html.escape(TOPICS[slug])} at {count} universities</a>{track}"
        )

    large = len(groups) >= 50
    rows = []
    for group in groups.values():
        item = group[0]
        intake = html.escape(item["intake"])
        if (slug := intake_slug(item)) in valid_intake_slugs:
            intake = f'<a href="../../intake/{slug}/">{intake}</a>'
        evidence = window_evidence(item, status, requirements.get(item["id"]))
        applicants = applicant_text(item, applicant_category_names)
        rounds = "".join(
            f'<li id="window-{html.escape(row["id"], quote=True)}" data-status="{timing[row["id"]]}">'
            f"<span>{labels[timing[row['id']]]}</span> · "
            f'<a href="../../deadline/{html.escape(row["closesAt"][:7])}/">'
            f"{html.escape(row['opensAt'])} to {html.escape(deadline_text(row))}</a>"
            f" · Round: {html.escape(row['round'])}{round_actions(row)}</li>"
            for row in group
        )
        size = (
            f' style="--round-count:{len(group)}"' if large and len(group) > 1 else ""
        )
        rows.append(
            f"<li{size}><strong>{html.escape(scope_name(item, program_names, group_names))}</strong> "
            f"· {intake} · {applicants}{note}"
            f'<ul class="window-rounds">{rounds}</ul>'
            f'<a href="{html.escape(item["applicationUrl"], quote=True)}">Application page</a> · '
            f"{evidence}</li>"
        )
    layout = " data-long-list" if large else ""
    return (
        f'<section data-windows="{status}"{layout}><h2>{html.escape(heading)}</h2>'
        f"<ul>{''.join(rows)}</ul></section>"
    )


def render_static_page(
    title: str,
    description: str,
    body: str,
    canonical: str,
    breadcrumbs: list[tuple[str, str]],
    *,
    indexable: bool = True,
    page_type: str = "CollectionPage",
    about: dict[str, str] | None = None,
    date_modified: str | None = None,
    asset_root: str = "../../",
    asset_version: str | None = None,
) -> str:
    escaped_title = html.escape(title)
    cache_key = f"?v={asset_version}" if asset_version else ""
    escaped_description = html.escape(description, quote=True)
    escaped_canonical = html.escape(canonical, quote=True)
    public_site_url = canonical.split("/", 3)[:3]
    public_site_url = "/".join(public_site_url)
    social_image = f"{public_site_url}/og-image-multiranking.png"
    breadcrumb_schema = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {
                "@type": "ListItem",
                "position": position,
                "name": name,
                "item": url,
            }
            for position, (name, url) in enumerate(breadcrumbs, start=1)
        ],
    }
    web_page_schema = {
        "@context": "https://schema.org",
        "@type": page_type,
        "name": title,
        "description": description,
        "url": canonical,
        "isPartOf": {
            "@type": "WebSite",
            "name": "GradWindow",
            "url": f"{public_site_url}/",
        },
    }
    if about:
        web_page_schema["about"] = about
    if date_modified:
        web_page_schema["dateModified"] = date_modified
    structured_data = json.dumps(
        [web_page_schema, breadcrumb_schema],
        ensure_ascii=False,
    ).replace("</", "<\\/")
    breadcrumb_links = '<span aria-hidden="true">/</span>'.join(
        f'<span aria-current="page">{html.escape(name)}</span>'
        if url == canonical
        else f'<a href="{html.escape(url, quote=True)}">{html.escape(name)}</a>'
        for name, url in breadcrumbs
    )
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{escaped_title} · GradWindow</title>
  <meta name="description" content="{escaped_description}">
  <meta name="robots" content="{"index, follow, max-image-preview:large" if indexable else "noindex, follow"}">
  <link rel="canonical" href="{escaped_canonical}">
  <link rel="icon" href="{asset_root}favicon.svg" type="image/svg+xml">
  <link rel="stylesheet" href="{asset_root}styles.css{cache_key}">
  <meta property="og:title" content="{escaped_title} · GradWindow">
  <meta property="og:description" content="{escaped_description}">
  <meta property="og:type" content="website">
  <meta property="og:site_name" content="GradWindow">
  <meta property="og:url" content="{escaped_canonical}">
  <meta property="og:image" content="{social_image}">
  <meta property="og:image:width" content="1731">
  <meta property="og:image:height" content="909">
  <meta property="og:image:alt" content="GradWindow master's application deadline tracker">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:title" content="{escaped_title} · GradWindow">
  <meta name="twitter:description" content="{escaped_description}">
  <meta name="twitter:image" content="{social_image}">
  <script type="application/ld+json">{structured_data}</script>
  <script>
    try {{
      const theme = localStorage.getItem("gradwindow:theme");
      if (theme === "dark" || (!theme && matchMedia("(prefers-color-scheme: dark)").matches)) {{
        document.documentElement.dataset.theme = "dark";
      }}
    }} catch {{}}
  </script>
</head>
<body><div class="page-shell static-page">
<header class="static-header">
  <a class="brand" href="{asset_root}" aria-label="GradWindow home">
    <span class="brand-mark" aria-hidden="true"></span><span>GradWindow</span>
  </a>
  <nav class="header-links" aria-label="Main navigation">
    <a href="{asset_root}#application-board">Tracker</a>
    <a href="{asset_root}calendar.html">Calendar</a>
    <a href="{asset_root}#subscribe">Alerts</a>
  </nav>
</header><main>
  <nav class="breadcrumbs" aria-label="Breadcrumb">{breadcrumb_links}</nav>
  <h1>{escaped_title}</h1>{body}
  <nav class="site-links" aria-label="GradWindow pages">
    <a href="{asset_root}">Application tracker</a>
    <a href="{asset_root}calendar.html">Application calendar</a>
    <a href="{asset_root}subjects/">Deadlines by subject</a>
    <a href="{asset_root}guides/">Application guides</a>
    <a href="{asset_root}guides/masters-application-deadlines/">Application window guide</a>
    <a href="{asset_root}guides/{CHECKLIST.slug}/">Application checklist</a>
    <a href="{asset_root}sources.html">Sources and coverage</a>
  </nav>
</main></div>{analytics_script()}</body>
</html>
"""


def render_sitemap(urls: list[str | tuple[str, str | None]]) -> str:
    entries = ""
    for entry in urls:
        url, lastmod = entry if isinstance(entry, tuple) else (entry, None)
        lastmod_xml = f"<lastmod>{html.escape(lastmod)}</lastmod>" if lastmod else ""
        entries += f"  <url><loc>{html.escape(url)}</loc>{lastmod_xml}</url>\n"
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"{entries}</urlset>\n"
    )


def render_sources_page(
    public_site_url: str,
    excluded_ids: set[str] | None = None,
    *,
    today: date | None = None,
) -> str:
    today = today or date.today()
    universities = read_json(UNIVERSITIES_PATH)["universities"]
    applications, predictions = filter_seo_aggregate_records(
        read_json(APPLICATIONS_PATH)["applications"],
        read_json(PREDICTIONS_PATH)["predictions"],
        excluded_ids or set(),
    )
    recurring_windows = read_json(RECURRING_WINDOWS_PATH)["recurringWindows"]
    monitor = read_json(MONITOR_STATE_PATH, {"universities": {}})
    monitor_entries = monitor.get("universities", {})
    countries = sorted(
        {
            university["country"]
            for university in universities
            if university.get("qsPosition") is not None
        }
    )
    all_window_records = [*applications, *predictions, *recurring_windows]
    deadline_months = sorted({item["closesAt"][:7] for item in all_window_records})
    sourced_months = {
        item["closesAt"][:7] for item in [*applications, *recurring_windows]
    }
    remaining_months = {
        item["closesAt"][:7]
        for item in all_window_records
        if application_status(item, today) != "closed"
    }
    opening_counts = Counter(item["opensAt"][:7] for item in all_window_records)
    opening_months = sorted(
        month
        for month, count in opening_counts.items()
        if count >= MIN_SEARCH_LANDING_RECORDS
    )
    intake_counts = Counter(
        slug for item in all_window_records if (slug := intake_slug(item)) is not None
    )
    intake_slugs = sorted(
        slug
        for slug, count in intake_counts.items()
        if count >= MIN_SEARCH_LANDING_RECORDS
    )
    country_links = "".join(
        f'<li><a href="country/{slugify(country)}/">'
        f"QS Top 200 universities in {html.escape(country)}</a></li>"
        for country in countries
    )
    deadline_links = "".join(
        f'<li><a href="deadline/{month}/">'
        f"{deadline_month_title(month, archived=month not in remaining_months, estimates_only=month not in sourced_months)}</a></li>"
        for month in deadline_months
    )
    opening_links = "".join(
        f'<li><a href="opening/{month}/">Master\'s applications opening in '
        f"{html.escape(month_label(month))}</a></li>"
        for month in opening_months
    )
    intake_links = "".join(
        f'<li><a href="intake/{slug}/">{html.escape(intake_page_label(slug))} '
        "master's application deadlines</a></li>"
        for slug in intake_slugs
    )
    rows = []
    for university in sorted(
        universities,
        key=lambda item: (
            item.get("qsPosition") is None,
            item.get("qsPosition") or 10_000,
            item["school"],
        ),
    ):
        monitor_item = monitor_entries.get(university["id"], {})
        admissions_url = university.get("admissionsUrl")
        admissions = (
            f'<a href="{html.escape(admissions_url, quote=True)}">'
            f"{_admissions_label(university)}</a>"
            if admissions_url
            else "Not located"
        )
        rows.append(
            "<tr>"
            f'<td data-label="QS">{html.escape(university.get("rankDisplay") or "—")}</td>'
            f'<td><a href="university/{university["id"]}/">'
            f"{html.escape(university['school'])}</a>"
            f'<br><a class="official-link" href="{html.escape(university["homepageUrl"], quote=True)}">'
            "Official university website</a></td>"
            f'<td data-label="Country/region">{html.escape(university["country"])}</td>'
            f'<td data-label="Entry status">{html.escape(university["admissionsDiscovery"])}</td>'
            f'<td data-label="Application page">{admissions}</td>'
            f'<td data-label="Monitoring">{html.escape(monitor_item.get("status", "not-checked"))}</td>'
            "</tr>"
        )
    title = "Sources and coverage"
    description = (
        "Find official university websites and admissions pages in GradWindow’s "
        "shared directory for master’s and undergraduate applications. Review source monitoring status."
    )
    canonical = f"{public_site_url}/sources.html"
    body = f"""
    <p>GradWindow lists {len(universities)} institutions across its master’s and undergraduate directories. Follow each university’s official links to check admissions requirements and dates.</p>
    <p>The QS column shows ranks for the QS Top 200 selection. An entry in the directory does not guarantee a verified application window.</p>
    <section class="browse-grid" aria-label="Browse application deadline pages">
      <details>
        <summary><h2>Browse by country or region</h2></summary>
        <ul class="browse-list">{country_links}</ul>
      </details>
      <details>
        <summary><h2>Browse by deadline month</h2></summary>
        <ul class="browse-list">{deadline_links}</ul>
      </details>
      <details>
        <summary><h2>Browse by opening month</h2></summary>
        <ul class="browse-list">{opening_links}</ul>
      </details>
      <details>
        <summary><h2>Browse by intake</h2></summary>
        <ul class="browse-list">{intake_links}</ul>
      </details>
    </section>
    <h2 id="directory-heading">University directory and official sources</h2>
    <table class="source-directory" aria-labelledby="directory-heading">
      <thead><tr><th scope="col">QS</th><th scope="col">University</th><th scope="col">Country/region</th><th scope="col">Entry status</th><th scope="col">Application page</th><th scope="col">Monitoring</th></tr></thead>
      <tbody>{"".join(rows)}</tbody>
    </table>
"""
    return render_static_page(
        title,
        description,
        body,
        canonical,
        [("GradWindow", f"{public_site_url}/"), (title, canonical)],
        asset_root="./",
    )
