from dataclasses import replace
from hashlib import sha256

import pytest

from gradwindow import ksu_calendar as ksu
from gradwindow import monitor
from gradwindow.content import evidence_matches_target_dates
from gradwindow.evidence_store import read_evidence_bundle
from gradwindow.http_client import FetchedPage, FetchFailure
from gradwindow.io import read_json, write_json
from gradwindow.source_monitor import monitor_application_sources

REGULAR = "ksu-regular-masters-intake"
EXECUTIVE = "ksu-executive-continuing-masters-intake"
TAG = f'<img src="{ksu.IMAGE_PATH}">'


def record(scope):
    return {
        "id": scope + "-2027",
        "universityId": "king-saud-university",
        "sourceUrl": ksu.PAGE_URL,
        "scopeType": "programme-group",
        "scopeId": scope,
        "applicantCategories": ["all"],
        "round": "Application deadline",
        "intake": "Academic year 2027/28",
        "opensAt": "2026-12-08",
        "closesAt": "2027-02-02" if scope == REGULAR else "2026-12-29",
    }


def fixture_pages(monkeypatch, content=TAG):
    body = (
        '<img src="/other/logo.png"><article><div class="field--name-body">'
        f"<header>{content}</header></div></article>"
    )
    raw = body.encode()
    jpeg = b"reviewed JPEG test bytes"
    monkeypatch.setattr(ksu, "PAGE_SHA256", sha256(raw).hexdigest())
    monkeypatch.setattr(ksu, "IMAGE_SHA256", sha256(jpeg).hexdigest())
    pages = {
        ksu.PAGE_URL: FetchedPage(
            body,
            raw,
            ksu.PAGE_URL,
            200,
            "text/html; charset=UTF-8",
            "utf-8",
            len(raw),
            False,
        ),
        ksu.IMAGE_URL: FetchedPage(
            "", jpeg, ksu.IMAGE_URL, 200, "image/jpeg", "utf-8", len(jpeg), False
        ),
    }
    calls = []

    def fetch(url, **kwargs):
        calls.append(url)
        result = pages[url]
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(monitor, "fetch_page", fetch)
    return pages, calls


def test_reviewed_calendar_identity():
    assert ksu.PAGE_URL == "https://graduatestudies.ksu.edu.sa/ar/node/2058"
    assert (
        ksu.PAGE_SHA256
        == "db23daf588f422cb9edad561a7cc76c22ae7ad8843b39f5e32daf7e1745ddb3a"
    )
    assert (
        ksu.IMAGE_SHA256
        == "56ff517d372d1b36c307686bf78ef33b10da2772dc7f44ceca628f52b81a3d6a"
    )


@pytest.mark.parametrize(
    ("change", "valid"),
    [
        ("metadata", True),
        ("extra-text", False),
        ("extra-image", False),
        ("changed-article", False),
        ("partial", False),
    ],
)
def test_reviewed_calendar_survives_only_non_content_changes(
    monkeypatch, change, valid
):
    pages, calls = fixture_pages(monkeypatch)
    article = f'<article><div class="field--name-body">{TAG}</div></article>'
    monkeypatch.setattr(ksu, "ARTICLE_SHA256", sha256(article.encode()).hexdigest())
    monkeypatch.setattr(ksu, "TEXT_SHA256", sha256(b"Calendar").hexdigest())
    body = '<html><head><meta name="revision" content="2"></head><body>Calendar'
    if change == "extra-text":
        body += "<p>Revised dates</p>"
    if change == "extra-image":
        body += f"<article>{TAG}</article>"
    if change == "changed-article":
        article = article.replace("<article>", "<article hidden>")
    body += article + "</body>"
    if change != "partial":
        body += "</html>"
    raw = body.encode()
    pages[ksu.PAGE_URL] = replace(
        pages[ksu.PAGE_URL], body=body, raw_bytes=raw, bytes_read=len(raw)
    )
    if not valid:
        assert_rejected(record(REGULAR))
        assert calls == [ksu.PAGE_URL]
        return
    result = monitor.check_university({"homepageUrl": ksu.PAGE_URL}, None, True)
    assert result["status"] == "ok"
    assert result["pageHash"] == sha256(raw).hexdigest()
    assert calls == [ksu.PAGE_URL, ksu.IMAGE_URL]


