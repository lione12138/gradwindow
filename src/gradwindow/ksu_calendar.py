"""Visually reviewed King Saud University graduate calendar for 1449 AH."""

from __future__ import annotations

from hashlib import sha256
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from .http_client import FetchedPage, FetchFailure

PAGE_URL = "https://graduatestudies.ksu.edu.sa/ar/node/2058"
IMAGE_PATH = (
    "/sites/graduatestudies.ksu.edu.sa/files/inline-images/"
    "%D8%A8%D8%AF%D8%A1%20%D8%A7%D9%84%D8%AA%D9%82%D8%AF%D9%8A%D9%85"
    "%20%D9%85%D9%86%D8%B5%D8%A9%20x.jpeg"
)
IMAGE_URL = urljoin(PAGE_URL, IMAGE_PATH)
PAGE_SHA256 = "db23daf588f422cb9edad561a7cc76c22ae7ad8843b39f5e32daf7e1745ddb3a"
IMAGE_SHA256 = "56ff517d372d1b36c307686bf78ef33b10da2772dc7f44ceca628f52b81a3d6a"
_SELECTOR = "article .field--name-body img"
_REVIEW = "Review the KSU graduate admissions calendar visually."

# Transcribed from the reviewed image. The right panel opens both routes.
# Never use monitored records to construct the evidence for their own dates.
_OPENING = "2026-12-08"
_ROUTES = {
    "ksu-regular-masters-intake": (
        "Regular master’s programmes offered in this cycle",
        "2027-02-02",
        "الثلاثاء 2027/2/2 م انتهاء فترة التقديم للبرامج الاعتيادية",
    ),
    "ksu-executive-continuing-masters-intake": (
        "Executive and continuing education master’s programmes offered in this cycle",
        "2026-12-29",
        "الثلاثاء 2026/12/29 م انتهاء فترة التقديم لبرامج الماجستير (التنفيذي والمستمر)",
    ),
}


def handles(url: str, records: list[dict]) -> bool:
    return url == PAGE_URL or any(r.get("scopeId") in _ROUTES for r in records)


def _verified(page: FetchedPage, url: str, media: str, digest: str) -> bool:
    return (
        page.status_code == 200
        and page.final_url == url
        and not page.truncated
        and page.bytes_read == len(page.raw_bytes)
        and page.content_type.partition(";")[0].strip().lower() == media
        and sha256(page.raw_bytes).hexdigest() == digest
    )


def fetch_calendar(
    url: str, records: list[dict], fetch
) -> tuple[FetchedPage, str, dict]:
    if url != PAGE_URL:
        raise ValueError(f"KSU calendar page URL changed. {_REVIEW}")
    try:
        page = fetch(PAGE_URL)
        if not _verified(page, PAGE_URL, "text/html", PAGE_SHA256):
            raise ValueError(f"KSU admissions page changed or incomplete. {_REVIEW}")
        # The image lives in a header which the general text extractor strips.
        soup = BeautifulSoup(page.raw_bytes.decode("utf-8"), "html.parser")
        images = soup.select(_SELECTOR)
        if len(images) != 1 or images[0].get("src") != IMAGE_PATH:
            raise ValueError(f"KSU calendar image missing or ambiguous. {_REVIEW}")
        # Fetch the reviewed URL only. Never request a replacement found in HTML.
        image = fetch(IMAGE_URL, accept="image/jpeg")
        if not _verified(image, IMAGE_URL, "image/jpeg", IMAGE_SHA256):
            raise ValueError(f"KSU calendar image changed or incomplete. {_REVIEW}")
    except (FetchFailure, OSError) as exc:
        raise ValueError(f"KSU calendar fetch failed. {_REVIEW} {exc}") from exc

    lines = {
        scope: (
            f"KSU 2027/28 (1449 AH). {name}. "
            f"Applications open {_OPENING}. Application deadline {closing}. "
            f"2027 - 2028 م / 1449 هـ … الثلاثاء 2026/12/8 م إتاحة التقديم على جميع برامج الدراسات العليا … {text}"
        )
        for scope, (name, closing, text) in _ROUTES.items()
    }
    contexts = {}
    for row in records:
        scope = row.get("scopeId")
        if (
            scope not in _ROUTES
            or row.get("universityId") != "king-saud-university"
            or row.get("sourceUrl") != PAGE_URL
            or row.get("scopeType") != "programme-group"
            or row.get("intake") != "Academic year 2027/28"
            or row.get("round") != "Application deadline"
            or row.get("applicantCategories") != ["all"]
            or row.get("opensAt") != _OPENING
            or row.get("closesAt") != _ROUTES[scope][1]
            or row.get("deadlineSemantics", "on") != "on"
        ):
            raise ValueError(f"KSU calendar scope or dates do not match. {_REVIEW}")
        contexts[row["id"]] = {
            "contentSelector": _SELECTOR,
            "excerpt": lines[scope],
            "matchedText": lines[scope],
            "matchedTextBefore": "",
            "matchedTextAfter": "",
        }
    return page, "\n".join(lines.values()), contexts
