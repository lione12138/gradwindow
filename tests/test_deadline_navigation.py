from datetime import date

from bs4 import BeautifulSoup

from gradwindow import site


def deadline_pages(tmp_path, monkeypatch, today):
    university = {
        "id": "college",
        "school": "Example College",
        "homepageUrl": "https://example.edu/",
        "country": "Example",
    }

    def window(key, closes, **extra):
        return {
            "id": key,
            "universityId": "college",
            "scopeType": "programme",
            "scopeId": "p",
            "round": key,
            "applicantCategories": ["all"],
            "intake": "Fall " + closes[:4],
            "opensAt": closes[:7] + "-01",
            "closesAt": closes,
            "applicationUrl": "https://example.edu/apply",
            "sourceUrl": f"https://example.edu/{key}",
            **extra,
        }

    applications = [
        window("archive", "2029-07-11"),
        window("exclusive", "2030-01-10", deadlineSemantics="before"),
        window("inclusive", "2030-01-10"),
        window("later", "2030-01-20"),
    ]
    forecasts = [
        window("estimate-first", "2030-07-02", basedOnRecordId="archive"),
        window("estimate-only", "2030-08-11", basedOnRecordId="archive"),
    ]
    policy = window(
        "policy",
        "2030-07-10",
        dateBasis="official-recurring-policy",
        policyCheckedAt="2029-12-20",
    )
    fixtures = {
        site.UNIVERSITIES_PATH: {"universities": [university]},
        site.APPLICATIONS_PATH: {"applications": applications},
        site.PREDICTIONS_PATH: {"predictions": forecasts},
        site.RECURRING_WINDOWS_PATH: {"recurringWindows": [policy]},
        site.MONITOR_STATE_PATH: {"universities": {}},
        site.GLOBAL_RANKINGS_PATH: {"rankings": {}},
        site.PROGRAMS_PATH: {"programs": [{"id": "p", "name": "Example MSc"}]},
        site.PROGRAMME_GROUPS_PATH: {"groups": []},
        site.APPLICANT_CATEGORIES_PATH: {"categories": []},
    }
    monkeypatch.setattr(site, "read_json", lambda path, *_: fixtures[path])
    monkeypatch.setattr(site, "official_prerequisites", lambda _: {})
    site.generate_index_pages(tmp_path, site.DEFAULT_SITE_URL, today)
    return {
        path.parent.name: BeautifulSoup(path.read_text(encoding="utf8"), "html.parser")
        for path in (tmp_path / "deadline").glob("*/index.html")
    }


def test_archive_points_to_current_dates_and_same_month_policy(tmp_path, monkeypatch):
    pages = deadline_pages(tmp_path, monkeypatch, date(2030, 1, 10))
    archive = pages["2029-07"]
    assert "Archive" in archive.h1.get_text()
    assert archive.select_one('a[href="https://example.edu/archive"]')
    assert archive.select_one('a[href$="#window-archive"]')
    assert not archive.select("#next-deadline")
    for month, key in [("2030-01", "inclusive"), ("2030-07", "policy")]:
        assert archive.select_one(f'a[href="../{month}/#next-deadline"]')
        page = pages[month]
        assert page.select_one('a[href="#next-deadline"]')
        (target,) = page.select(".month-deadlines li#next-deadline")
        assert target.select_one(f'a[href$="#window-{key}"]')
    assert "Estimates" in pages["2030-08"].h1.get_text()
    assert not pages["2030-08"].select("#next-deadline")
    for page in pages.values():
        assert not page.select('a[href="../2030-08/#next-deadline"]')


def test_no_deadline_jump_when_only_estimates_remain(tmp_path, monkeypatch):
    pages = deadline_pages(tmp_path, monkeypatch, date(2030, 7, 11))
    assert "Estimates" in pages["2030-08"].h1.get_text()
    for page in pages.values():
        assert not page.select('#next-deadline, a[href$="#next-deadline"]')
