from __future__ import annotations

import json

import pytest

from gradwindow.programme_adapters.zju import (
    CATALOG_URL,
    EXISTING_CS_ID,
    ZJUAdapter,
)

CHINESE_URL = "https://iczu.zju.edu.cn/_upload/current/chinese-2026.pdf"
ENGLISH_URL = "https://iczu.zju.edu.cn/_upload/current/english-2026.pdf"

CATALOG_HTML = f"""
<main>
  <a href="{CHINESE_URL}">Catalog of Chinese-taught Master's Degree programs 2026</a>
  <a href="{ENGLISH_URL}">Catalog of English-taught Master's Degree programs 2026</a>
</main>
"""


def _payload(language: str, rows: list[list[str | None]]) -> str:
    return json.dumps(
        {
            "pages": [
                {
                    "rows": [
                        [
                            f"{language}-taught Master's Degree Programs 2026",
                            None,
                            None,
                            None,
                            None,
                        ],
                        [
                            "Schools/Colleges/Departments",
                            "Disciplines/Programs",
                            "Duration of Studies",
                            "Tuition",
                            "Other Requirements and Tips",
                        ],
                        *rows,
                    ]
                }
            ]
        }
    )


PAYLOADS = {
    CHINESE_URL: _payload(
        "Chinese",
        [
            [
                "College of Computer Science and Technology\nhttp://www.cs.zju.edu.cn/",
                "Computer Science and Technology",
                "3 years",
                "RMB 32,800",
                "",
            ],
            [None, "Software Engineering", "3 years", "RMB 32,800", ""],
        ],
    ),
    ENGLISH_URL: _payload(
        "English",
        [
            [
                "College of Computer Science and Technology\nhttp://www.en.cs.zju.edu.cn/",
                "Computer Science and Technology",
                "3 years",
                "RMB 36,800",
                "",
            ],
            [
                "http://previous.zju.edu.cn/ International Business School, "
                "Zhejiang University https://zibs.zju.edu.cn/enzibs/",
                "Finance (iMF) (Professional)",
                "2 years",
                "RMB 180,000",
                "Application Deadline: May 31st, 2026",
            ],
        ],
    ),
}


def _fetcher(url: str) -> str:
    assert url == CATALOG_URL
    return CATALOG_HTML


def _adapter(**kwargs) -> ZJUAdapter:
    return ZJUAdapter(
        minimum_expected_chinese_programmes=2,
        minimum_expected_english_programmes=2,
        pdf_payload_fetcher=lambda url: PAYLOADS[url],
        **kwargs,
    )


def test_zju_adapter_discovers_both_teaching_languages() -> None:
    catalog = _adapter().parse_catalog_from_fetcher(_fetcher)

    assert len(catalog.programmes) == 4
    assert {item.name.rsplit(" (", 1)[-1] for item in catalog.programmes} == {
        "Chinese-taught)",
        "English-taught)",
    }
    assert {item.faculty for item in catalog.programmes} == {
        "College of Computer Science and Technology",
        "International Business School, Zhejiang University",
    }


def test_zju_adapter_preserves_existing_english_computer_science_identity() -> None:
    catalog = _adapter().parse_catalog_from_fetcher(_fetcher)
    english_cs = next(
        item
        for item in catalog.programmes
        if item.name == "Computer Science and Technology (English-taught)"
    )

    assert english_cs.id == EXISTING_CS_ID
    assert len({item.id for item in catalog.programmes}) == 4


def test_zju_adapter_keeps_completed_cycle_deadlines_out_of_windows() -> None:
    catalog = _adapter().parse_catalog_from_fetcher(_fetcher)

    assert all(item.windows == [] for item in catalog.programmes)
    assert all(item.parse_status == "no-deadline" for item in catalog.programmes)
    assert all(
        "No date is carried forward" in item.deadline_text
        for item in catalog.programmes
    )


def test_zju_adapter_rejects_stale_catalogues() -> None:
    with pytest.raises(ValueError, match="expected 2027 or later"):
        _adapter(minimum_catalog_year=2027).parse_catalog_from_fetcher(_fetcher)


def test_zju_adapter_rejects_a_truncated_catalogue() -> None:
    with pytest.raises(ValueError, match="Chinese-taught catalogue only contained 2"):
        ZJUAdapter(
            minimum_expected_chinese_programmes=3,
            minimum_expected_english_programmes=2,
            pdf_payload_fetcher=lambda url: PAYLOADS[url],
        ).parse_catalog_from_fetcher(_fetcher)


