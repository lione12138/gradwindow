from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_deadline_semantics_preserve_before_wording_in_both_languages() -> None:
    node = shutil.which("node")
    assert node is not None, "Node.js is required for frontend semantic date tests"
    module_uri = (ROOT / "web" / "deadline-semantics.js").resolve().as_uri()
    script = f"""
      import {{ deadlineDaysRemaining, formatDeadlineDate, formatDeadlineRange }} from {json.dumps(module_uri)};
      const record = {{ deadlineSemantics: "before" }};
      console.log(JSON.stringify({{
        en: formatDeadlineDate(record, "1 Jul 2027", "en"),
        zh: formatDeadlineDate(record, "2027年7月1日", "zh"),
        range: formatDeadlineRange(record, "1 Oct 2026", "1 Jul 2027", "en"),
        daysRemaining: deadlineDaysRemaining(record, 10)
      }}));
    """

    result = subprocess.run(
        [node, "--input-type=module", "-e", script],
        check=True,
        capture_output=True,
        text=True,
    )

    assert json.loads(result.stdout) == {
        "en": "Before 1 Jul 2027",
        "zh": "2027年7月1日前",
        "range": "1 Oct 2026 – Before 1 Jul 2027",
        "daysRemaining": 9,
    }


def test_reviewed_deadline_expires_at_its_recorded_instant_in_all_timezones():
    script = """
        import {deadlineDaysRemaining, formatDeadlineDate} from './web/deadline-semantics.js';
        import {getApplicationStatus, countUniversitiesByStatus} from './web/status.js';
        import {strict as assert} from 'node:assert';
        const row = {universityId: 'a', opensAt: '2026-11-01', closesAt: '2027-01-04', cutoffTime: '12:00+08:00'};
        const today = new Date('2027-01-04T00:00:00Z');
        const counts = () => countUniversitiesByStatus([row], r => getApplicationStatus(r, today));
        assert.equal(formatDeadlineDate(row, '4 Jan 2027', 'en'), '4 Jan 2027 12:00 (UTC+8)');
        assert.equal(formatDeadlineDate(row, '2027年1月4日', 'zh'), '2027年1月4日 12:00 (UTC+8)');
        Date.now = () => Date.parse('2027-01-04T03:59:59.999Z');
        assert.equal(deadlineDaysRemaining(row, 0), 0);
        assert.equal(getApplicationStatus(row, today), 'open');
        assert.equal(counts().open, 1);
        Date.now = () => Date.parse('2027-01-04T04:00:00Z');
        assert.equal(deadlineDaysRemaining(row, 0), -1);
        assert.equal(getApplicationStatus(row, today), 'closed');
        assert.equal(counts().open, 0);
        assert.equal(counts().closed, 1);
        assert.equal(getApplicationStatus({...row, cutoffTime: null}, today), 'open');
        assert.equal(getApplicationStatus(row, new Date('2027-01-03T00:00:00Z')), 'closed');
        // A viewer in the Americas can still be on the preceding calendar day.
        assert.equal(deadlineDaysRemaining(row, 1), -1);
        assert.equal(deadlineDaysRemaining({closesAt: row.closesAt}, 0), 0);
        const west = {...row, cutoffTime: '23:59-08:00'};
        const tomorrow = new Date('2027-01-05T00:00:00Z');
        Date.now = () => Date.parse('2027-01-05T07:58:59Z');
        assert.equal(deadlineDaysRemaining(west, -1), 0);
        assert.equal(getApplicationStatus(west, tomorrow), 'open');
        Date.now = () => Date.parse('2027-01-05T07:59:00Z');
        assert.equal(deadlineDaysRemaining(west, -1), -1);
        assert.equal(getApplicationStatus(west, tomorrow), 'closed');
    """
    subprocess.run(["node", "--input-type=module", "-e", script], cwd=ROOT, check=True)
