import pytest

from gradwindow.programme_adapters.sjtu_catalogue import (
    CatalogueRow,
    _programme_rows,
    is_official_pdf,
)


def test_catalogue_follows_the_major_column_through_a_page_break() -> None:
    pages = [
        [
            [
                "院系名称\nSchools/Departments",
                None,
                "专业代码\nMajor Code",
                "专业名称\nMajor Name",
                None,
                None,
                None,
                None,
                None,
            ],
            [
                "020",
                "机械与动力工程学院\nSchool of Mechanical",
                "082700",
                "核科学与技术",
                "核反应堆热工水力",
                "Nuclear Thermal Hydraulics",
                None,
                None,
                None,
            ],
        ],
        [
            [
                "",
                "Engineering",
                "",
                "Nuclear Science\nand Technology",
                "核安全与系统仿真",
                "Nuclear Safety and Simulation",
                None,
                None,
                None,
            ],
        ],
    ]

    assert _programme_rows(pages) == [
        CatalogueRow(
            "020",
            "School of Mechanical Engineering",
            "082700",
            "Nuclear Science and Technology",
        )
    ]


def test_catalogue_keeps_distinct_modes_and_a_bilingual_title_in_a_merged_cell() -> (
    None
):
    antai = "Antai College of Economics and Management"
    saif = "Shanghai Advanced Institute of Finance"
    transfer = "技术转移硕士\nMaster of Technology Transfer"
    pages = [
        [
            [
                "120",
                antai,
                "125300",
                "Master of Professional Accounting",
                None,
                "Full-time",
                None,
                None,
                None,
            ],
            [None, None, "1258S1", transfer, None, "Part-time", None, None, None],
            [None, None, "1258S1", transfer, None, "Full-time", None, None, None],
            [
                "380",
                saif,
                "125100",
                "工商管理硕士（MBA）Master of Business\nAdministration (MBA)",
                None,
                "Part-time Finance MBA",
                None,
                None,
                None,
            ],
        ],
        [
            [
                "",
                "",
                "",
                "工商管理硕士（EMBA）Master of Business\nAdministration (EMBA)",
                None,
                "Part-time Finance EMBA",
                None,
                None,
                None,
            ],
        ],
    ]

    assert _programme_rows(pages) == [
        CatalogueRow("120", antai, "125300", "Master of Professional Accounting"),
        CatalogueRow(
            "120", antai, "1258S1", "Master of Technology Transfer", "Part-time"
        ),
        CatalogueRow(
            "120", antai, "1258S1", "Master of Technology Transfer", "Full-time"
        ),
        CatalogueRow(
            "380",
            saif,
            "125100",
            "Master of Business Administration (MBA)",
            "Part-time",
        ),
        CatalogueRow(
            "380",
            saif,
            "125100",
            "Master of Business Administration (EMBA)",
            "Part-time",
        ),
    ]


def test_catalogue_rejects_duplicate_rows_and_unofficial_pdf_hosts() -> None:
    row = [
        "010",
        "School of Ocean and Civil Engineering",
        "081400",
        "Civil Engineering",
        None,
        None,
        None,
        None,
        None,
    ]

    with pytest.raises(ValueError, match="duplicate programme"):
        _programme_rows([[row, row]])

    assert is_official_pdf("https://global.sjtu.edu.cn/catalogue.pdf")
    assert not is_official_pdf("https://unofficial-sjtu.edu.cn/catalogue.pdf")
