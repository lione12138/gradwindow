import pytest

from gradwindow.subject_topics import SUBJECT_AREAS, TOPICS, topic_for_programme


def test_all_subjects_match_their_display_names() -> None:
    assert sum(len(topics) for _, topics in SUBJECT_AREAS.values()) == len(TOPICS)
    assert {topic_for_programme(title) for title in TOPICS.values()} == set(TOPICS)


@pytest.mark.parametrize(
    ("name", "slug"),
    [
        ("Master of Science in Artificial Intelligence", "artificial-intelligence"),
        ("Business Analytics MSc (on campus)", "business-analytics"),
        ("Master’s Programme in Computer Science", "computer-science"),
        ("  MSc IN\tData\u00a0Science ", "data-science"),
        ("Master of Arts in Economics (MA)", "economics"),
        ("MPhil in Finance", "finance"),
        (
            "Mechanical Engineering （Professional） (English-taught)",
            "mechanical-engineering",
        ),
        ("Public Health - Master's Programme", "public-health"),
        ("Cyber Security MSc", "cybersecurity"),
        ("MSc in Cybersecurity", "cybersecurity"),
        ("MSc Economics and Data Science", "economics-and-data-science"),
        ("MSc Accounting and Finance", "accounting-and-finance"),
        ("MSc Advanced Computer Science", "advanced-computer-science"),
        ("Master of Architecture (MArch)", "architecture"),
        ("Landscape Architecture MLA", "landscape-architecture"),
        ("History (M.A.)", "history"),
        ("MSc (Biomedical Engineering)", "biomedical-engineering"),
        ("Public Policy (MPP)", "public-policy"),
        ("Social Work MSW", "social-work"),
        ("Master of Artificial Intelligence (MSAI)", "artificial-intelligence"),
        ("Computer Science (MCS) Degree, Online Program", "computer-science"),
        ("Data Science (MDS) Degree, Online Program", "data-science"),
        ("Data Science (MSDS)", "data-science"),
        ("MA in Teaching English to Speakers of Other Languages", "tesol"),
    ],
)
def test_explicit_degree_titles(name: str, slug: str) -> None:
    assert topic_for_programme(name) == slug


@pytest.mark.parametrize(
    "name",
    [
        "",
        "MSc",
        "AI",
        "MSc Data Science & Artificial Intelligence",
        "Economics and Finance MSc",
        "MSc Statistics (Data Science)",
        "Law and Finance MSc",
        "Master of Science in Computer Science Engineering",
        "MSc Business Analytics and Innovation",
        "Medical Machines（ Department of Mechanical Engineering）",
        "Clinical and Public Health Nutrition MSc",
        "Cybersecurity (Applied Cryptography)",
        "Cybersecurity and Artificial Intelligence",
        "Cyberspace Security",
        "MSc Biomedical Engineering (Biomaterials)",
        "AI for Teaching English to Speakers of Other Languages (TESOL)",
        "Landscape Architecture / Architecture MLA/MArch",
        "Data Science (MDS) Degree, Finance Track",
        "MSc Computer Science (Cybersecurity)",
        "MSW",
    ],
)
def test_no_guesses_from_partial_or_ambiguous_titles(name: str) -> None:
    assert topic_for_programme(name) is None
