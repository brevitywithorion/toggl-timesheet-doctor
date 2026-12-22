# toggl-timesheet-doctor

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://github.com/aamirtechs/toggl-timesheet-doctor/blob/main/LICENSE) [![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](https://github.com/aamirtechs/toggl-timesheet-doctor/issues)

A zero-dependency Python CLI that audits a Toggl Track
time entries CSV export offline. Toggl will happily record
a timer forgotten overnight, two entries for one person at
the same time, the same entry twice, a billable entry with
no rate, an amount that does not follow from the rate and
the duration, and a week that adds up to more hours than a
person can work, and nobody notices until payroll or a
client invoice is built from the export. Toggl shows the
timesheet as recorded. This tool audits the file itself
for the contradictions: overlapping and duplicate entries,
zero, negative and mismatched durations, missing project,
client, description and tags, weekend and outside-hours
work, entries crossing midnight, future entries, rates
that jump away from the project median, days with no
break, long streaks without a day off, and weekly totals
over capacity.

It runs on your own machine, in CI, or inside a payroll
script, with no account, no API token and no network. No
timesheet data leaves the machine, which matters when the
file carries every employee name, email address, client
and rate in the workspace.

Money is Decimal end to end, never float, so a one cent
difference is a real cent and not rounding noise.

## Try it in your browser

