import pytest

from gradwindow.programme_adapters import soochow_china as su

PAGE = """<title>苏州大学2027年硕士研究生招生专业目录</title>
<span class="wp_pdf_player" pdfsrc="/_upload/article/files/ab/suda.pdf"></span>"""
GUIDE = """<title>苏州大学2027年硕士研究生招生简章</title>
<div class="wp_articlecontent">考生应登录“中国研究生招生信息网”（网址：https://yz.chsi.com.cn）参加报名，
报名时间为2026年10月15日至10月24日（预报名时间为2026年10月9日至10月12日，相关工作安排由各省级教育招生考试机构确定并公布）。</div>"""
ROWS = [
    ("002", "商学院", "125100 工商管理（专业学位）\n01（非全日制）MBA"),
    ("002", "商学院", "125100 工商管理（专业学位）\n02（非全日制）科创MBA"),
    (
        "019",
        "机电工程学院",
        "0802Z2 低空技术与工程（学术\n学位）\n01（全日制）低空具身智能",
    ),
    (
        "032",
        "未来科学与工程学院",
        "0802Z2低空技术与工程（学术学位）\n01（全日制）低空技术与工程",
    ),
]


def parse(page=PAGE, guide=GUIDE, rows=ROWS):
    adapter = su.SoochowChinaAdapter(
        minimum_expected_programmes=3,
        maximum_expected_programmes=3,
        catalogue_fetcher=lambda _url: rows,
    )
    return adapter.parse_catalog_from_fetcher(
        {su.GUIDE_URL: guide, su.CATALOG_PAGE_URL: page}.__getitem__
    )


def test_soochow_code_matches_the_faculty_and_keeps_mba_as_one_programme():
    assert len(su._COUNTS) == 34
    assert sum(su._COUNTS.values()) == 180
    assert su._COUNTS["002"] == 4  # five raw rows including the two MBA tracks
    catalog = parse()
    rows = {p.id: p for p in catalog.programmes if not p.windows}
    assert len(rows) == 3
    assert rows["soochow-002-125100"].name == "工商管理"
    assert rows["soochow-019-0802z2"].faculty == "机电工程学院"
    assert rows["soochow-032-0802z2"].faculty == "未来科学与工程学院"
    assert rows["soochow-019-0802z2"].degree_type == "学术学位"
    assert catalog.application_opens_at == "2026-10-09"
    (group,) = (p for p in catalog.programmes if p.windows)
    assert [(w.opens_at, w.closes_at) for w in group.windows] == [
        ("2026-10-09", "2026-10-12"),
        ("2026-10-15", "2026-10-24"),
    ]
    for w in group.windows:
        assert w.intake == "Autumn 2027"
        assert w.applicant_categories == ["domestic-students"]
        assert w.source_url == su.GUIDE_URL and w.opens_at_basis == "official"


@pytest.mark.parametrize(
    "guide",
    [
        GUIDE.replace("2027", "2026"),
        GUIDE.replace("2026年10月9日", "2025年10月9日"),
        GUIDE.replace("10月12日", "10月16日"),
        GUIDE.replace("2026年10月15日", "10月中旬"),
        GUIDE.replace("预报名", "网上确认"),
        GUIDE.replace("yz.chsi.com.cn", "example.org"),
    ],
)
def test_soochow_rejects_stale_or_unverified_rounds(guide):
    with pytest.raises(ValueError):
        parse(guide=guide)


@pytest.mark.parametrize(
    "page",
    [
        PAGE.replace("2027", "2026"),
        PAGE.replace("/_upload", "https://outside.example/_upload"),
        PAGE.replace("/_upload", "//yjs.suda.edu.cn.example.org/_upload"),
        PAGE + PAGE,
    ],
)
def test_soochow_requires_one_current_official_catalogue(page):
    with pytest.raises(ValueError):
        parse(page=page)


def test_soochow_rejects_lost_rows_and_conflicting_mba_tracks():
    with pytest.raises(ValueError):
        parse(rows=ROWS[:-1])
    with pytest.raises(ValueError):
        parse(rows=[*ROWS, ROWS[-1]])
    bad = ROWS.copy()
    bad[1] = ("002", "商学院", "125100 工商管理学（专业学位）02（非全日制）科创MBA")
    with pytest.raises(ValueError):
        parse(rows=bad)


def test_soochow_index_drives_faculty_across_continuation_pages():
    toc = "苏州大学 2027 年硕士研究生招生专业目录\n002 商学院......1\n035 应用伦理研究院......3"
    index = su._index(toc)
    assert index == {1: ("002", "商学院"), 3: ("035", "应用伦理研究院")}
    assert su._table_cells(
        [
            ["专业代码、名称及研究方向", "初试"],
            ["015100应用伦理（MAE、专业学位）", "科目"],
        ]
    ) == ["015100应用伦理（MAE、专业学位）"]
    assert su._table_cells([["考试阶段", "科目代码"], ["复试", "001006"]]) == []
    with pytest.raises(ValueError):
        su._index(toc.replace("......3", "......1"))
    with pytest.raises(ValueError):
        su._index(toc.replace("2027", "2026"))
