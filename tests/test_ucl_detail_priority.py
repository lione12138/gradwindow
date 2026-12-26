"""Published UCL pages share a bounded queue with unvisited courses."""

from dataclasses import asdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from gradwindow.http_client import FetchFailure
from gradwindow.io import write_json
from gradwindow.programme_adapters import ucl
from gradwindow.programme_adapters.base import DiscoveredCatalog, DiscoveredProgramme
from gradwindow.programme_adapters.ucl_detail import _select_due, monitor_details
from gradwindow.window_reviews import observation_fingerprint

HTML = (
    Path(__file__).parent / "fixtures" / "ucl" / "advanced-materials-science-msc.html"
).read_text(encoding="utf-8")


def course(slug="advanced-materials-science-msc"):
    url = f"{ucl.CATALOG_URL}/{slug}"
    return DiscoveredProgramme(
        id="ucl-" + slug,
        name="Advanced Materials Science MSc",
        degree_type="MSc",
        faculty="Science",
        department="",
        source_url=url,
        application_url=url + "#apply",
        windows=[],
        deadline_text="",
        parse_status="catalogue-only",
        available_intakes=["September 2027"],
    )


@pytest.fixture
def published(tmp_path, monkeypatch):
    monkeypatch.setattr(ucl, "APPLICATIONS_PATH", tmp_path / "applications.json")
    monkeypatch.setattr(ucl, "OPS_DIR", tmp_path)
    p = course()
    catalog = DiscoveredCatalog(None, [p])
    monitor_details(catalog, lambda _: HTML, {}, budget=1)
    state = {
        "programmes": {p.id: {"name": p.name, "availableIntakes": p.available_intakes}},
        "adapterState": {
            "catalogueCheckpoint": {"catalogue": {"programmes": [asdict(course())]}},
            "detailMonitor": catalog.adapter_state["detailMonitor"],
        },
    }
    records = [
        {
            "id": f"{p.id}-{i}",
            "universityId": ucl.UNIVERSITY_ID,
            "scopeType": "programme",
            "scopeId": p.id,
            "sourceUrl": p.source_url,
            "applicationUrl": p.application_url,
            "round": w.round,
            "intake": w.intake,
            "applicantCategories": w.applicant_categories,
            "opensAt": w.opens_at,
            "closesAt": w.closes_at,
        }
        for i, w in enumerate(p.windows)
    ]
    assert len(records) == 2
    write_json(ucl.APPLICATIONS_PATH, {"applications": records})
    return state, records


@pytest.mark.parametrize(
    "detail_age, review_age, expected",
    [
        (6, 22, None),
        (7, None, date(2026, 12, 19)),
        (20, 22, date(2026, 12, 6)),
        (35, 6, None),
        (35, 7, date(2026, 12, 19)),
        (35, 22, date(2026, 12, 4)),
        (35, 30, date.min),
    ],
)
def test_most_recent_scoped_evidence_per_cohort(
    published, detail_age, review_age, expected
):
    state, records = published
    today = date(2026, 12, 26)
    p = course()
    entry = state["adapterState"]["detailMonitor"][p.source_url]

    def stamp(age):
        return f"{today - timedelta(days=age)}T12:00:00+00:00"

    entry.update(attemptedAt=stamp(detail_age), checkedAt=stamp(detail_age))
    if review_age is not None:
        check = {
            "universityId": ucl.UNIVERSITY_ID,
            "programmeId": p.id,
            "sourceUrl": p.source_url,
            "title": p.name,
            "intake": p.available_intakes[0],
            "method": "official-course-panel",
            "reviewedBy": "test",
            "checkedAt": stamp(review_age),
            "periods": {
                r["applicantCategories"][0]: [r["opensAt"], r["closesAt"]]
                for r in records
            },
            "observations": {r["id"]: observation_fingerprint(r) for r in records},
        }
        write_json(ucl.OPS_DIR / "window-source-checks.json", {"checks": [check]})
    expected_priority = {p.source_url: expected} if expected else {}
    assert ucl._recheck_priority(state, today) == expected_priority
    monitor = state["adapterState"]["detailMonitor"]
    monitor[p.source_url] = {
        "programmeId": p.id,
        "intakes": p.available_intakes,
        "status": "fetch-failed",
        "httpStatus": 403,
        "lastExact": entry,
        "attemptedAt": stamp(0),
    }
    assert ucl._recheck_priority(state, today) == expected_priority
    monitor[p.source_url] = entry
    # A matching observation for the other applicant category is insufficient.
    records[1]["closesAt"] = "2027-06-10"
    write_json(ucl.APPLICATIONS_PATH, {"applications": records})
    assert ucl._recheck_priority(state, today) == {p.source_url: date.min}


