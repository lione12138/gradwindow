from __future__ import annotations

import concurrent.futures
import hashlib
import json
import re
from collections.abc import Callable
from datetime import datetime, timezone
from functools import partial
from io import BytesIO
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from zipfile import BadZipFile, ZipFile
from zlib import error as ZlibError

from . import ksu_calendar
from .content import (
    content_fingerprint,
    deadline_signal_text,
    evidence_context,
    extract_main_text,
)
from .http_client import DEFAULT_USER_AGENT, FetchFailure, fetch_page
from .io import read_json, write_json
from .paths import MONITOR_STATE_PATH, UNIVERSITIES_PATH
from .programme_adapters import kaist, tsinghua, uestc, usc
from .programme_adapters.tudelft import fetch_tudelft_html, is_tudelft_masters_page

try:
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError
except ImportError:  # Compatibility for older local environments.
    from PyPDF2 import PdfReader
    from PyPDF2.errors import PdfReadError

USER_AGENT = DEFAULT_USER_AGENT
TIMEOUT = 20
FINGERPRINT_VERSION = 3
MAX_DOCUMENT_BYTES = 16 * 1024 * 1024
EMPTY_FINGERPRINT = hashlib.sha256(b"").hexdigest()
# Only read the reviewed member. Other PDFs in the same bundle can refer
# to a different round. A renamed or missing file requires a fresh review.
REVIEWED_ARCHIVE_PDFS = {
    "https://www.law.nagoya-u.ac.jp/_userdata/Oct_General_LLM.zip": (
        "Oct_General_LLM/PDF/Application Instruction and Forms_LL.M.general.Oct.2027.pdf"
    ),
}


def extract_fetched_text(page) -> str:
    if "application/pdf" not in page.content_type.lower():
        return page.body
    if page.truncated:
        raise ValueError("Incomplete PDF. No usable application calendar.")
    return _pdf_text(page.raw_bytes)


def _pdf_text(data: bytes) -> str:
    reader = PdfReader(BytesIO(data))
    return "\n".join(
        text
        for pdf_page in reader.pages
        if (text := (pdf_page.extract_text() or "").strip())
    )


def _archived_schedule(page, url: str) -> str:
    if page.truncated or page.final_url != url or page.status_code != 200:
        raise ValueError("Incomplete or redirected calendar archive")
    try:
        with ZipFile(BytesIO(page.raw_bytes)) as bundle:
            name = REVIEWED_ARCHIVE_PDFS[url]
            files = [entry for entry in bundle.infolist() if entry.filename == name]
            if len(files) != 1 or not 0 < files[0].file_size <= MAX_DOCUMENT_BYTES:
                raise ValueError("Expected a single bounded application calendar")
            with bundle.open(files[0]) as stream:
                data = stream.read(MAX_DOCUMENT_BYTES + 1)
    except (BadZipFile, RuntimeError, EOFError, ZlibError) as exc:
        raise ValueError("Unreadable application calendar archive") from exc
    if not data.startswith(b"%PDF") or len(data) != files[0].file_size:
        raise ValueError("Invalid application calendar PDF")
    return _pdf_text(data)


def evaluate_content_change(
    previous: dict | None,
    digest: str,
    fingerprint_version: int | None = None,
) -> dict:
    previous = previous or {}
    if (
        fingerprint_version is not None
        and previous.get("fingerprintVersion") != fingerprint_version
    ):
        return {
            "contentHash": digest,
            "changed": False,
            "changeDetected": False,
            "pendingContentHash": None,
            "pendingChangeCount": 0,
            "fingerprintVersion": fingerprint_version,
        }
    previous_hash = previous.get("contentHash")
    if not previous_hash or digest == previous_hash:
        result = {
            "contentHash": digest,
            "changed": False,
            "changeDetected": False,
            "pendingContentHash": None,
            "pendingChangeCount": 0,
        }
        if fingerprint_version is not None:
            result["fingerprintVersion"] = fingerprint_version
        return result

    pending_count = (
        int(previous.get("pendingChangeCount", 0)) + 1
        if previous.get("pendingContentHash") == digest
        else 1
    )
    changed = pending_count >= 2
    result = {
        "contentHash": digest if changed else previous_hash,
        "changed": changed,
        "changeDetected": True,
        "pendingContentHash": None if changed else digest,
        "pendingChangeCount": 0 if changed else pending_count,
    }
    if fingerprint_version is not None:
        result["fingerprintVersion"] = fingerprint_version
    return result