No install needed:
[aamirtechs.github.io/toggl-timesheet-doctor](https://aamirtechs.github.io/toggl-timesheet-doctor/)
runs the same audit 100% in your browser, with the
bundled sample loaded. Nothing is uploaded.

## Install

Requires Python 3.9 or newer. No dependencies beyond
the standard library.

```bash
pip install toggl-timesheet-doctor
```

Or run it straight from the source checkout:

```bash
python3 toggl_timesheet_doctor.py examples/sample.csv --as-of 2026-12-21
```

## Input

The Toggl Track detailed report CSV, one time entry per
row: `User`, `Email`, `Client`, `Project`, `Task`,
`Description`, `Billable`, `Start date`, `Start time`,
`End date`, `End time`, `Duration`, `Tags`, and the
billable `Amount` and `Rate` columns when the workspace
exports them (often written `Amount (USD)` and
`Rate (USD)`). The delimiter is auto-detected from the
header (comma, tab, semicolon or pipe), so a spreadsheet
copy saved in another locale works too. A file needs a
start or duration column and at least one of user, project
or description; a file without them is rejected with
exit 2. Extra columns are ignored, so the full export
works as-is. An optional column that is absent entirely
switches its checks off instead of flagging every row: an
export with no tags column produces no missing-tags
warnings, and one with no rate column produces no
billable-no-rate warnings.

Header matching is case-insensitive, and underscores,
hyphens and parentheses fold to spaces, so `Start date`,
`start_date` and `Start Date` all match. Aliases cover
spreadsheet copies: `Member` for user, `Client name`,
`Project name`, combined `Start` and `Stop` datetime
columns, `Hourly rate`, and currency suffixes such as
`Amount USD`. An end time with no end date, earlier than
the start, is read as a night shift ending the next day.
A start plus a stated duration implies the end, so the
overlap and work-hours checks still run on exports that
carry no end column.

Durations accept the Toggl forms `HH:MM:SS` and `HH:MM`
(hours may pass 24), decimal hours (`1.5`), unit forms
(`1h 30m`, `90m`, `5400s`), and a plain number read as
decimal hours unless the header says seconds or minutes.
Dates accept ISO 8601, US slash dates read month first,
the European dot form, and named-month forms; times accept
24 hour and AM/PM forms; timezone offsets are read and
dropped, because the checks work in the wall clock time
the export shows. Amounts and rates accept thousands
commas, a leading or trailing currency symbol or code, a
trailing minus, accounting parentheses, and the European
decimal comma form (1.234,56) that semicolon locale
exports produce. Billable accepts Yes/No, True/False, 1/0
and Billable/Non-billable.

Future entries and running timers are judged as of today
by default. `--as-of YYYY-MM-DD` pins the audit date,
which is how the bundled examples are run below so their
numbers never drift.

## Usage

```bash
# Audit a detailed report export (exit 1 if any error is found)
python3 toggl_timesheet_doctor.py detailed-report.csv

# CI gate: fail on warnings too
python3 toggl_timesheet_doctor.py detailed-report.csv --strict

# A team that works Saturdays, 08:00 to 18:00, 40 hour weeks
python3 toggl_timesheet_doctor.py detailed-report.csv --allow-weekends --work-start 8 --work-end 18 --weekly-capacity 40

# Machine-readable findings for a fixing spreadsheet
python3 toggl_timesheet_doctor.py detailed-report.csv --format csv --out findings.csv
python3 toggl_timesheet_doctor.py detailed-report.csv --json

# Read from stdin
cat detailed-report.csv | python3 toggl_timesheet_doctor.py -
```

| Flag | Default | Meaning |
| --- | --- | --- |
| `timesheet_file` | required | Detailed report CSV path, or `-` for stdin |
| `--format text\|json\|csv` | `text` | Report format; csv is one finding per row |
| `--json` | off | Shortcut for `--format json` |
| `--check` | off | CI gate: exit 1 when any error is found |
| `--strict` | off | Exit 1 on warnings as well as errors |
| `--fail-on error\|warning\|never` | `error` | Fail level; `--strict` and `--check` override it |
| `--max-entry-hours H` | `12` | Single entry length over which a long-entry warning fires |
| `--forgotten-hours H` | `24` | Single entry length over which a forgotten-timer error fires |
| `--min-entry-minutes M` | `2` | Entry length under which a short-entry warning fires |
| `--work-start HOUR` | `7` | Work day start hour, 0 to 23, for the outside-hours check |
| `--work-end HOUR` | `20` | Work day end hour, 1 to 24, for the outside-hours check |
| `--allow-weekends` | off | Do not warn about Saturday and Sunday work |
| `--daily-capacity H` | `12` | Hours per user per day over which a warning fires |
| `--weekly-capacity H` | `45` | Hours per user per ISO week over which a warning fires |
| `--min-billable-share F` | `0.5` | Billable share floor as a fraction, judged once a user passes 20 hours |
| `--amount-tolerance AMOUNT` | `0.05` | Money difference allowed before an amount that does not follow from rate and duration is flagged |
| `--duration-tolerance-minutes M` | `2` | Minutes of drift allowed between the stated duration and start to end |
| `--break-minutes M` | `30` | Gap that counts as a break on a day of 6 hours or more |
| `--as-of YYYY-MM-DD` | today | Judge future entries and running timers as of this date |
| `--verbose` | off | Show every finding, not just examples |
| `--max-examples N` | `5` | Example findings per check code in text mode |
| `--out FILE` | stdout | Write the report to a file |

Exit codes: 0 clean at the fail level, 1 findings at or
above the fail level, 2 file or usage error (missing
file, or no start, duration, user, project or description
column, so the file is not a time entries export).

## Example

Real output from the bundled messy sample
(`examples/sample.csv`, 40 data rows, one of them
malformed, so 39 rows), first 45 lines:

```text
toggl-timesheet-doctor 1.0.0
Rows: 39  Users: 25  Projects: 15  Clients: 9
Audit date: 2026-12-21  Work hours: 07:00 to 20:00  Weekly capacity: 45 h
Health score: 44/100
Errors: 16  Warnings: 30
Hours: 107.02  Billable: 106.02 (99.1%)  Non-billable: 1.00  Amount: 10241.67
Dates: 2026-12-14 to 2026-12-25

Per-user table (riskiest first):
user                     entries    hours   bill %     amount errors warnings score risk
Alice Baker                    4    10.00    100.0    1000.00      2        2    24 HIGH
Eve Foster                     2    27.00    100.0    2700.00      1        5    20 HIGH
Karl Lopez                     2     2.00    100.0     200.00      2        0    20 HIGH
Judy King                      2    15.00    100.0    1500.00      1        4    18 MEDIUM
Dan Evans                      2    10.00    100.0    1000.00      1        2    14 MEDIUM
Frank Green                    2     3.00    100.0     200.00      1        2    14 MEDIUM
Bob Chen                       2     2.00    100.0     160.00      1        2    14 MEDIUM
Mallory Nash                   2     2.00    100.0       0.00      1        2    14 MEDIUM
Grace Hall                     2     4.00     75.0     300.00      1        1    12 MEDIUM
Ivan Jones                     2     2.02    100.0     201.67      1        1    12 MEDIUM
Carol Diaz                     2     2.00    100.0     180.00      1        1    12 MEDIUM
Mia Reed                       1     0.00        -       0.00      1        0    10 MEDIUM
Leo Park                       1     2.00    100.0     200.00      0        3     6 LOW
Heidi Irving                   1     3.00    100.0     300.00      0        2     4 LOW
Noah Scott                     1     1.00    100.0     300.00      0        1     2 LOW
Olivia Tran                    1     2.00    100.0     180.00      0        0     0 OK
Pete Walsh                     1     2.00    100.0     180.00      0        0     0 OK
Quinn Adams                    1     2.00    100.0     180.00      0        0     0 OK
Rosa Lima                      1     2.00    100.0     180.00      0        0     0 OK
Sam Ortiz                      1     2.00    100.0     180.00      0        0     0 OK
Tina Brooks                    1     2.00    100.0     180.00      0        0     0 OK
Umar Farouk                    1     2.00    100.0     180.00      0        0     0 OK
Vera Novak                     1     2.00    100.0     180.00      0        0     0 OK
Will Grant                     1     2.00    100.0     180.00      0        0     0 OK
Xena Cole                      1     2.00    100.0     180.00      0        0     0 OK

Per-project table (riskiest first):
project                  entries    hours   bill %     amount errors warnings score risk
Website Redesign               7    16.00    100.0    1750.00      4        3    46 HIGH
Brand Refresh                  4    29.00    100.0    2700.00      2        5    30 HIGH
Search Tuning                  4     4.02    100.0     381.67      2        1    22 HIGH
Onboarding                     3    17.00    100.0    1700.00      1        5    20 HIGH
Reporting                      2     2.00    100.0     200.00      2        0    20 HIGH
Security Audit                 3     5.00    100.0     380.00      1        2    14 MEDIUM
Support Retainer               3     3.00     66.7     230.00      1        2    14 MEDIUM
```

Every finding then prints grouped by code, with the row
it belongs to and what is wrong. The sample exits 1. Its
16 errors and 30 warnings cover nearly every check in the
tool: an overlap, an exact duplicate entry, a zero
duration, an end before its start, a stated duration 3
hours short of start to end, a 25 hour forgotten timer, a
future dated entry, a billable amount of 250.00 where 3
hours at rate 100.00 is 300.00, a missing user, a missing
and an unreadable start, an unreadable duration and
amount, a negative duration, a timer still running 3 days
later, and a malformed row, plus warnings for weekend
work, work outside 07:00 to 20:00, entries crossing
midnight, a 13 hour single entry, a 1 minute entry, a
generic "work" description, missing project, client,
description, email and tags, a billable entry with no rate
and no amount, a non-billable entry carrying an amount, a
rate of 300.00 against a project median of 100.00, days
over the daily capacity and days with no break recorded,
one project logged under two clients, one user under two
email addresses, and a timer started on the audit date
with no end yet.

The other bundled examples:

* `examples/clean.csv`: 6 rows, 0 errors, 0 warnings,
  health 100/100, exit 0. Two people over three weekdays,
  every entry with a project, client, description, tags
  and a correct billable amount, with a lunch gap each
  full day.
* `examples/warnings-only.csv`: 9 rows, 0 errors, 11
  warnings (weekend work, an early start, a missing
  project, a generic description, missing tags, a billable
  entry with no rate and no amount, a non-billable entry
  carrying an amount, a night shift crossing midnight and
  running outside work hours, and a 1 minute entry),
  health 76/100, exit 0 by default and exit 1 with
  `--strict`.

## What it checks

Errors:

* `overlap`: two entries for the same user covering the
  same minutes, so the time counts twice. Exact duplicate
  rows are reported once, as duplicates, not again as
  overlaps. Adjacent entries that only touch do not
  overlap.
* `duplicate-entry`: an exact copy of an earlier row (same
  user, start, end, project and description).
* `forgotten-timer`: a single entry longer than
  `--forgotten-hours` (default 24). Somebody left it
  running.
* `stale-running-entry`: a timer with no end and no
  duration, started before the audit date.
* `duration-mismatch`: the stated duration disagrees with
  start to end by more than
  `--duration-tolerance-minutes`.
* `billable-amount-mismatch`: the amount does not follow
  from rate times duration within `--amount-tolerance`.
* `end-before-start`, `zero-duration`,
  `negative-duration`: an entry that ends before it
  starts, lasts no time at all, or states a negative
  duration.
* `future-entry`: an entry starting after the audit date.
* `missing-user`: an entry whose hours belong to nobody.
* `missing-start`, `invalid-start`, `invalid-end`: a row
  with no start, or a start or end that does not parse.
* `invalid-duration`, `invalid-amount`, `invalid-rate`,
  `negative-amount`, `negative-rate`: a duration, amount
  or rate that is not readable, or below zero.
* `malformed-row`: more or fewer cells than the header,
  the sign of a shifted column. The row is skipped and
  reported.

Warnings:

* `long-entry`: a single entry over `--max-entry-hours`
  (default 12) but not yet a forgotten timer.
* `short-entry`: an entry under `--min-entry-minutes`
  (default 2), a misclick or a timer stopped at once.
* `running-entry`: a timer started on the audit date with
  no end or duration yet. It may still be legitimately
  running, so it is a warning, not an error.
* `missing-project`, `missing-client`,
  `missing-description`, `missing-tags`, `missing-email`,
  `invalid-email`: classification gaps that keep an entry
  off an invoice or a report. Each fires only when its
  column exists in the export.
* `generic-description`: a description like "work",
  "meeting" or "misc", or under 4 characters, that no
  client or manager can check.
* `weekend-work`: an entry starting on a Saturday or
  Sunday. `--allow-weekends` switches it off.
* `outside-work-hours`: an entry starting before
  `--work-start` or ending after `--work-end`.
* `crosses-midnight`: an entry whose hours land on two
  days. Ending exactly at midnight does not count.
* `billable-no-rate`, `billable-no-amount`: a billable
  entry that bills at zero. Each fires only when its
  column exists.
* `nonbillable-amount`: a non-billable entry carrying a
  positive amount.
* `invalid-billable`: a billable cell that is not a yes
  or a no, treated as unknown.
* `rate-outlier`: a billable rate more than half again
  away from the median rate on the same project, across
  at least three rated entries.
* `daily-total-high`: a user over `--daily-capacity`
  hours in one day, counted on the start date.
* `weekly-over-capacity`: a user over
  `--weekly-capacity` hours in one ISO week.
* `no-break-day`: 6 hours or more in a day with no gap of
  `--break-minutes` or more between entries, so no break
  is recorded.
* `long-streak`: 7 or more consecutive days with logged
  time and no day off.
* `low-billable-share`: a user under
  `--min-billable-share` billable once they pass 20
  hours, so a short week is never judged.
* `suspicious-rounding`: 80 percent or more of a user's
  8 or more entries are exact half hour multiples, which
  reads as time written from memory, not timed.
* `project-multiple-clients`: one project name logged
  under two or more clients.
* `user-multiple-emails`: one user name appearing under
  two or more email addresses.

## Report

The text report opens with row, user, project and client
counts, the audit date and work-hours window, a health
score, error and warning counts, total, billable and
non-billable hours with the billable share, the amount
total, and the date range. It then prints per-user,
per-project and per-client tables ranked riskiest first
(entries, hours, billable share, amount, errors, warnings,
a risk score of 10 per error and 2 per warning, and a
risk band), a per-tag table ranked by hours descending
(entries, hours, billable share and amount, where an entry
with several tags counts toward each of them), weekly
totals per user and ISO week busiest
first, findings by code, and every finding grouped by
code with its row number. The health score is
`100 - (100 * errors + 20 * warnings) // rows`, floored
at 0, so a clean file scores 100 and each error costs
roughly one row's worth of score. JSON carries the same
summary plus the findings list, with money totals as exact
two place strings. CSV is one finding per row, ready to
hand to whoever fixes the timesheet.

Judgment calls, so the numbers are predictable: thresholds
are strict, exactly at a limit is not flagged; a running
timer started today is a warning because it may still be
running, and one started earlier is an error; the daily
and weekly totals count an entry on its start date, even
when it crosses midnight; hours totals count every
positive duration as recorded, including a future or
forgotten entry, because the audit reports the file as it
stands; an absent optional column switches its checks off
rather than flagging every row.

## Development

```bash
python3 -m unittest discover -s tests
```

146 tests, no dependencies. The examples are run with
`--as-of 2026-12-21` so their numbers never drift.

## License

MIT. See [LICENSE](LICENSE).
