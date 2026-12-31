from __future__ import annotations

import hashlib
import json
import re
from datetime import date

from bs4 import BeautifulSoup

NOISE_SELECTOR = ",".join(
    (
        "script",
        "style",
        "noscript",
        "svg",
        "nav",
        "header",
        "footer",
        "aside",
        "[aria-hidden='true']",
        "[class*='cookie' i]",
        "[id*='cookie' i]",
        "[class*='consent' i]",
        "[id*='consent' i]",
        "[class*='breadcrumb' i]",
        "[aria-label*='breadcrumb' i]",
    )
)
DATE_PATTERN = re.compile(
    r"\b\d{1,2}\s+(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|"
    r"may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|"
    r"nov(?:ember)?|dec(?:ember)?)\.?,?\s+20\d{2}\b|"
    r"\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|"
    r"jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|"
    r"dec(?:ember)?)\.?\s+\d{1,2},?\s+20\d{2}\b|"
    r"\b20\d{2}-\d{2}-\d{2}\b|"
    r"20\d{2}年\d{1,2}月\d{1,2}日",
    flags=re.IGNORECASE,
)
MONTH_TOKENS = (
    ("january", "jan"),
    ("february", "feb"),
    ("march", "mar"),
    ("april", "apr"),
    ("may", "may"),
    ("june", "jun"),
    ("july", "jul"),
    ("august", "aug"),
    ("september", "sep", "sept"),
    ("october", "oct"),
    ("november", "nov"),
    ("december", "dec"),
)


def _course_article(soup, article):
    """Retain a unique course heading and deadline outside the article."""
    banners = soup.select("section.course__hero")
    if len(banners) != 1 or len(soup.select("article")) != 1:
        return article, "article"
    banner = banners[0]
    if (
        article.find_previous("section", class_="course__hero") is not banner
        or banner in article.parents
    ):
        return article, "article"
    heading = banner.find("h1")
    deadlines = banner.select(".application-deadline")
    if not heading or not deadlines:
        return article, "article"
    combined = soup.new_tag("div")
    for node in (heading, *deadlines, article):
        combined.append(node)
    return combined, "section.course__hero, article"


def _retain_uva_deadlines(soup):
    """Keep the international admissions panel, never unrelated Nuxt data."""
    scripts = soup.select('script#__NUXT_DATA__[type="application/json"]')
    if len(scripts) != 1 or not soup.main or not soup.title:
        return
    title = soup.title.get_text(strip=True)
    if not (
        title.startswith("Application and admission - ")
        and title.endswith(" - University of Amsterdam")
    ):
        return
    try:
        data = json.loads(scripts[0].string or "")
    except (ValueError, RecursionError):
        return
    if not isinstance(data, list):
        return
    labels = [" ".join(x.split()) for x in data if isinstance(x, str)]
    if not any(
        x.endswith(
            "/application-and-admission/international-prior-education-foldout-menu"
        )
        for x in labels
    ):
        return
    starts = [
        i for i, x in enumerate(labels) if x.startswith("Applying is possible from ")
    ]
    end = "Deadline with a UvA Scholarship"
    if len(starts) != 1 or labels.count(end) != 1:
        return
    panel = labels[starts[0] : labels.index(end)]
    if not panel or len(panel) > 64:
        return
    # Plain text and rich table cells are both interned strings. Skip internal
    # identifiers, volatile component keys and the following scholarship rules.
    words = [x for x in panel if " " in x]
    if all(
        any(x.startswith(prefix) for x in words)
        for prefix in ("EU/EEA students", "Non-EU/EEA students")
    ):
        soup.main.append(" ".join(words))


