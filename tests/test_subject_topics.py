import pytest

from gradwindow.subject_topics import TOPICS, topic_for_programme


def test_all_subjects_match_their_display_names() -> None:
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
    ],
)
def test_no_guesses_from_partial_or_ambiguous_titles(name: str) -> None:
    assert topic_for_programme(name) is None
