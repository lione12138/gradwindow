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
# The reviewed Drupal article can also be served with different asset metadata.
# Pin both its complete markup and all page text to catch corrections elsewhere.
ARTICLE_SHA256 = "04aaaa24d472a69994ca3c6de700c7401d4325618e8221e55d8cc5ddc97baa5c"
TEXT_SHA256 = "7abc7f08e058b7749c062f0d0a1935b54f39168c1bdf2104b737efc5c172bdf8"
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


def _complete(page: FetchedPage, url: str, media: str) -> bool:
    return (
        page.status_code == 200
        and page.final_url == url
        and not page.truncated
        and page.bytes_read == len(page.raw_bytes)
        and page.content_type.partition(";")[0].strip().lower() == media
    )


def _reviewed_html(raw: bytes, soup: BeautifulSoup) -> bool:
    if sha256(raw).hexdigest() == PAGE_SHA256:
        return True
    if (
        not raw.rstrip().endswith(b"</html>")
        or raw.count(b"<article") != 1
        or raw.count(b"</article>") != 1
        or len(soup.select("article")) != 1
    ):
        return False
    article = raw[
        raw.index(b"<article") : raw.index(b"</article>") + len(b"</article>")
    ]
    text = " ".join(soup.stripped_strings)
    return (
        sha256(article).hexdigest() == ARTICLE_SHA256
        and sha256(text.encode()).hexdigest() == TEXT_SHA256
    )


def fetch_calendar(
    url: str, records: list[dict], fetch
) -> tuple[FetchedPage, str, dict]:
    if url != PAGE_URL:
        raise ValueError(f"KSU calendar page URL changed. {_REVIEW}")
    try:
        page = fetch(PAGE_URL)
        if not _complete(page, PAGE_URL, "text/html"):
            raise ValueError(f"KSU admissions page changed or incomplete. {_REVIEW}")
        # The image lives in a header which the general text extractor strips.
        soup = BeautifulSoup(page.raw_bytes.decode("utf-8"), "html.parser")
        if not _reviewed_html(page.raw_bytes, soup):
            raise ValueError(f"KSU calendar article or text changed. {_REVIEW}")
        images = soup.select(_SELECTOR)
        if len(images) != 1 or images[0].get("src") != IMAGE_PATH:
            raise ValueError(f"KSU calendar image missing or ambiguous. {_REVIEW}")
        # Fetch the reviewed URL only. Never request a replacement found in HTML.
        image = fetch(IMAGE_URL, accept="image/jpeg")
        if (
            not _complete(image, IMAGE_URL, "image/jpeg")
            or sha256(image.raw_bytes).hexdigest() != IMAGE_SHA256
        ):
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