GUIDE_2027 = """
<p>1. Catalog of Chinese-taught Master's Degree <span>P</span>rograms 202<span>7</span>
(<a href="/catalogues/c.pdf">Download</a>)</p>
<p>2. Catalog of <span>English</span>-taught Master's Degree Programs 2027
(<a href="/catalogues/e.pdf">Download</a>)</p>
<p>3. Catalog of English-taught Doctoral Degree Programs 2027
(<a href="/catalogues/d.pdf">Download</a>)</p>
<p>Applications are open from the date of publication until February 28, 2027.
The application deadline for certain programs is May 31, 2027.</p>
<p>Newly admitted students are expected to enroll in early September 2027.</p>
<a href="https://intlstudent.zju.edu.cn/#/login">Application system</a>
"""


def _current_payload(language: str) -> str:
    rows = [
        [
            "Ocean College",
            "Electronics Information (Professional)",
            "3 years",
            "",
            "Application Deadline：May 31st,2027",
        ],
        [None, "Mechanical Engineering (Professional)", "3 years", "", None],
        [
            "College of Electrical Engineering",
            "Electrical Engineering",
            "3 years",
            "",
            "",
        ],
    ]
    payload = json.loads(_payload(language, rows).replace("2026", "2027"))
    payload["pages"][0]["rows"].insert(
        1,
        [
            "Note: 1. Except for programs with specially marked application deadlines, "
            "the application deadline for all other programs is February 28, 2027 (Beijing Time).",
            "",
            "",
            "",
            "",
        ],
    )
    return json.dumps(payload)


def _current_adapter() -> ZJUAdapter:
    return ZJUAdapter(
        minimum_expected_chinese_programmes=3,
        minimum_expected_english_programmes=3,
        pdf_payload_fetcher={
            "https://iczu.zju.edu.cn/catalogues/c.pdf": _current_payload("Chinese"),
            "https://iczu.zju.edu.cn/catalogues/e.pdf": _current_payload("English"),
        }.__getitem__,
    )


def test_zju_download_labels_and_merged_deadline_cells() -> None:
    catalog = _current_adapter().parse_catalog_from_fetcher(lambda _: GUIDE_2027)
    assert len(catalog.programmes) == 6
    assert catalog.application_opens_at is None
    for p in catalog.programmes:
        assert p.application_url == "https://intlstudent.zju.edu.cn/"
        assert p.parse_status == "incomplete"
        [window] = p.windows
        assert window.opens_at is None and window.opens_at_basis == "missing"
        assert window.closes_at == (
            "2027-05-31" if p.faculty == "Ocean College" else "2027-02-28"
        )
        assert window.source_url == p.source_url
    assert {
        p.id for p in catalog.programmes if p.name.endswith("(English-taught)")
    } == {
        "zju-english-master-323ea0cce5ed",
        "zju-english-master-700e4f49596f",
        "zju-english-master-21ed6b8cd5aa",
    }


@pytest.mark.parametrize(
    "guide",
    [
        GUIDE_2027.replace("/catalogues/e.pdf", "https://other.example/e.pdf"),
        GUIDE_2027.replace("Programs 2027", "Programs 2026"),
        GUIDE_2027.replace("February 28", "February 27"),
        GUIDE_2027.replace("(<a", '(<a href="/other.pdf">Download</a><a'),
    ],
)
def test_zju_rejects_mismatched_or_ambiguous_guide(guide: str) -> None:
    with pytest.raises(ValueError):
        _current_adapter().parse_catalog_from_fetcher(lambda _: guide)


def test_zju_2027_fails_if_catalogue_is_incomplete_or_deadline_is_unknown() -> None:
    adapter = _current_adapter()
    with pytest.raises(ValueError, match="2027"):
        ZJUAdapter(
            pdf_payload_fetcher=adapter.pdf_payload_fetcher
        ).parse_catalog_from_fetcher(lambda _: GUIDE_2027)
    adapter.pdf_payload_fetcher = lambda _: _current_payload("Chinese").replace(
        "May 31st", "May 20th"
    )
    with pytest.raises(ValueError, match="deadline"):
        adapter.parse_catalog_from_fetcher(lambda _: GUIDE_2027)