def _retain_catalogue_tabs(soup):
    # The JHU catalogue initially hides every tab, including admissions.
    # Keep the two panels linked by the tab controls, never hidden descendants.
    pages = soup.select("main#contentarea")
    if (
        len(pages) != 1
        or not soup.title
        or not soup.title.get_text(strip=True).endswith(
            "Johns Hopkins University Academic Catalogue"
        )
    ):
        return
    main = pages[0]
    for name in ("text", "admissiontext"):
        panels = main.select(
            f'div#{name}container[role=tabpanel][aria-labelledby="{name}tab"]'
        )
        tabs = main.select(f'[role=tab][aria-controls="{name}container"]')
        if len(tabs) == len(panels) == 1:
            panels[0].attrs.pop("aria-hidden", None)
    headings = soup.select("header#header .page-title h1")
    if len(headings) == 1:
        main.insert(0, headings[0])


def _main_node(raw_html: str):
    soup = BeautifulSoup(raw_html, "html.parser")
    # Gravity Forms rotates the label of a hidden validation field. Ignore
    # only this boilerplate, never a form, a visible label or a dated notice.
    if "gfield--type-honeypot" in raw_html:
        for field in soup.select(".gfield--type-honeypot.gform_validation_container"):
            if re.fullmatch(
                r"(?:Name|Email|Phone|Company|Comments|Website|Address|URL) "
                r"This field is for validation purposes and should be left unchanged\.",
                " ".join(field.stripped_strings),
            ):
                field.decompose()
    if "Applying is possible from " in raw_html:
        _retain_uva_deadlines(soup)
    if "Johns Hopkins University Academic Catalogue" in raw_html:
        _retain_catalogue_tabs(soup)
    for node in soup.select(NOISE_SELECTOR):
        # A page-wide class such as "no-breadcrumbs" isn't a navigation widget.
        if (
            node.name not in {"html", "body", "main"}
            or node.get("aria-hidden") == "true"
        ):
            node.decompose()
    # Rice's programme view renders the schedule client-side. Keep the raw
    # columns, including empty cells, without inferring a round or a date.
    if "rgps-dl" in raw_html:
        for panel in soup.select("div#rgps-dl[data-key][data-terms]"):
            if re.fullmatch(r"P[0-9]+", panel["data-key"]):
                for term in panel["data-terms"].split("|"):
                    if term.strip():
                        panel.append(
                            f"Application deadlines {panel['data-key']} {term}"
                        )
    # A hero article or a client-side placeholder can be empty even
    # when admissions guidance is present elsewhere on the same page.
    for selector in ("main", "article", "[role=main]"):
        root = soup.select_one(selector)
        if root is not None and next(root.stripped_strings, None):
            if selector == "article":
                return _course_article(soup, root)
            return root, selector
    return (soup.body, "body") if soup.body is not None else (soup, "document")


def extract_main_content(raw_html: str) -> tuple[str, str]:
    root, selector = _main_node(raw_html)
    lines = [
        re.sub(r"\s+", " ", line).strip()
        for line in root.get_text("\n", strip=True).splitlines()
    ]
    return "\n".join(line for line in lines if line), selector


def extract_main_text(raw_html: str) -> str:
    return extract_main_content(raw_html)[0]


def content_fingerprint(raw_html: str) -> str:
    normalized = re.sub(r"\s+", " ", extract_main_text(raw_html)).strip().lower()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def text_contains_target_date(text: str, target: date) -> bool:
    # Keep each date together. A day, month and year in three separate
    # rounds must never replace an existing evidence snapshot.
    month = "(?:" + "|".join(MONTH_TOKENS[target.month - 1]) + r")\.?"
    day = rf"0?{target.day}(?:st|nd|rd|th)?"
    return bool(
        re.search(
            rf"\b(?:{month}\s+{day}|{day}\s+{month}),?\s+{target.year}\b"
            rf"|(?<!\d){target.year}\s*年\s*0?{target.month}\s*月\s*0?{target.day}\s*日"
            rf"|(?<!\d){target.isoformat()}(?!\d)",
            text,
            re.IGNORECASE,
        )
    )


def evidence_matches_target_dates(
    excerpt: str,
    target_dates: list[str],
) -> bool:
    return all(
        text_contains_target_date(excerpt, date.fromisoformat(value))
        for value in target_dates
    )


