from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from io import BytesIO
from urllib.parse import urlparse

import pdfplumber

from ..http_client import DEFAULT_USER_AGENT, fetch_page

_TITLE = re.compile(
    r"SJTU\s+(?P<year>20\d{2})\s+Master Programs in "
    r"(?P<language>Chinese|English) for International Students",
    re.IGNORECASE,
)
_SCHOOL_CODE = re.compile(r"\d{3}")
_MAJOR_CODE = re.compile(r"(?:0[1-9]|1[0-4])\d[0-9A-Z]{3}")
_CJK = re.compile(r"[\u3400-\u9fff]")


@dataclass(slots=True)
class CatalogueRow:
    school_code: str
    faculty: str
    major_code: str
    name: str
    variant: str | None = None


def fetch_catalogue_rows(
    url: str, *, expected_year: int, expected_language: str | None = None
) -> list[CatalogueRow]:
    page = fetch_page(
        url,
        user_agent=DEFAULT_USER_AGENT,
        timeout=30,
        max_bytes=8_000_000,
        accept="application/pdf,*/*;q=0.8",
    )
    if (
        not is_official_pdf(page.final_url)
        or page.truncated
        or not page.raw_bytes.startswith(b"%PDF-")
    ):
        raise ValueError("SJTU catalogue did not return its complete official PDF")

    with pdfplumber.open(BytesIO(page.raw_bytes)) as pdf:
        if not 1 <= len(pdf.pages) <= 40:
            raise ValueError("SJTU catalogue has an unexpected PDF page count")
        heading = " ".join(
            (pdf.pages[0].extract_text(x_tolerance=0.5) or "").splitlines()[:4]
        )
        title = _TITLE.search(heading)
        if (
            title is None
            or int(title["year"]) != expected_year
            or (
                expected_language is not None
                and title["language"].lower() != expected_language
            )
        ):
            raise ValueError("SJTU catalogue title did not match the guide")

        tables = []
        for number, pdf_page in enumerate(pdf.pages, start=1):
            text = pdf_page.extract_text(x_tolerance=0.5) or ""
            if not re.search(rf"(?m)^{number}\s*/\s*{len(pdf.pages)}\s*$", text):
                raise ValueError(f"SJTU catalogue page {number} has an invalid footer")
            page_tables = pdf_page.extract_tables({"text_x_tolerance": 0.5})
            if len(page_tables) != 1:
                raise ValueError(f"SJTU catalogue page {number} has an unexpected grid")
            tables.append(page_tables[0])
        return _programme_rows(tables)


def _programme_rows(pages: Iterable[list[list[str | None]]]) -> list[CatalogueRow]:
    rows: list[CatalogueRow] = []
    faculties: dict[str, str] = {}
    school_code = ""
    for table in pages:
        for index, row in enumerate(table):
            if len(row) != 9:
                raise ValueError("SJTU catalogue must have nine table columns")
            school, faculty, major, name, _, direction, *_ = map(_normalise, row)
            if "Major Code" in major and "Major Name" in name:
                continue
            if school:
                if not _SCHOOL_CODE.fullmatch(school):
                    raise ValueError(f"SJTU catalogue has invalid school code {school}")
                school_code = school
                faculties[school] = _english(faculty)
            elif faculty:
                if index != 0 or not school_code:
                    raise ValueError(
                        "SJTU catalogue has an unmatched faculty continuation"
                    )
                faculties[school_code] = f"{faculties[school_code]} {_english(faculty)}"

            if not major and name:
                if not rows or school or rows[-1].school_code != school_code:
                    raise ValueError(
                        "SJTU catalogue has an unmatched major continuation"
                    )
                if _CJK.search(name):
                    # A new bilingual title in a merged code cell shares the preceding code.
                    major = rows[-1].major_code
                elif index == 0:
                    rows[-1].name = f"{rows[-1].name} {_english(name)}".strip()
                else:
                    raise ValueError(
                        "SJTU catalogue has an unexpected major continuation"
                    )
            if major:
                if not school_code or not _MAJOR_CODE.fullmatch(major) or not name:
                    raise ValueError(f"SJTU catalogue has invalid major {major}")
                rows.append(
                    CatalogueRow(
                        school_code, "", major, _english(name), _variant(direction)
                    )
                )

    routes = Counter((row.school_code, row.major_code, row.name) for row in rows)
    for row in rows:
        row.faculty = faculties[row.school_code].strip()
        if not row.faculty or not row.name:
            raise ValueError(
                f"SJTU catalogue has an incomplete title for {row.major_code}"
            )
        if (
            row.variant == "Full-time"
            and routes[row.school_code, row.major_code, row.name] == 1
        ):
            row.variant = None
    if len({(r.school_code, r.major_code, r.name, r.variant) for r in rows}) != len(
        rows
    ):
        raise ValueError("SJTU catalogue contains duplicate programme rows")
    return rows


def _variant(direction: str) -> str | None:
    if "CLGO Program" in direction:
        return "CLGO Full-time"
    if direction.startswith("Part-time"):
        return "Part-time"
    if direction == "Full-time":
        return "Full-time"
    return None


def _english(text: str) -> str:
    start = re.search(r"[A-Za-z]", text)
    if start is None:
        return ""
    text = text[start.start() :]
    return re.sub(r"^(?:MBA|EMBA)\)\s*(?=Master\b)", "", text)


def _normalise(cell: str | None) -> str:
    return " ".join(unicodedata.normalize("NFKC", cell or "").split())


def is_official_pdf(url: str) -> bool:
    parsed = urlparse(url)
    host = parsed.hostname or ""
    return (
        parsed.scheme == "https"
        and (host == "sjtu.edu.cn" or host.endswith(".sjtu.edu.cn"))
        and parsed.path.lower().endswith(".pdf")
    )
