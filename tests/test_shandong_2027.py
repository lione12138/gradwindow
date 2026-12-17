import pytest

from gradwindow.programme_adapters import shandong

SPLIT = ["School of Civil", "Qianfoshan", "Civil and Hydraulic", "3 years", "34,000"]
TAIL = ["Engineering", "Campus, Jinan", "Engineering", "", ""]
LITERATURE = [
    "School of Literature",
    "Central Campus, Jinan",
    "Chinese Traditional Philology",
    "3 years",
    "22,000",
]


def test_shandong_recovers_both_page_breaks_without_truncated_programmes() -> None:
    chinese = shandong._medium_rows(
        [LITERATURE],
        [[None, None, "Ancient Chinese Literature", "3 years", "22,000"]],
        "Chinese",
    )
    assert chinese[1] == (
        "School of Literature",
        "Central Campus, Jinan",
        "Ancient Chinese Literature",
        "Chinese",
    )
    english = shandong._medium_rows([SPLIT], [TAIL], "English")
    assert english == [
        (
            "School of Civil Engineering",
            "Qianfoshan Campus, Jinan",
            "Civil and Hydraulic Engineering",
            "English",
        )
    ]


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ([SPLIT], [LITERATURE]),
        ([LITERATURE], [TAIL]),
        ([LITERATURE], [[None, None, "Missing duration", "", ""]]),
        ([LITERATURE], [["New school", None, "Broken campus", "3 years", ""]]),
    ],
)
def test_shandong_rejects_unexpected_partial_records(first, second) -> None:
    with pytest.raises(ValueError, match="Shandong"):
        shandong._medium_rows(first, second, "English")


def test_shandong_rejects_unverified_guide_or_catalogue() -> None:
    title = "2027 Application Instructions for International Students (Master Programs) at Shandong University"
    images = "".join(f'<img src="/__local/{i}.jpg">' for i in range(7))
    body = f'<div class="v_news_content">{images}<a href="http://www.apply.sdu.edu.cn/">Apply</a></div>'
    with pytest.raises(ValueError, match="Shandong"):
        shandong._verify_image_guide(f"<title>{title}</title>{body}", 2027)
    with pytest.raises(ValueError, match="Shandong"):
        shandong._catalogue_url('<iframe src="https://example.com/file.pdf"></iframe>')
