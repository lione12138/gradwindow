from __future__ import annotations

from types import SimpleNamespace

from gradwindow.predictions import official_cycle_key
from gradwindow.programme_adapters.base import DiscoveredWindow
from gradwindow.programme_windows import (
    has_official_exact_window,
    known_programme_window_candidates,
    programme_window_record_id,
)


def test_implicit_on_matches_explicit_on_but_not_before():
    adapter = SimpleNamespace(university_id="example", intake="September 2027")
    window = DiscoveredWindow(
        round="Main", opens_at="2026-10-15", closes_at="2027-04-01"
    )
    programme = SimpleNamespace(
        id="example-msc",
        name="Example",
        windows=[window],
        deadline_text="Main",
        source_url="https://example.edu/course",
        application_url="https://example.edu/apply",
    )

    def discover(by_cycle):
        return known_programme_window_candidates(
            adapter, programme, {}, None, by_cycle, set(), "2026-12-26"
        )

    record = {**discover({})[0]["record"], "deadlineSemantics": "on"}
    published = {official_cycle_key(record): record}
    assert not discover(published)
    window.deadline_semantics = "before"
    (change,) = discover(published)
    assert change["changes"] == {
        "deadlineSemantics": {"previous": "on", "observed": "before"}
    }


def test_programme_window_record_ids_include_applicant_scope() -> None:
    window = {
        "intake": "September 2027",
        "round": "Main deadline",
        "applicantCategories": ["eu-efta"],
        "opensAt": "2026-10-15",
        "closesAt": "2027-04-01",
    }

    record_id = programme_window_record_id("example-msc", window)

    assert record_id == "example-msc-2027-main-deadline-eu-efta"
    assert programme_window_record_id(
        "example-msc",
        window,
        existing_ids={record_id},
    ).startswith(f"{record_id}-")
    on_collision = programme_window_record_id(
        "example-msc",
        window,
        existing_ids={record_id},
    )
    before_collision = programme_window_record_id(
        "example-msc",
        {**window, "deadlineSemantics": "before"},
        existing_ids={record_id},
    )
    assert on_collision != before_collision


def test_official_exact_window_requires_explicit_official_basis() -> None:
    window = {
        "opensAt": "2026-10-15",
        "closesAt": "2027-04-01",
        "opensAtBasis": "official",
    }

    assert has_official_exact_window(window)
    assert not has_official_exact_window(
        {**window, "opensAtBasis": "inferred-cycle-default"}
    )
    assert not has_official_exact_window({**window, "opensAtBasis": None})