def check_university(
    university: dict,
    previous: dict | None,
    capture_evidence: bool = False,
    *,
    source_change: Callable[[dict | None, dict, str, str | None], dict] | None = None,
) -> dict:
    url = university.get("admissionsUrl") or university["homepageUrl"]
    checked_at = datetime.now(timezone.utc).isoformat()
    first_seen = (previous or {}).get("firstSeenAt", checked_at)
    previous_success = previous_success_fields(previous)
    try:
        identity = tsinghua.catalog_query_identity(url)
        records = university.get("evidenceRecords", [])
        contexts = None
        if ksu_calendar.handles(url, records):
            page, fetched_text, contexts = ksu_calendar.fetch_calendar(
                url,
                records,
                partial(fetch_page, user_agent=USER_AGENT, timeout=TIMEOUT),
            )
        elif identity:
            page = fetch_page(
                url, user_agent=USER_AGENT, timeout=TIMEOUT, accept="application/json"
            )
            if (
                page.truncated
                or page.final_url != url
                or page.content_type.split(";", 1)[0].strip().lower()
                != "application/json"
            ):
                raise ValueError("Expected a complete Tsinghua catalogue JSON response")
            fetched_text, contexts = tsinghua.monitored_schedules(
                page.body, identity, records
            )
        elif is_tudelft_masters_page(url):
            page = fetch_tudelft_html(url, fetch_page)
            media_type = page.content_type.split(";", 1)[0].strip().lower()
            if (
                media_type not in {"text/html", "application/xhtml+xml"}
                or not page.body.strip()
            ):
                raise FetchFailure(
                    "TU Delft returned no usable HTML",
                    kind="blocked",
                    status_code=page.status_code,
                )
        else:
            target = urlparse(url)
            document = target.path.lower().endswith(".pdf") or parse_qs(
                target.query
            ).get("act") == ["procFileDownload"]
            options = (
                {"max_bytes": MAX_DOCUMENT_BYTES}
                if document or url in REVIEWED_ARCHIVE_PDFS
                else {}
            )
            page = fetch_page(url, user_agent=USER_AGENT, timeout=TIMEOUT, **options)
        if url in REVIEWED_ARCHIVE_PDFS:
            fetched_text = _archived_schedule(page, url)
        elif url == usc.DESIGN_URL and records:
            if (
                page.status_code != 200
                or page.final_url != url
                or page.truncated
                or page.content_type.split(";", 1)[0].strip().lower() != "text/html"
            ):
                raise ValueError("Expected a complete USC on-campus design guide")
            fetched_text, contexts = usc.monitored_design_schedule(page.body, records)
        elif url == uestc.GUIDE_URL:
            # Image-only brochure. The transcript is bound to the exact
            # reviewed bytes, even if a future guide reuses the same URL.
            if (
                page.final_url != url
                or page.truncated
                or hashlib.sha256(page.raw_bytes).hexdigest()
                != uestc.EXPECTED_GUIDE_SHA256
            ):
                raise ValueError(
                    "UESTC brochure changed or incomplete. Review the graduate table visually."
                )
            fetched_text = (
                "UESTC Admission Guidebook for International Students. "
                "Graduate Program (printed page 03, PDF page 5). "
                f"Application Time. {uestc.GUIDE_PERIOD}"
            )
        elif contexts is None:
            fetched_text = extract_fetched_text(page)
            if url == kaist.TIMELINE_URL and records:
                contexts = kaist.monitored_timeline(page, records)
        digest = content_fingerprint(fetched_text)
        if digest == EMPTY_FINGERPRINT:
            raise ValueError("No readable content in the official source")
        signal_text = deadline_signal_text(fetched_text, max_lines=None)
        signal_hash = (
            hashlib.sha256(signal_text.encode("utf-8")).hexdigest()
            if signal_text
            else None
        )
        change = evaluate_content_change(previous, digest, FINGERPRINT_VERSION)
        if (
            source_change is not None
            and page.final_url == url
            and page.status_code == 200
            and not page.truncated
            and page.content_type.split(";", 1)[0].strip().lower() == "text/html"
        ):
            change = source_change(previous, change, fetched_text, signal_hash)
        severity = None
        if change["changed"]:
            if capture_evidence or (
                signal_hash
                and signal_hash != (previous or {}).get("deadlineSignalHash")
            ):
                severity = "deadline"
            elif re.search(
                r"\bapplication|applications|admission|admissions\b",
                extract_main_text(fetched_text),
                flags=re.IGNORECASE,
            ):
                severity = "application"
            else:
                severity = "generic"
        result = {
            "url": page.final_url,
            "checkedAt": checked_at,
            "status": "ok",
            "httpStatus": page.status_code,
            "contentType": page.content_type,
            "bytesRead": page.bytes_read,
            "truncated": page.truncated,
            **change,
            # Compare the second observation with the last *confirmed*
            # calendar, never with its identical first observation.
            "deadlineSignalHash": (
                (previous or {}).get("deadlineSignalHash")
                if change.get("pendingContentHash")
                else signal_hash
            ),
            "changeSeverity": severity,
            "firstSeenAt": first_seen,
            "lastSuccessfulAt": checked_at,
        }
        if url == uestc.GUIDE_URL:
            result["documentHash"] = uestc.EXPECTED_GUIDE_SHA256
        elif url == ksu_calendar.PAGE_URL:
            result["documentHash"] = ksu_calendar.IMAGE_SHA256
            result["documentUrl"] = ksu_calendar.IMAGE_URL
            result["pageHash"] = hashlib.sha256(page.raw_bytes).hexdigest()
        if capture_evidence and contexts is not None and (identity or records):
            result["evidenceByRecord"] = contexts
        elif capture_evidence:
            result["evidenceContext"] = evidence_context(
                fetched_text,
                university.get("evidenceDates", []),
            )
        return result
    except FetchFailure as exc:
        return {
            "url": url,
            "checkedAt": checked_at,
            "status": (
                "blocked"
                if exc.kind in {"blocked", "rate-limited"}
                else "http-error"
                if exc.status_code is not None
                else "error"
            ),
            "errorKind": exc.kind,
            "httpStatus": exc.status_code,
            "changed": False,
            "firstSeenAt": first_seen,
            "message": str(exc)[:240],
            **previous_success,
        }
    except (OSError, ValueError, PdfReadError) as exc:
        return {
            "url": url,
            "checkedAt": checked_at,
            "status": "error",
            "message": str(exc)[:240],
            "changed": False,
            "firstSeenAt": first_seen,
            **previous_success,
        }


