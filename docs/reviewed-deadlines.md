# Reviewed deadline-only facts

`data/reviewed-deadlines.json` holds manually reviewed deadline facts, separate
from `applications.json`. An exact closing date does not establish an opening
date or prove the programme is currently accepting applications. These facts
must not feed open-status counts, predictions, notifications or calendar exports.

Review the full official programme page, degree, intake/cycle, applicant scope,
round and deadline semantics. Record supporting excerpts and official source URLs,
including a separate cycle source when necessary. Never fill an unknown opening
with the first of a month, a shared default or the day the page was checked.
Search snippets and unreviewed programme candidates are insufficient.

## Review a pending observation

From the repository root, install the package or set `PYTHONPATH=src`. The
following commands use the same working directory as the main CLI.

```shell
python -m gradwindow.deadline_review list --limit 20
python -m gradwindow.deadline_review list --university the-university-of-manchester
```

The read-only queue sorts pending guidance for known programmes by closing day.
It requires official full-text provenance, an official deadline URL, a missing
opening date and a known applicant category. Confirm the category manually,
especially for legacy UK records. An explicit overseas or international route
can map to `international-students`. The queue does not infer nationality from
home fee status. A deadline specified as “before” disappears on its boundary
date. Published deadlines and full windows with the same intake, round and
applicant categories are excluded, including group and institution scopes.
Multiple conflicting pending observations for that scope need separate review.

1. Open the programme and deadline links. Check the degree, intake year, campus,
   applicant group and round against the full page. Check for updated opening
   information, including any central university policy. If a complete official
   range is now available, use the normal application-window review instead.
2. Copy a single `draft` object into a scratch JSON file. Keep all its fields.
   Add `verifiedAt` in ISO format and an `evidence` array. Include the exact
   deadline on the draft's source page, plus other official links when the year
   or programme is confirmed elsewhere. Each evidence item requires
   `sourceUrl` and `excerpt`. The date check accepts ISO and English month
   names with an explicit four-digit year, such as 2 January 2027.
3. Approve the completed draft individually. The command reloads the queue and
   checks the observation ID, scope, date, source and evidence before writing.
   If the observation changed or disappeared, recheck the current source.
   Run validation and inspect the diff for the intended fact.

```shell
python -m gradwindow.deadline_review approve path/to/draft.json --reviewer reviewer-name
gradwindow validate
git diff -- data/reviewed-deadlines.json
```

For several individually verified records, save the completed drafts as a
JSON array. Run the command below only after checking each source, year,
intake, applicant group and round. It checks every entry against the same
queue snapshot and validates the full collection before writing once. A stale
observation, missing cycle year, conflicting scope or invalid proof rejects
the entire list. Separate the unresolved drafts and review those sources again.

```shell
python -m gradwindow.deadline_review approve-batch reviewed-list.json --reviewer reviewer-name
gradwindow validate
```

This writes only the deadline-only collection. The operational observation
stays available to discovery, which can later find a full window. The
published scope drops out of subsequent shortlists. Neither listing nor
scheduled discovery executes the approval command.

## Review a fact outside the shortlist

For independently researched facts, prepare a JSON draft matching
`reviewed-deadline.schema.json`, omitting `reviewedBy`, then explicitly approve it:

```
gradwindow approve-deadline path/to/draft.json --reviewer reviewer-name
gradwindow validate
gradwindow build-site
```

The command requires a known programme, official-domain evidence, reviewer and
exact closing date. It refuses duplicate IDs and does not alter application
windows. Semantic evidence review remains the reviewer's responsibility; domain
validation alone cannot prove that a quotation supports a particular intake.
Adapters must never invoke this approval automatically.

The first reviewed example is Harvard's SM Data Science: its programme page
lists December 1, 2026, and the GSAS application page identifies the 2027–2028
academic year. Reviewed on October 15, 2026. The application page says September
without an exact opening day, so `opensAt` stays null. The public UI displays the
verification date and links to the official page; it does not assert current
availability. The December 23, 2026 review also cross-checked the Yale GSAS
January 2 deadline against individual MA and MS pages. Manchester's Stage 2,
3 and 4 dates refer to when applications must be received. Later rounds remain
subject to availability.

The master's board at `/?status=deadlines` lists only unexpired reviewed
deadlines. Use `&group=deadline` for chronological browsing. The build adds
intake details and a small programme index to the public review file. The
initial board loads neither the full catalogue nor the review file. A school
count uses its last possible submission day and excludes paused programmes.
Check official course pages for early closures and prerequisites, particularly
for staged Manchester rounds and Bristol overseas routes.

## Unresolved official sources

Use `python -m gradwindow.deadline_review note-batch notes.json --reviewer NAME`
with a JSON array of objects containing the current draft `id`, a specific
`reason` and an official `sourceUrl`. A stale or repeated ID rejects the whole
batch. This only writes internal context to `data/ops/deadline-review-notes.json`.
Both review lists in the maintenance report keep all unresolved observations.

An unchanged observation retains its `followUp` across refreshes. Changes to
scope, dates, programme URL, evidence excerpt or document hash invalidate that
match. Recheck within seven days or by the day before the last submission
day, whichever comes first. A note never approves a date or clears an intake
blocker. Use the latest observation ID and reverify the source before approval.

## When an exact opening is confirmed

Keep the original review and source excerpts in the checked-in collection.
The site build and maintenance report omit a deadline-only row once an
official programme window matches its school, programme ID, intake, round
and applicant categories. The closing day may have changed. A forecast,
recurring policy, broader faculty rule or different applicant category
cannot supersede that row. Refresh the candidates and review the full
window through the normal approval path.

On 24 December 2026 the Manchester review checked the university's
[application opening](https://www.manchester.ac.uk/study/masters/admissions/how-to-apply/)
against each staged course's entry year, route, and submission cutoffs.
[Alliance MBS](https://www.alliancembs.manchester.ac.uk/study/masters/how-to-apply/)
uses its own table. The opening day is shared across cutoffs for the same
application. A decision date is never a submission deadline.

At Birmingham check whether an applicant needs a UK Student visa. Do not
substitute international fee status. At Tufts the current A&S and Engineering
table lacks cycle years, and later dates have visa restrictions. Keep those
rows in monitoring until the school confirms the cycle and eligibility.
