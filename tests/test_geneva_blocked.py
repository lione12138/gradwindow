from __future__ import annotations

import json

import pytest

from gradwindow.http_client import FetchFailure
from gradwindow.io import read_json, write_json
from gradwindow.programme_adapters.geneva import (
    APPLICATION_URL,
    CATALOG_URL,
    CATEGORY_URL,
    GenevaAdapter,
)
from gradwindow.programme_discovery import discover_programmes

_CHALLENGE = """
<!DOCTYPE html>
<html><head><script type="text/javascript" src="/TSPD/example"></script></head>
<body><noscript>Please enable JavaScript to view the page content.
Your support ID is: 123456.</noscript></body></html>
"""
_CARDS = json.dumps(
    [
        {
            "id": 540,
            "name": "Classical Archaeology",
            "categories": [273, 156],
            "path": "https://www.unige.ch/bachelor-master/en/masters/classical-archaeology",
        }
    ]
)


@pytest.mark.parametrize("blocked_url", [CATALOG_URL, CATEGORY_URL, APPLICATION_URL])
def test_geneva_stops_on_challenge_preserving_pending_review_and_state(
    blocked_url, tmp_path
) -> None:
    adapter = GenevaAdapter()
    adapter.minimum_expected_programmes = 1
    sources = {CATALOG_URL: _CARDS, CATEGORY_URL: "[]", APPLICATION_URL: "Conditions"}
    sources[blocked_url] = _CHALLENGE
    seen = []

    def fetch(url: str) -> str:
        seen.append(url)
        return sources[url]

    school = adapter.university_id
    paths = {
        "state_path": tmp_path / "programme-catalog-state.json",
        "candidates_path": tmp_path / "programme-candidates.json",
        "window_candidates_path": tmp_path / "window-candidates.json",
    }
    pending = {
        "items": [{"id": "pending", "universityId": school, "status": "pending"}]
    }
    write_json(
        paths["state_path"], {"universities": {school: {"catalogProgrammes": 97}}}
    )
    write_json(paths["candidates_path"], pending)
    write_json(paths["window_candidates_path"], pending)
    before = {key: read_json(path) for key, path in paths.items()}

    with pytest.raises(FetchFailure, match="TSPD") as caught:
        discover_programmes(adapter, fetcher=fetch, **paths)

    assert caught.value.kind == "blocked"
    assert not caught.value.retryable
    assert blocked_url in str(caught.value)
    assert "123456" not in str(caught.value)
    assert seen == list(sources)[: list(sources).index(blocked_url) + 1]
    assert {key: read_json(path) for key, path in paths.items()} == before


def test_geneva_distinguishes_malformed_api_data_from_a_challenge() -> None:
    with pytest.raises(ValueError, match="invalid JSON"):
        GenevaAdapter().parse_catalog("<html>Please enable JavaScript</html>", "[]")