def test_zju_restrictions_stay_in_review_evidence() -> None:
    adapter = _current_adapter()
    fetch = adapter.pdf_payload_fetcher
    adapter.pdf_payload_fetcher = lambda url: fetch(url).replace(
        "May 31st,2027", "May 31st,2027. Only accept recommended applicants."
    )
    result = adapter.parse_catalog_from_fetcher(lambda _: GUIDE_2027)
    for programme in result.programmes:
        assert programme.admission_route is None
        restricted = programme.faculty == "Ocean College"
        assert ("recommended applicants" in programme.deadline_text) == restricted
        assert ("restricted eligibility" in programme.windows[0].round) == restricted
        assert programme.windows[0].applicant_categories == (
            [] if restricted else ["international-students"]
        )


@pytest.mark.parametrize(
    "restriction, category",
    [
        ("Only accept self-funded students", "international-self-funded"),
        (
            "For applicants with China Residence Permit only",
            "international-china-residence-permit",
        ),
        (
            "only accept recommended applicants from Politecnico di Milano",
            "international-polimi-recommended",
        ),
        (
            "This is a joint dual-master's degree program. Exclusive for the applicants nominated by Singapore University of Technology and Design",
            "international-sutd-nominated",
        ),
    ],
)
def test_zju_restricted_route_covers_merged_rows_without_contact_details(
    restriction, category
):
    adapter = _current_adapter()
    fetch = adapter.pdf_payload_fetcher
    adapter.pdf_payload_fetcher = lambda url: fetch(url).replace(
        "May 31st,2027",
        f"May 31st,2027 2.{restriction}. 3.Contact: +86 571 12345678, test@zju.edu.cn",
    )
    result = adapter.parse_catalog_from_fetcher(lambda _: GUIDE_2027)
    for p in result.programmes:
        [w] = p.windows
        assert w.opens_at is None and w.opens_at_basis == "missing"
        assert "undated" not in p.deadline_text
        assert "12345678" not in p.deadline_text and "@" not in p.deadline_text
        assert w.closes_at in p.deadline_text
        if p.faculty == "Ocean College":
            assert w.applicant_categories == [category]
            assert w.round.endswith(" — restricted eligibility")
            assert restriction.split(". ")[-1] in p.deadline_text
            row = 4 if p.name.startswith("Electronics") else 5
            assert f"page 1, row {row}" in p.deadline_text
        else:
            assert w.applicant_categories == ["international-students"]
            assert restriction not in p.deadline_text


@pytest.mark.parametrize(
    "restriction",
    [
        "Only accept self-funded students 3.Partner nominations only",
        "Only accept self-funded students from a partner university",
        "For applicants with China Residence Permit only during summer",
        "Limited to dual degree applicants.",
    ],
)
def test_zju_unverified_restrictions_do_not_default_to_a_single_route(restriction):
    adapter = _current_adapter()
    fetch = adapter.pdf_payload_fetcher
    adapter.pdf_payload_fetcher = lambda url: fetch(url).replace(
        "May 31st,2027",
        f"May 31st,2027 2.{restriction}",
    )
    result = adapter.parse_catalog_from_fetcher(lambda _: GUIDE_2027)
    for p in result.programmes:
        if p.faculty == "Ocean College":
            assert not p.windows[0].applicant_categories
            assert "restricted eligibility" in p.windows[0].round


def test_zju_hash_tracks_policy_and_merged_cell_changes_at_same_url():
    adapter = _current_adapter()
    fetch = adapter.pdf_payload_fetcher

    def hashes(old, new):
        adapter.pdf_payload_fetcher = lambda url: fetch(url).replace(old, new)
        result = adapter.parse_catalog_from_fetcher(lambda _: GUIDE_2027)
        return {p.id: p.evidence_document_hash for p in result.programmes}

    before = hashes("", "")
    assert all(h and len(h) == 64 for h in before.values())
    assert len(set(before.values())) == 2
    assert before == hashes("Ocean College", "Ocean   College ")
    assert before.keys() == hashes("Note:", "Notice:").keys()
    assert not set(before.values()) & set(hashes("Note:", "Notice:").values())
    assert not set(before.values()) & set(
        hashes(
            "May 31st,2027", "May 31st,2027 2.Only accept self-funded students"
        ).values()
    )