def evidence_excerpt(
    raw_html: str,
    target_dates: list[str] | None = None,
    max_chars: int = 650,
) -> str:
    lines = extract_main_text(raw_html).splitlines()
    parsed_targets = [date.fromisoformat(value) for value in target_dates or []]
    scored: list[tuple[int, int, bool, bool]] = []
    for index, line in enumerate(lines):
        lowered = line.lower()
        score = 0
        target_match = False
        semantic_match = False
        for target in parsed_targets:
            if text_contains_target_date(line, target):
                score += 20
                target_match = True
        if DATE_PATTERN.search(line):
            score += 8
        if re.search(r"\bdeadline|deadlines\b|申请时间|截止", lowered):
            score += 6
            semantic_match = True
        if re.search(r"\bclosed|closing|closes|re-open|reopen\b", lowered):
            score += 5
            semantic_match = True
        if re.search(r"\bopen|opens|opening\b", lowered):
            score += 3
            semantic_match = True
        if re.search(r"\bapplication|applications|admission|admissions\b", lowered):
            score += 1
        if score:
            scored.append((score, index, target_match, semantic_match))

    target_indexes = {index for _, index, target, _ in scored if target}
    semantic = [
        (score, index)
        for score, index, target, semantic_match in scored
        if not target and semantic_match and score >= 4
    ]
    selected_indexes = set(target_indexes)
    selected_indexes.update(index for _, index in sorted(semantic, reverse=True)[:3])
    if not selected_indexes:
        selected_indexes.update(
            index for _, index, _, _ in sorted(scored, reverse=True)[:5]
        )

    selected: list[str] = []
    length = 0
    for index in sorted(selected_indexes):
        line = lines[index]
        addition = len(line) + (1 if selected else 0)
        if selected and length + addition > max_chars:
            break
        selected.append(line[:max_chars] if not selected else line)
        length += addition
    return "\n".join(selected)[:max_chars]


def evidence_context(
    raw_html: str,
    target_dates: list[str] | None = None,
    max_chars: int = 650,
) -> dict[str, str]:
    text, selector = extract_main_content(raw_html)
    lines = text.splitlines()
    excerpt = evidence_excerpt(raw_html, target_dates, max_chars)
    matched = excerpt.splitlines()[0] if excerpt else ""
    try:
        index = lines.index(matched)
    except ValueError:
        index = -1
    return {
        "excerpt": excerpt,
        "contentSelector": selector,
        "matchedTextBefore": lines[index - 1] if index > 0 else "",
        "matchedText": matched,
        "matchedTextAfter": (lines[index + 1] if 0 <= index < len(lines) - 1 else ""),
    }


def deadline_signal_text(raw_html: str, max_lines: int | None = 20) -> str:
    root, _ = _main_node(raw_html)
    # Preserve the scope and order of date cells, even for calendars with
    # no published year. This signal is for review, never date evidence.
    for table in root.find_all("table"):
        if table.find("table"):
            continue
        rows = [
            " | ".join(
                " ".join(cell.stripped_strings)
                for cell in tr.find_all(["td", "th"], recursive=False)
            )
            for tr in table.find_all("tr")
        ]
        if any(
            re.search(
                r"\b(?:deadlines?|applications? (?:open|close)s?)\b|申请时间|截止",
                row,
                re.I,
            )
            for row in rows[:3]
        ):
            table.replace_with(
                "\n".join("Deadline table: " + row for row in rows if row.strip())
            )
    lines = [
        re.sub(r"\s+", " ", line).strip()
        for line in root.get_text("\n", strip=True).splitlines()
    ]
    selected = [
        line
        for line in lines
        if DATE_PATTERN.search(line)
        or re.search(
            r"\bdeadline|deadlines|closing|closes|opening|opens\b|申请时间|截止",
            line,
            flags=re.IGNORECASE,
        )
    ]
    return "\n".join(selected if max_lines is None else selected[:max_lines])
