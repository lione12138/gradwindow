from copy import deepcopy

import pytest

from gradwindow.io import read_json, write_json
from gradwindow.medical_schools import (
    MEDICAL_PATH,
    load_medical_schools,
    render_medical_schools,
)
from gradwindow.undergraduate import load_undergraduate_windows


@pytest.fixture(scope="module")
def windows():
    return load_undergraduate_windows()


def test_directory_resolves_reviewed_dates_without_creating_windows(windows):
    directory = load_medical_schools(windows)
    originals = {window["id"]: window for window in windows}
    schools = directory["schools"]
    assert len(schools) >= 80
    programmes = [item for school in schools for item in school["programmes"]]
    assert {item["route"] for item in programmes} == {"direct", "graduate"}
    assert any(not item["windows"] for item in programmes)
    linked = [record for item in programmes for record in item["windows"]]
    assert len(linked) >= 40
    for record in linked:
        assert record.items() <= originals[record["id"]].items()


@pytest.mark.parametrize(
    "case",
    ["unknown", "duplicate", "external", "wrong_school", "graduate", "broad", "reused"],
)
def test_rejects_unreviewed_links_and_invalid_scopes(tmp_path, case, windows):
    data = read_json(MEDICAL_PATH)
    school = next(s for s in data["schools"] if s["programmes"][0]["windowIds"])
    data["schools"] = [school]
    programme = school["programmes"][0]
    window_id = programme["windowIds"][0]
    records = deepcopy(windows)
    record = next(w for w in records if w["id"] == window_id)
    if case == "unknown":
        programme["windowIds"] = ["missing-window"]
    elif case == "duplicate":
        school["programmes"].append(deepcopy(programme))
    elif case == "external":
        programme["eligibilityUrl"] = "https://example.com/medicine"
    elif case == "wrong_school":
        record["universityId"] = "another-school"
    elif case == "graduate":
        programme["route"] = "graduate"
    elif case == "broad":
        record["scope"] = "All undergraduate programmes except Medicine"
    elif case == "reused":
        programme["windowIds"].append(window_id)
    path = tmp_path / "medical.json"
    write_json(path, data)
    with pytest.raises(ValueError, match="medical"):
        load_medical_schools(records, path)


def test_static_directory_escapes_text_and_embedded_json(windows):
    directory = load_medical_schools(windows)
    directory["schools"][0]["name"] = "</script><script>alert(1)</script>"
    html = render_medical_schools(directory)
    assert html.count("</script>") == 1
    assert "&lt;script&gt;" in html
    assert "Stanford University School of Medicine" in html
    assert 'href="https://med.stanford.edu/md.html"' in html
