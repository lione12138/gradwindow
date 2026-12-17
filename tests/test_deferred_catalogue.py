from __future__ import annotations

import pytest

from gradwindow.io import read_json, write_json
from gradwindow.programme_adapters.base import (
    BaseProgrammeAdapter,
    DiscoveredCatalog,
    DiscoveredProgramme,
    DiscoveredWindow,
)
from gradwindow.programme_discovery import discover_programmes
from gradwindow.published_data_audit import snapshot_covers_programme


class GuideAdapter(BaseProgrammeAdapter):
    university_id = "example"
    catalog_url = "https://example.edu/masters"
    replace_pending_candidates = True
    known_programme_window_scope_type = "programme-group"
    known_programme_window_scope_id = "admissions"
    superseded_group_ids = ("old-group",)
    catalogue_status = "blocked"
    programme_id = "admissions"
    basis = "official"

    def parse_catalog_from_fetcher(self, fetcher):
        programme = DiscoveredProgramme(
            id=self.programme_id,
            name="Master's admissions",
            degree_type="Master",
            faculty="Graduate school",
            department="Admissions",
            source_url=self.catalog_url,
            application_url="https://example.edu/apply",
            windows=[
                DiscoveredWindow(
                    round="Main",
                    intake="Autumn 2027",
                    opens_at="2026-11-01",
                    closes_at="2027-04-30",
                    opens_at_basis=self.basis,
                )
            ],
            deadline_text="General application period",
            parse_status="parsed",
        )
        return DiscoveredCatalog(
            application_opens_at="2026-11-01",
            programmes=[programme],
            diagnostics={"catalogueDeferred": self.catalogue_status == "blocked"},
        )


def _paths(tmp_path):
    paths = {
        name + "_path": tmp_path / f"{name}.json"
        for name in (
            "programs",
            "applications",
            "candidates",
            "window_candidates",
            "state",
        )
    }
    write_json(paths["programs_path"], {"programs": []})
    return paths


def test_guide_refresh_does_not_replace_unverified_programmes_or_window_evidence(
    tmp_path,
) -> None:
    paths = _paths(tmp_path)
    previous = {
        "itemCount": 2,
        "lastSuccessfulAt": "2026-10-01T00:00:00+00:00",
        "programmes": {"math": {"name": "Mathematics"}, "old-group": {}},
        "windows": {"old-period": {"programmeId": "math", "closesAt": "2026-12-31"}},
    }
    write_json(paths["state_path"], {"universities": {"example": previous}})
    candidate = {
        "id": "new-programme:math",
        "universityId": "example",
        "status": "pending",
        "programme": {"id": "math"},
        "detectedAt": "2026-10-01",
    }
    old = {
        **candidate,
        "id": "new-programme:old-group",
        "programme": {"id": "old-group"},
    }
    write_json(paths["candidates_path"], {"items": [candidate, old]})
    window = {
        "id": "math-period",
        "universityId": "example",
        "status": "pending",
        "record": {"scopeId": "math", "verifiedAt": "2026-10-01"},
    }
    write_json(paths["window_candidates_path"], {"items": [window]})
    adapter = GuideAdapter()
    for _ in range(2):
        report = discover_programmes(adapter, **paths)
        assert report["catalogueStatus"] == "blocked"
        assert report["adapterDiagnostics"]["retainedProgrammeCount"] == 1
        assert report["catalogProgrammes"] == 2
        assert report["exactWindowCount"] == 1
        assert "math" not in report["recordDiff"]["disappearedProgrammeIds"]
        assert not report["recordDiff"]["disappearedWindowIds"]
        state = read_json(paths["state_path"])["universities"]["example"]
        assert not snapshot_covers_programme(state, "math")
        assert state["lastSuccessfulAt"] == previous["lastSuccessfulAt"]
        assert state["programmes"]["math"] == previous["programmes"]["math"]
        assert "old-period" not in state["windows"]
        assert (
            state["windowBaseline"]["old-period"] == previous["windows"]["old-period"]
        )
        items = read_json(paths["candidates_path"])["items"]
        assert len(items) == 2 and candidate in items and old not in items
        assert read_json(paths["window_candidates_path"])["items"] == [window]

    adapter.catalogue_status = "ok"
    refreshed = discover_programmes(adapter, **paths)
    assert refreshed["recordDiff"]["disappearedProgrammeIds"] == ["math"]
    assert refreshed["recordDiff"]["disappearedWindowIds"] == ["old-period"]
    assert refreshed["pendingCandidates"] == 1


def test_deferred_catalogue_rejects_individual_programme_updates(tmp_path) -> None:
    adapter = GuideAdapter()
    adapter.programme_id = "math"
    with pytest.raises(ValueError, match="programme group"):
        discover_programmes(adapter, **_paths(tmp_path))


def test_deferred_catalogue_requires_an_official_opening(tmp_path) -> None:
    adapter = GuideAdapter()
    adapter.basis = "inferred"
    with pytest.raises(ValueError, match="programme group"):
        discover_programmes(adapter, **_paths(tmp_path))