def test_one_page_and_image_two_independent_deadlines(tmp_path, monkeypatch):
    _, calls = fixture_pages(monkeypatch)
    rows = [record(REGULAR), record(EXECUTIVE)]
    path = tmp_path / "applications.json"
    state = tmp_path / "state.json"
    evidence = tmp_path / "evidence"
    write_json(path, {"applications": rows})
    monitor_application_sources(path, state, evidence, workers=1)
    assert calls == [ksu.PAGE_URL, ksu.IMAGE_URL]
    results = read_json(state)["applications"]
    snapshots = read_evidence_bundle(evidence, "king-saud-university")["snapshots"]
    for row, other in [(rows[0], rows[1]), (rows[1], rows[0])]:
        result = results[row["id"]]
        assert result["status"] == "ok"
        assert result["documentUrl"] == ksu.IMAGE_URL
        assert result["documentHash"] == ksu.IMAGE_SHA256
        assert result["pageHash"] == ksu.PAGE_SHA256
        text = snapshots[row["id"]]["excerpt"]
        assert "1449 AH" in text
        assert evidence_matches_target_dates(text, [row["opensAt"], row["closesAt"]])
        assert other["closesAt"] not in text
    assert "Regular master" in snapshots[rows[0]["id"]]["excerpt"]
    assert "Executive and continuing education" in snapshots[rows[1]["id"]]["excerpt"]


def test_unscoped_check_has_both_dates(monkeypatch):
    fixture_pages(monkeypatch)
    result = monitor.check_university({"homepageUrl": ksu.PAGE_URL}, None, True)
    assert evidence_matches_target_dates(
        result["evidenceContext"]["excerpt"], ["2026-12-08", "2026-12-29", "2027-02-02"]
    )


def assert_rejected(row):
    result = monitor.check_university(
        {"homepageUrl": row["sourceUrl"], "evidenceRecords": [row]}, None, True
    )
    assert result["status"] == "error"
    assert "Review the KSU" in result["message"]
    assert not {"documentHash", "evidenceByRecord", "evidenceContext"} & result.keys()


@pytest.mark.parametrize("url", [ksu.PAGE_URL, ksu.IMAGE_URL])
@pytest.mark.parametrize(
    "change",
    [
        {"truncated": True},
        {"final_url": ksu.PAGE_URL + "/other"},
        {"status_code": 206},
        {"content_type": "text/plain"},
        {"bytes_read": 0},
        {"raw_bytes": b"updated", "bytes_read": 7},
        None,
    ],
)
def test_failed_or_changed_fetch_has_no_transcript(monkeypatch, url, change):
    pages, calls = fixture_pages(monkeypatch)
    pages[url] = (
        replace(pages[url], **change)
        if change
        else FetchFailure("blocked", kind="blocked", status_code=403)
    )
    assert_rejected(record(REGULAR))
    if url == ksu.PAGE_URL:
        assert calls == [ksu.PAGE_URL]


@pytest.mark.parametrize("tag", ["", TAG + TAG, '<img src="https://example.org/new">'])
def test_missing_ambiguous_or_replaced_image_is_not_requested(monkeypatch, tag):
    _, calls = fixture_pages(monkeypatch, tag)
    assert_rejected(record(REGULAR))
    assert calls == [ksu.PAGE_URL]


@pytest.mark.parametrize(
    "change",
    [
        {"scopeId": EXECUTIVE},
        {"scopeId": "unknown"},
        {"sourceUrl": ksu.PAGE_URL + "?archive"},
        {"universityId": "other"},
        {"scopeType": "programme"},
        {"intake": "Academic year 2028/29"},
        {"opensAt": "2026-12-07"},
        {"round": "Early"},
        {"applicantCategories": ["international-students"]},
        {"deadlineSemantics": "before"},
    ],
)
def test_reject_unreviewed_record_scope(monkeypatch, change):
    _, calls = fixture_pages(monkeypatch)
    assert_rejected({**record(REGULAR), **change})
    if "sourceUrl" in change:
        assert calls == []
