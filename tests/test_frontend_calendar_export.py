from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

MODULE_URI = (
    (Path(__file__).parents[1] / "web" / "calendar-export.js").resolve().as_uri()
)

RECORD = {
    "id": "test-data-science-msc-fall-2026",
    "school": "Test University",
    "program": "Data Science MSc",
    "closesAt": "2026-06-30",
    "applicationUrl": "https://apply.example.edu",
    "sourceUrl": "https://example.edu/deadlines",
    "dataStatus": "official",
}


def run_node(script: str) -> dict:
    node = shutil.which("node")
    assert node is not None, "Node.js is required for calendar export tests"
    result = subprocess.run(
        [node, "--input-type=module", "-e", script],
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(result.stdout)


def test_staged_deadlines_have_distinguishable_calendar_titles() -> None:
    script = """
      const { googleCalendarUrl, icsFileBody } = await import(__MODULE__);
      const record = __RECORD__;
      const url = new URL(googleCalendarUrl({...record, round:"Stage 2"}));
      console.log(JSON.stringify([
        url.searchParams.get("text"),
        icsFileBody({...record,round:"Round 3"}).includes("(Round 3) application deadline"),
      ]));
    """.replace("__MODULE__", json.dumps(MODULE_URI)).replace(
        "__RECORD__", json.dumps(RECORD)
    )
    assert run_node(script) == [
        "Test University Data Science MSc (Stage 2) application deadline",
        True,
    ]


def test_list_and_calendar_keep_preselection_and_distinct_deadlines():
    result = run_node(
        f"""
        const {{ applicationRound, deadlineEventTitle }} = await import({json.dumps(MODULE_URI)});
        const record = {json.dumps(RECORD)};
        const rounds = ["MoveIN pre-selection only", "Priority deadline", "Final deadline"];
        console.log(JSON.stringify(rounds.map(round => {{
          const row = {{...record, round}};
          return [applicationRound(row), deadlineEventTitle(row)];
        }})));
        """
    )
    assert result == [
        [
            "MoveIN pre-selection only",
            "Test University Data Science MSc (MoveIN pre-selection only) application deadline",
        ],
        ["Priority deadline", "Test University Data Science MSc Priority deadline"],
        ["Final deadline", "Test University Data Science MSc Final deadline"],
    ]


def test_named_routes_keep_their_date_without_inferring_a_time():
    rounds = [
        "Programme pre-selection",
        "Programme application",
        "Mon Master application",
        "Selection procedure",
        "Swedish admissions round",
        "Round 1 (Early admissions)",
        "Regular admissions",
    ]
    actual = run_node(
        f"""
        const {{ applicationRound, googleCalendarUrl }} = await import({json.dumps(MODULE_URI)});
        const data = {{...{json.dumps(RECORD)}, closesAt: "2027-02-28"}};
        const rounds = {json.dumps(rounds)};
        console.log(JSON.stringify([...rounds, "Application period"].map(round => {{
          const row = {{...data, round}};
          const params = new URL(googleCalendarUrl(row)).searchParams;
          return [applicationRound(row), params.get("text"), params.get("dates"),
                  params.get("details").includes("Submission cutoff")];
        }})));
        """
    )
    for result, label in zip(actual, [*rounds, ""], strict=True):
        suffix = f" ({label})" if label else ""
        assert result == [
            label,
            f"Test University Data Science MSc{suffix} application deadline",
            "20270228/20270301",
            False,
        ]


def test_calendar_keeps_the_exclusion_for_non_scholarship_applications():
    result = run_node(
        f"""
        const {{ icsFileBody }} = await import({json.dumps(MODULE_URI)});
        const record = {json.dumps(RECORD)};
        record.round = "International master's application (excluding scholarships)";
        console.log(JSON.stringify(icsFileBody(record).includes("excluding scholarships")));
        """
    )
    assert result is True


def test_frontend_google_calendar_url_official_and_estimate() -> None:
    script = """
      const { googleCalendarUrl } = await import(__MODULE__);
      const record = __RECORD__;
      const officialUrl = new URL(googleCalendarUrl(record));
      const yearEnd = new URL(
        googleCalendarUrl({ ...record, closesAt: "2026-12-31" }),
      );
      const predicted = new URL(
        googleCalendarUrl({ ...record, dataStatus: "predicted" }),
      );
      console.log(JSON.stringify({
        origin: officialUrl.origin + officialUrl.pathname,
        action: officialUrl.searchParams.get("action"),
        text: officialUrl.searchParams.get("text"),
        dates: officialUrl.searchParams.get("dates"),
        details: officialUrl.searchParams.get("details"),
        yearEndDates: yearEnd.searchParams.get("dates"),
        predictedText: predicted.searchParams.get("text"),
        predictedWarned: predicted.searchParams
          .get("details")
          .startsWith("Unofficial calendar-date estimate."),
      }));
    """.replace("__MODULE__", json.dumps(MODULE_URI)).replace(
        "__RECORD__", json.dumps(RECORD)
    )
    assert run_node(script) == {
        "origin": "https://calendar.google.com/calendar/render",
        "action": "TEMPLATE",
        "text": "Test University Data Science MSc application deadline",
        "dates": "20260630/20260701",
        "details": (
            "Application: https://apply.example.edu\n"
            "Source: https://example.edu/deadlines"
        ),
        "yearEndDates": "20261231/20270101",
        "predictedText": (
            "[ESTIMATE] Test University Data Science MSc application deadline"
        ),
        "predictedWarned": True,
    }


def test_frontend_outlook_calendar_url_is_all_day_event() -> None:
    script = """
      const { outlookCalendarUrl } = await import(__MODULE__);
      const url = new URL(outlookCalendarUrl(__RECORD__));
      console.log(JSON.stringify({
        origin: url.origin + url.pathname,
        startdt: url.searchParams.get("startdt"),
        enddt: url.searchParams.get("enddt"),
        allday: url.searchParams.get("allday"),
        subject: url.searchParams.get("subject"),
      }));
    """.replace("__MODULE__", json.dumps(MODULE_URI)).replace(
        "__RECORD__", json.dumps(RECORD)
    )
    assert run_node(script) == {
        "origin": "https://outlook.live.com/calendar/0/deeplink/compose",
        "startdt": "2026-06-30T00:00:00Z",
        "enddt": "2026-07-01T00:00:00Z",
        "allday": "true",
        "subject": "Test University Data Science MSc application deadline",
    }


def test_frontend_calendar_labels_mapped_recurring_policy_dates() -> None:
    script = """
      const { googleCalendarUrl, icsFileBody } = await import(__MODULE__);
      const record = { ...__RECORD__, dataStatus: "recurring" };
      const url = new URL(googleCalendarUrl(record));
      const body = icsFileBody(record, new Date("2026-06-15T12:34:56Z"));
      console.log(JSON.stringify({
        title: url.searchParams.get("text"),
        details: url.searchParams.get("details"),
        summary: body.split("\\r\\n").find((line) => line.startsWith("SUMMARY:")),
      }));
    """.replace("__MODULE__", json.dumps(MODULE_URI)).replace(
        "__RECORD__", json.dumps(RECORD)
    )
    assert run_node(script) == {
        "title": (
            "[RECURRING POLICY] Test University Data Science MSc application deadline"
        ),
        "details": (
            "Official recurring day/month policy; GradWindow mapped the cycle year. "
            "Confirm the year on the official website before applying.\n"
            "Application: https://apply.example.edu\n"
            "Source: https://example.edu/deadlines"
        ),
        "summary": (
            "SUMMARY:[RECURRING POLICY] Test University Data Science MSc "
            "application deadline"
        ),
    }


def test_exclusive_cutoff_is_not_a_valid_submission_day_in_any_export():
    result = run_node(
        f"""
        const {{ googleCalendarUrl, outlookCalendarUrl, icsFileBody, icsEventLines }} =
          await import({json.dumps(MODULE_URI)});
        const record = {{ ...{json.dumps(RECORD)}, deadlineSemantics: "before",
          closesAt: "2028-03-01", round: "Non-local Applicants" }};
        const google = new URL(googleCalendarUrl(record)).searchParams;
        const outlook = new URL(outlookCalendarUrl(record)).searchParams;
        const ics = icsFileBody(record);
        console.log(JSON.stringify([
          google.get("dates"), outlook.get("startdt"), outlook.get("enddt"),
          ics.includes("DTSTART;VALUE=DATE:20280229"),
          ics.includes("DTEND;VALUE=DATE:20280301"),
          google.get("text").includes("(Non-local Applicants) submit before 2028-03-01"),
          icsEventLines({{...record, closesAt:"2027-01-01"}}).includes("DTSTART;VALUE=DATE:20261231")
        ]));
        """
    )
    assert result == [
        "20280229/20280301",
        "2028-02-29T00:00:00Z",
        "2028-03-01T00:00:00Z",
        True,
        True,
        True,
        True,
    ]


def test_frontend_ics_body_escapes_and_spans_deadline_day() -> None:
    script = """
      const { icsFileBody } = await import(__MODULE__);
      const record = { ...__RECORD__, school: "Test University, Downtown" };
      const body = icsFileBody(record, new Date("2026-06-15T12:34:56Z"));
      const lines = body.split("\\r\\n");
      console.log(JSON.stringify({
        first: lines[0],
        last: lines[lines.length - 1],
        uid: lines.find((line) => line.startsWith("UID:")),
        dtstamp: lines.find((line) => line.startsWith("DTSTAMP:")),
        dtstart: lines.find((line) => line.startsWith("DTSTART")),
        dtend: lines.find((line) => line.startsWith("DTEND")),
        summary: lines.find((line) => line.startsWith("SUMMARY:")),
      }));
    """.replace("__MODULE__", json.dumps(MODULE_URI)).replace(
        "__RECORD__", json.dumps(RECORD)
    )
    assert run_node(script) == {
        "first": "BEGIN:VCALENDAR",
        "last": "END:VCALENDAR",
        "uid": "UID:test-data-science-msc-fall-2026@gradwindow",
        "dtstamp": "DTSTAMP:20260615T123456Z",
        "dtstart": "DTSTART;VALUE=DATE:20260630",
        "dtend": "DTEND;VALUE=DATE:20260701",
        "summary": (
            "SUMMARY:Test University\\, Downtown Data Science MSc application deadline"
        ),
    }
