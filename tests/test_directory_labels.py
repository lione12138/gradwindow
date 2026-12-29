from html import escape

from bs4 import BeautifulSoup

import gradwindow.site as site


def test_directory_pages_use_only_supported_ranks_and_admissions_routes(
    monkeypatch, tmp_path
):
    schools = site.read_json(site.UNIVERSITIES_PATH)["universities"]
    qs = next(row for row in schools if row.get("qsPosition"))
    undergraduate = next(
        row
        for row in schools
        if row.get("undergraduateOnly") and row.get("admissionsUrl")
    )
    others = {
        row["id"]: row
        for row in schools
        if not row.get("undergraduateOnly") and not row.get("qsPosition")
    }
    rankings = site.read_json(site.GLOBAL_RANKINGS_PATH)["rankings"]
    arwu = rankings["arwu"]
    band = next(
        row
        for row in arwu["rows"]
        if row["universityId"] in others and "-" in row["rankDisplay"]
    )
    ranked = others.pop(band["universityId"])
    unranked = next(
        others[row["universityId"]]
        for row in rankings["the"]["rows"]
        if row["universityId"] in others
    )
    # The non-QS university with only an unavailable ranking needs neutral copy.
    payloads = {
        site.UNIVERSITIES_PATH: {
            "universities": [qs, undergraduate, ranked, unranked],
        },
        site.GLOBAL_RANKINGS_PATH: {
            "rankings": {
                "arwu": {**arwu, "rows": [band]},
                "the": {**rankings["the"], "available": False},
            }
        },
        site.APPLICATIONS_PATH: {"applications": []},
        site.PREDICTIONS_PATH: {"predictions": []},
        site.RECURRING_WINDOWS_PATH: {"recurringWindows": []},
        site.MONITOR_STATE_PATH: {"universities": {}},
        site.PROGRAMS_PATH: {"programs": []},
        site.PROGRAMME_GROUPS_PATH: {"groups": []},
        site.APPLICANT_CATEGORIES_PATH: {"categories": []},
    }
    monkeypatch.setattr(site, "read_json", lambda path, *_: payloads[path])
    site.generate_index_pages(tmp_path, site.DEFAULT_SITE_URL)

    def page(university):
        path = tmp_path / "university" / university["id"] / "index.html"
        return path.read_text(encoding="utf-8")

    assert f"QS {qs['rankDisplay']}" in page(qs)
    label = f"{arwu['shortLabel']} {band['rankDisplay']} ({arwu['edition']})"
    assert escape(label) in page(ranked)
    assert "University directory" in page(unranked)
    html = page(undergraduate)
    assert "Undergraduate directory" in html
    assert "Graduate Admissions Sources" not in html
    assert "Graduate application entry" not in html
    assert "noindex, follow" in html
    assert "THE / ARWU" not in html
    url = escape(undergraduate["admissionsUrl"])
    admission = f'href="{url}">Undergraduate admissions</a>'
    assert admission in html
    sources = site.render_sources_page(site.DEFAULT_SITE_URL)
    assert admission in sources
    assert "4 institutions" in sources
    desc = BeautifulSoup(sources, "html.parser").find(
        "meta", attrs={"name": "description"}
    )
    assert "undergraduate" in desc["content"]
    assert 120 <= len(desc["content"]) <= 180