def test_prepared_adapter_prioritises_expired_page_over_unvisited(
    published, monkeypatch
):
    state, records = published
    p = course("anthropology-mres")
    today = datetime.now(timezone.utc).date()
    row = dict(
        records[0], scopeId=p.id, sourceUrl=p.source_url, closesAt=today.isoformat()
    )
    rows = [
        row,
        dict(row, universityId="other", sourceUrl=course("a").source_url),
        dict(row, closesAt="2020-01-01", sourceUrl=course("b").source_url),
    ]
    write_json(ucl.APPLICATIONS_PATH, {"applications": rows})
    state["windowBaseline"] = {p.id: dict(row, checkedAt=today.isoformat())}
    state["adapterState"]["detailMonitor"][p.source_url] = {
        "programmeId": p.id,
        "intakes": p.available_intakes,
        "attemptedAt": "2026-11-21T13:31:12+00:00",
        "status": "exact-windows",
        "checkedAt": "2026-11-21T13:31:12+00:00",
    }
    adapter = ucl.UCLAdapter(detail_refresh_budget=1)
    adapter.prepare_discovery(state)
    assert adapter.detail_priority == {p.source_url: date.min}
    catalog = DiscoveredCatalog(
        None, [course("a"), p], diagnostics={"catalogueVersion": "current-course-feed"}
    )
    monkeypatch.setattr(adapter, "_discover_directory", lambda _: catalog)
    calls = []
    adapter.parse_catalog_from_fetcher(lambda url: calls.append(url) or "")
    assert calls == [p.source_url]
    assert not p.windows


def test_reserved_budget_backoff_and_explicit_ids():
    courses = [course(s) for s in "abcdef"]
    catalog = DiscoveredCatalog(None, courses)
    urls = [p.source_url for p in courses]
    priority = {urls[i]: date(2026, 12, 6 - i) for i in range(3, 6)}
    calls = []

    def run(budget, queue=None, ids=None):
        calls.clear()
        monitor_details(
            catalog,
            lambda url: calls.append(url) or HTML,
            {},
            budget=budget,
            priority=priority,
            queue_state=queue,
            programme_ids=ids,
        )
        return catalog.adapter_state["detailQueue"]

    queue = run(3)
    assert calls == [urls[5], urls[0], urls[1]]
    run(1, queue)
    assert calls == [urls[4]]
    run(1, queue, {courses[2].id})
    assert calls == [urls[2]]
    run(1, queue, {courses[5].id})
    assert not calls
    run(0)
    assert not calls
    run(6)
    assert sorted(calls) == urls


def test_same_day_batch_can_rotate_before_expiry_with_weekly_small_budgets():
    reviewed = date(2026, 12, 26)
    last_check = {f"published-{i}": reviewed for i in range(137)}
    ordinary = [f"unvisited-{i}" for i in range(415)]
    for day in range(30):
        today = reviewed + timedelta(days=day)
        priority = {
            url: checked
            for url, checked in last_check.items()
            if today - checked >= ucl._RECHECK_AFTER
        }
        budget = 5 if day % 7 == 0 else 24
        due = _select_due(ordinary + list(last_check), budget, priority)
        assert len(due) == budget
        assert sum(url in ordinary for url in due) >= (3 if budget == 5 else 16)
        for url in due:
            if url in last_check:
                last_check[url] = today
    assert min(last_check.values()) > reviewed


@pytest.mark.parametrize("interrupt", [None, 404, 429, "parse"])
def test_original_evidence_only_survives_consecutive_403s(interrupt):
    p = course()
    catalog = DiscoveredCatalog(None, [p])

    def run(status):
        def fetch(_):
            if status == 200:
                return HTML
            if status == "parse":
                return ""
            raise FetchFailure("transport", kind="blocked", status_code=status)

        previous = catalog.adapter_state.get("detailMonitor", {})
        monitor_details(catalog, fetch, previous, budget=1)
        return catalog.adapter_state["detailMonitor"][p.source_url]

    original = run(200)
    for _ in range(2):
        failed = run(403)
        assert failed["httpStatus"] == 403
        assert failed["lastExact"] == original
        assert "checkedAt" not in failed and not p.windows
    failed = run(interrupt)
    assert "lastExact" not in failed
    if interrupt in (404, 429):
        assert failed["httpStatus"] == interrupt
    else:
        assert "httpStatus" not in failed
    if interrupt == "parse":
        failed.pop("attemptedAt")
    for _ in range(2):
        after_failure = run(403)
        assert "lastExact" not in after_failure
        assert after_failure["invalidatedAt"] == failed.get("attemptedAt", "unknown")
