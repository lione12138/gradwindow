"""Compare UBC programme pages without their rotating Vancouver promotion."""

from __future__ import annotations

import hashlib
import json
import re

from .content import _main_node
from .programme_adapters.ubc import CATALOG_URL, UNIVERSITY_ID

# Exact campus promotion text reviewed on 2026-12-26 and 2026-12-27.
# A new variant, even one extra sentence, stays in the monitored page.
_PROMOTIONS = frozenset(
    {
        "3e460c704faea4cf2dde5261044ce6ae7596523ddb34003da53cf3a59c7d8356",
        "4359eb14d338e3a8d63638c6df6ee391632d353f3d81df410461bb57f0e5238b",
        "522e773d059a1e9c2174f9c2062c907a0ae4a26ea0fec319bc42077be41adc67",
        "54b2602290d2961e6d51a0d2b2e1f1652ebc97f0a8d0e9ca25cd883434f6c8f6",
        "7115dda41175ab15d7f72d55de93276f5c548da800a578f36a3d25a1da225f52",
        "87a122362cbd222737e4811f580a8ab82cec6c87a69e2b82ca0a60d746914b97",
        "db705b44f88b3d14aa5cbce616bb1743ccb6c24ffd281b5df5b641c3f6db6268",
        "ebb098cccf717847b5a84e9c81fe69e42079a1ba4dcececd5bd81d48b953f653",
        "f0054bd9a3440f518bf4df54ff59e4a286b64e4f6155a2678e6286cb95fff293",
    }
)


def is_ubc_programme_source(url: str, records: list[dict]) -> bool:
    return bool(re.fullmatch(re.escape(CATALOG_URL) + r"/[a-z0-9-]+", url)) and all(
        record["universityId"] == UNIVERSITY_ID for record in records
    )


def _review_hash(html: str, signal_hash: str | None) -> str | None:
    main, selector = _main_node(html)
    if selector != "main":
        return None
    schedules = main.select(".view-gps-sits-ipo")
    if not any(
        "Application Open Date" in x.get_text(" ", strip=True) for x in schedules
    ) and "Applications are not being accepted" not in main.get_text(" ", strip=True):
        return None
    for banner in main.select(".view-gps-block-groups.view-display-id-block_6"):
        if not banner.select_one(".block-content--type-bottom-hero-image-full-width"):
            continue
        text = " ".join(banner.get_text(" ", strip=True).split())
        if hashlib.sha256(text.encode()).hexdigest() in _PROMOTIONS:
            banner.decompose()
    # Keep all other text (including exceptions outside the calendar), the
    # official deadline signal, every intake row and the application links.
    data = [
        signal_hash,
        list(main.stripped_strings),
        [
            [list(row.stripped_strings) for row in schedule.select(".views-row, tr")]
            for schedule in schedules
        ],
        [a["href"] for a in main.select(".view-gps-sits-ipo a[href]")],
    ]
    return hashlib.sha256(json.dumps(data).encode()).hexdigest()


def ubc_source_change(
    previous: dict | None, change: dict, html: str, signal_hash: str | None
) -> dict:
    """Require two observations of a change while retaining real page hashes."""
    current = _review_hash(html, signal_hash)
    if not current:
        return change
    old = previous or {}
    baseline = old.get("ubcReviewHash")
    digest = change.get("pendingContentHash") or change["contentHash"]
    if not old.get("contentHash") or old.get("fingerprintVersion") != change.get(
        "fingerprintVersion"
    ):
        return {**change, "ubcReviewHash": current}

    # Older snapshots lack a scoped hash. Never infer agreement from dates
    # alone, even if the new page appears to differ only in its promotion.
    if baseline == current and old.get("deadlineSignalHash") == signal_hash:
        changed = False
    elif change["changed"] or (
        old.get("pendingContentHash") and old.get("pendingUbcReviewHash") == current
    ):
        changed = True
    elif change.get("pendingContentHash") or baseline:
        return {
            **change,
            "contentHash": old["contentHash"],
            "changeDetected": True,
            "pendingContentHash": digest,
            "pendingChangeCount": 1,
            "ubcReviewHash": baseline,
            "pendingUbcReviewHash": current,
        }
    else:
        return {**change, "ubcReviewHash": current}

    return {
        **change,
        "contentHash": digest,
        "changed": changed,
        "changeDetected": changed,
        "pendingContentHash": None,
        "pendingChangeCount": 0,
        "ubcReviewHash": current,
    }
