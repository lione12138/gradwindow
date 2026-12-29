"""Conservative title matches for the subject comparison pages."""

import re
import unicodedata

# Keep public paths stable. An area groups related degrees for navigation only.
SUBJECT_AREAS = {
    "computing": (
        "Computing & data",
        {
            "advanced-computer-science": "Advanced Computer Science",
            "artificial-intelligence": "Artificial Intelligence",
            "bioinformatics": "Bioinformatics",
            "computer-science": "Computer Science",
            "cybersecurity": "Cybersecurity",
            "data-science": "Data Science",
        },
    ),
    "business": (
        "Business & economics",
        {
            "accounting": "Accounting",
            "accounting-and-finance": "Accounting and Finance",
            "applied-economics": "Applied Economics",
            "business-analytics": "Business Analytics",
            "economics": "Economics",
            "economics-and-data-science": "Economics and Data Science",
            "finance": "Finance",
            "financial-economics": "Financial Economics",
            "financial-technology": "Financial Technology",
            "human-resource-management": "Human Resource Management",
            "international-business": "International Business",
            "management": "Management",
            "marketing": "Marketing",
        },
    ),
    "engineering": (
        "Engineering & design",
        {
            "advanced-chemical-engineering": "Advanced Chemical Engineering",
            "architecture": "Architecture",
            "biomedical-engineering": "Biomedical Engineering",
            "chemical-engineering": "Chemical Engineering",
            "civil-engineering": "Civil Engineering",
            "electrical-engineering": "Electrical Engineering",
            "industrial-design": "Industrial Design",
            "landscape-architecture": "Landscape Architecture",
            "materials-engineering": "Materials Engineering",
            "materials-science-and-engineering": "Materials Science and Engineering",
            "mechanical-engineering": "Mechanical Engineering",
        },
    ),
    "science": (
        "Science & mathematics",
        {
            "applied-mathematics": "Applied Mathematics",
            "biology": "Biology",
            "biostatistics": "Biostatistics",
            "biotechnology": "Biotechnology",
            "chemistry": "Chemistry",
            "mathematics": "Mathematics",
            "physics": "Physics",
            "statistics": "Statistics",
        },
    ),
    "health": (
        "Health & medicine",
        {
            "biomedical-sciences": "Biomedical Sciences",
            "neuroscience": "Neuroscience",
            "nursing": "Nursing",
            "pharmaceutical-sciences": "Pharmaceutical Sciences",
            "public-health": "Public Health",
        },
    ),
    "society": (
        "Society & policy",
        {
            "applied-psychology": "Applied Psychology",
            "international-relations": "International Relations",
            "public-administration": "Public Administration",
            "public-policy": "Public Policy",
            "social-work": "Social Work",
            "sociology": "Sociology",
        },
    ),
    "humanities": (
        "Humanities & education",
        {
            "archaeology": "Archaeology",
            "digital-humanities": "Digital Humanities",
            "education": "Education",
            "english-studies": "English Studies",
            "history": "History",
            "linguistics": "Linguistics",
            "philosophy": "Philosophy",
            "tesol": "Teaching English to Speakers of Other Languages",
            "world-history": "World History",
        },
    ),
}
TOPICS = {
    slug: name for _, topics in SUBJECT_AREAS.values() for slug, name in topics.items()
}

_BY_TITLE = {title.casefold(): slug for slug, title in TOPICS.items()}
# Exact variants observed in verified titles. Never discard arbitrary
# parenthesized text: it may identify a different subject or specialisation.
_BY_TITLE.update(
    {
        "architecture march": "architecture",
        "architecture (march)": "architecture",
        "architecture - m.arch.": "architecture",
        "artificial intelligence (ai)": "artificial-intelligence",
        "artificial intelligence (msai)": "artificial-intelligence",
        "(biomedical engineering)": "biomedical-engineering",
        "computer science (mcs) degree": "computer-science",
        "computer science (mcs) degree, online program": "computer-science",
        "cyber security": "cybersecurity",
        "data science (msds)": "data-science",
        "data science (mds)": "data-science",
        "data science (mds) degree": "data-science",
        "data science (mds) degree, online program": "data-science",
        "landscape architecture mla": "landscape-architecture",
        "public policy (mpp)": "public-policy",
        "social work msw": "social-work",
    }
)
_DEGREE = r"(?:msc|m\.sc\.|ma|m\.a\.|ms|mphil|mph|mfin|meng|masc)"
_PREFIX = re.compile(
    rf"^(?:{_DEGREE}(?: in)? |master(?:'s)?(?: of (?:science|engineering|"
    r"applied science|arts)| programme)?(?: in| of)? )"
)
_SUFFIX = re.compile(
    rf"(?:,? {_DEGREE}| - master's programme| \((?:{_DEGREE}|online|on campus|"
    r"english-taught|chinese-taught|professional)\))+$"
)


def topic_for_programme(name: str) -> str | None:
    """Match a complete title once. Never split a combined title across topics."""
    title = unicodedata.normalize("NFKC", name).casefold().replace("’", "'")
    title = _PREFIX.sub("", " ".join(title.split()))
    return _BY_TITLE.get(_SUFFIX.sub("", title))
