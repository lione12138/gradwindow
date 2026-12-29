"""Conservative title matches for the subject comparison pages."""

import re
import unicodedata

TOPICS: dict[str, str] = {
    "artificial-intelligence": "Artificial Intelligence",
    "business-analytics": "Business Analytics",
    "computer-science": "Computer Science",
    "data-science": "Data Science",
    "economics": "Economics",
    "finance": "Finance",
    "mechanical-engineering": "Mechanical Engineering",
    "public-health": "Public Health",
}

_BY_TITLE = {title.casefold(): slug for slug, title in TOPICS.items()}
_DEGREE = r"(?:msc|m\.sc\.|ma|ms|mphil|mph|mfin|meng|masc)"
_PREFIX = re.compile(
    rf"^(?:{_DEGREE}(?: in)? |master(?:'s)?(?: of (?:science|engineering|"
    r"applied science|arts)| programme)?(?: in| of)? )"
)
_SUFFIX = re.compile(
    rf"(?:,? {_DEGREE}| - master's programme| \((?:{_DEGREE}|online|on campus|"
    r"english-taught|chinese-taught|professional)\))+$"
)


def topic_for_programme(name: str) -> str | None:
    """Require the whole remaining title, excluding joint subjects and tracks."""
    title = unicodedata.normalize("NFKC", name).casefold().replace("’", "'")
    title = _PREFIX.sub("", " ".join(title.split()))
    return _BY_TITLE.get(_SUFFIX.sub("", title))