def previous_success_fields(previous: dict | None) -> dict:
    if not previous:
        return {}
    return {
        key: previous[key]
        for key in (
            "contentHash",
            "lastSuccessfulAt",
            "fingerprintVersion",
            "deadlineSignalHash",
        )
        if previous.get(key)
    }


def monitor_universities(
    universities_path: Path = UNIVERSITIES_PATH,
    state_path: Path = MONITOR_STATE_PATH,
    workers: int = 16,
) -> dict:
    universities = read_json(universities_path)["universities"]
    old_state = read_json(state_path, {"universities": {}})
    old_entries = old_state.get("universities", {})
    results: dict[str, dict] = {}

    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as executor:
        future_map = {
            executor.submit(check_university, item, old_entries.get(item["id"])): item
            for item in universities
        }
        for future in concurrent.futures.as_completed(future_map):
            university = future_map[future]
            try:
                results[university["id"]] = future.result()
            except Exception as exc:  # Keep one unusual site from aborting the scan.
                results[university["id"]] = {
                    "url": university.get("admissionsUrl") or university["homepageUrl"],
                    "checkedAt": datetime.now(timezone.utc).isoformat(),
                    "status": "error",
                    "message": str(exc)[:240],
                    "changed": False,
                    "firstSeenAt": old_entries.get(university["id"], {}).get(
                        "firstSeenAt", datetime.now(timezone.utc).isoformat()
                    ),
                    **previous_success_fields(old_entries.get(university["id"])),
                }

    ordered = {
        item["id"]: results[item["id"]]
        for item in sorted(
            universities,
            key=lambda value: (
                value.get("qsPosition") is None,
                value.get("qsPosition") or 10_000,
                value["school"],
            ),
        )
    }
    summary = summarize_monitor_results(ordered)
    payload = {
        "meta": {
            "checkedAt": datetime.now(timezone.utc).isoformat(),
            "policy": (
                "One low-frequency request per institution per day. Changes require "
                "review and do not automatically create deadlines."
            ),
            "summary": summary,
        },
        "universities": ordered,
    }
    write_json(state_path, payload)
    return summary


def summarize_monitor_results(results: dict[str, dict]) -> dict[str, int]:
    return {
        "total": len(results),
        "ok": sum(item["status"] == "ok" for item in results.values()),
        "changed": sum(item.get("changed", False) for item in results.values()),
        "blocked": sum(item["status"] == "blocked" for item in results.values()),
        "errors": sum(
            item["status"] in {"error", "http-error"} for item in results.values()
        ),
    }


def print_summary(summary: dict[str, int]) -> None:
    print(json.dumps(summary, ensure_ascii=False), flush=True)
