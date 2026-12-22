import csv
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date, datetime, time
from decimal import Decimal
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__),
                                ".."))

import toggl_timesheet_doctor as doctor

AS_OF = date(2026, 12, 21)

HEADER = ["User", "Email", "Client", "Project", "Task",
          "Description", "Billable", "Start date",
          "Start time", "End date", "End time", "Duration",
          "Tags", "Amount (USD)", "Rate (USD)"]

BASE = {
    "User": "Alice Baker",
    "Email": "alice@example.com",
    "Client": "Acme",
    "Project": "Website Redesign",
    "Task": "Build",
    "Description": "Homepage hero section build",
    "Billable": "Yes",
    "Start date": "2026-12-14",
    "Start time": "09:00:00",
    "End date": "2026-12-14",
    "End time": "11:00:00",
    "Duration": "02:00:00",
    "Tags": "dev",
    "Amount (USD)": "200.00",
    "Rate (USD)": "100.00",
}


def make_csv(rows, header=HEADER, delimiter=","):
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=delimiter,
                        lineterminator="\n")
    writer.writerow(header)
    for row in rows:
        merged = dict(BASE)
        merged.update(row)
        writer.writerow([merged.get(name, "")
                         for name in header])
    return buffer.getvalue()


def audit_text(text, as_of=AS_OF, **opt_overrides):
    opts = doctor.default_opts()
    opts.update(opt_overrides)
    with tempfile.NamedTemporaryFile(
            "w", suffix=".csv", delete=False,
            encoding="utf-8") as handle:
        handle.write(text)
        path = handle.name
    try:
        entries, findings, _present = doctor.parse_entries(
            path)
    finally:
        os.unlink(path)
    findings.extend(doctor.audit(entries, as_of, opts))
    return entries, findings


def codes(rows, **kwargs):
    _entries, findings = audit_text(make_csv(rows), **kwargs)
    return [f.code for f in findings]


def run_cli(text, *args):
    with tempfile.NamedTemporaryFile(
            "w", suffix=".csv", delete=False,
            encoding="utf-8") as handle:
        handle.write(text)
        path = handle.name
    out = io.StringIO()
    err = io.StringIO()
    try:
        with redirect_stdout(out), redirect_stderr(err):
            code = doctor.main([path] + list(args))
    finally:
        os.unlink(path)
    return code, out.getvalue(), err.getvalue()


class MoneyParsingTests(unittest.TestCase):
    def test_plain(self):
        self.assertEqual(doctor.parse_money("200.00"),
                         Decimal("200.00"))

    def test_currency_symbol_and_commas(self):
        self.assertEqual(doctor.parse_money("$1,234.56"),
                         Decimal("1234.56"))

    def test_currency_code(self):
        self.assertEqual(doctor.parse_money("USD 90"),
                         Decimal("90"))

    def test_accounting_parentheses(self):
        self.assertEqual(doctor.parse_money("(50.00)"),
                         Decimal("-50.00"))

    def test_trailing_minus(self):
        self.assertEqual(doctor.parse_money("50.00-"),
                         Decimal("-50.00"))

    def test_european_decimal_comma(self):
        self.assertEqual(doctor.parse_money("1.234,56"),
                         Decimal("1234.56"))

    def test_lone_decimal_comma(self):
        self.assertEqual(doctor.parse_money("90,50"),
                         Decimal("90.50"))

    def test_blank_and_dash(self):
        self.assertIsNone(doctor.parse_money(""))
        self.assertIsNone(doctor.parse_money("-"))
        self.assertIsNone(doctor.parse_money(None))

    def test_garbage(self):
        self.assertIsNone(doctor.parse_money("lots"))


class BillableParsingTests(unittest.TestCase):
    def test_yes_forms(self):
        for text in ("Yes", "y", "TRUE", "1", "Billable"):
            self.assertIs(doctor.parse_billable(text), True)

    def test_no_forms(self):
        for text in ("No", "n", "false", "0",
                     "Non-billable", "not billable"):
            self.assertIs(doctor.parse_billable(text), False)

    def test_unknown_and_blank(self):
        self.assertIsNone(doctor.parse_billable("maybe"))
        self.assertIsNone(doctor.parse_billable(""))
        self.assertIsNone(doctor.parse_billable(None))


class DurationParsingTests(unittest.TestCase):
    def test_hh_mm_ss(self):
        self.assertEqual(doctor.parse_duration("02:30:15"),
                         9015)

    def test_hh_mm(self):
        self.assertEqual(doctor.parse_duration("02:30"), 9000)

    def test_hours_over_24(self):
        self.assertEqual(doctor.parse_duration("25:00:00"),
                         90000)

    def test_decimal_hours(self):
        self.assertEqual(doctor.parse_duration("1.5"), 5400)

    def test_unit_forms(self):
        self.assertEqual(doctor.parse_duration("1h 30m"),
                         5400)
        self.assertEqual(doctor.parse_duration("90m"), 5400)
        self.assertEqual(doctor.parse_duration("5400s"),
                         5400)
        self.assertEqual(doctor.parse_duration("1.5h"), 5400)

    def test_negative(self):
        self.assertEqual(doctor.parse_duration("-01:00:00"),
                         -3600)
        self.assertEqual(doctor.parse_duration("-1.5"), -5400)

    def test_header_seconds(self):
        self.assertEqual(
            doctor.parse_duration("5400", "Duration (seconds)"),
            5400)

    def test_header_minutes(self):
        self.assertEqual(
            doctor.parse_duration("90", "Duration minutes"),
            5400)

    def test_blank_and_garbage(self):
        self.assertIsNone(doctor.parse_duration(""))
        self.assertIsNone(doctor.parse_duration("abc"))
        self.assertIsNone(doctor.parse_duration(None))


class DateTimeParsingTests(unittest.TestCase):
    def test_iso_date(self):
        self.assertEqual(doctor.parse_date("2026-12-14"),
                         date(2026, 12, 14))

    def test_us_slash_date_month_first(self):
        self.assertEqual(doctor.parse_date("12/14/2026"),
                         date(2026, 12, 14))

    def test_european_dot_date(self):
        self.assertEqual(doctor.parse_date("14.12.2026"),
                         date(2026, 12, 14))

    def test_named_month_date(self):
        self.assertEqual(doctor.parse_date("Dec 14, 2026"),
                         date(2026, 12, 14))
        self.assertEqual(doctor.parse_date("14 December 2026"),
                         date(2026, 12, 14))

    def test_bad_date(self):
        self.assertIsNone(doctor.parse_date("not-a-date"))
        self.assertIsNone(doctor.parse_date(""))

    def test_time_24h(self):
        self.assertEqual(doctor.parse_time("13:45:30"),
                         time(13, 45, 30))

    def test_time_ampm(self):
        self.assertEqual(doctor.parse_time("1:45 PM"),
                         time(13, 45))
        self.assertEqual(doctor.parse_time("12:00 AM"),
                         time(0, 0))

    def test_iso_datetime_with_timezone_dropped(self):
        self.assertEqual(
            doctor.parse_datetime("2026-12-14T09:00:00+02:00"),
            datetime(2026, 12, 14, 9, 0))

    def test_datetime_us_form(self):
        self.assertEqual(
            doctor.parse_datetime("12/14/2026 1:45 PM"),
            datetime(2026, 12, 14, 13, 45))

    def test_as_of(self):
        self.assertEqual(doctor.parse_as_of("2026-12-21"),
                         AS_OF)
        self.assertIsNone(doctor.parse_as_of("whenever"))
        self.assertEqual(doctor.parse_as_of(None),
                         date.today())


class HeaderTests(unittest.TestCase):
    def test_toggl_headers(self):
        mapping = doctor.map_headers(HEADER)
        self.assertEqual(mapping["user"], 0)
        self.assertEqual(mapping["start_date"], 7)
        self.assertEqual(mapping["amount"], 13)
        self.assertEqual(mapping["rate"], 14)

    def test_aliases_and_currency_suffix(self):
        mapping = doctor.map_headers(
            ["Member", "Client name", "Project name",
             "Start", "Stop", "Amount USD", "Hourly rate"])
        self.assertEqual(mapping["user"], 0)
        self.assertEqual(mapping["client"], 1)
        self.assertEqual(mapping["project"], 2)
        self.assertEqual(mapping["start"], 3)
        self.assertEqual(mapping["end"], 4)
        self.assertEqual(mapping["amount"], 5)
        self.assertEqual(mapping["rate"], 6)

    def test_underscores_fold(self):
        mapping = doctor.map_headers(
            ["user", "start_date", "start_time", "duration"])
        self.assertIn("start_date", mapping)
        self.assertIn("duration", mapping)

    def test_bare_date_column_is_start_date(self):
        mapping = doctor.map_headers(
            ["User", "Date", "Start time", "Duration"])
        self.assertEqual(mapping["start_date"], 1)


class EntryCheckTests(unittest.TestCase):
    def test_clean_entry_has_no_findings(self):
        self.assertEqual(codes([{}]), [])

    def test_missing_user_is_error(self):
        _e, findings = audit_text(make_csv(
            [{"User": "", "Email": ""}]))
        self.assertEqual([f.code for f in findings],
                         ["missing-user"])
        self.assertEqual(findings[0].severity, "error")

    def test_missing_email(self):
        self.assertEqual(codes([{"Email": ""}]),
                         ["missing-email"])

    def test_invalid_email(self):
        self.assertEqual(codes([{"Email": "alice.example"}]),
                         ["invalid-email"])

    def test_missing_project(self):
        self.assertEqual(codes([{"Project": ""}]),
                         ["missing-project"])

    def test_missing_client_only_with_project(self):
        self.assertEqual(codes([{"Client": ""}]),
                         ["missing-client"])
        self.assertEqual(
            codes([{"Client": "", "Project": ""}]),
            ["missing-project"])

    def test_missing_description(self):
        self.assertEqual(codes([{"Description": ""}]),
                         ["missing-description"])

    def test_generic_description(self):
        self.assertEqual(codes([{"Description": "work"}]),
                         ["generic-description"])
        self.assertEqual(codes([{"Description": "fix"}]),
                         ["generic-description"])

    def test_missing_tags(self):
        self.assertEqual(codes([{"Tags": ""}]),
                         ["missing-tags"])

    def test_missing_start(self):
        row = {"Start date": "", "Start time": ""}
        self.assertEqual(codes([row]), ["missing-start"])

    def test_invalid_start(self):
        self.assertEqual(codes([{"Start date": "soon"}]),
                         ["invalid-start"])

    def test_invalid_end(self):
        self.assertEqual(codes([{"End date": "later"}]),
                         ["invalid-end"])

    def test_future_entry(self):
        row = {"Start date": "2026-12-22",
               "End date": "2026-12-22"}
        self.assertEqual(codes([row]), ["future-entry"])

    def test_same_day_as_as_of_is_not_future(self):
        row = {"Start date": "2026-12-21",
               "End date": "2026-12-21"}
        self.assertEqual(codes([row]), [])

    def test_end_before_start(self):
        row = {"Start time": "10:00:00",
               "End time": "09:00:00", "Duration": "",
               "Billable": "No", "Amount (USD)": "0.00"}
        self.assertEqual(codes([row]), ["end-before-start"])

    def test_zero_duration(self):
        row = {"End time": "09:00:00", "Duration": "00:00:00",
               "Billable": "No", "Amount (USD)": "0.00"}
        self.assertEqual(codes([row]), ["zero-duration"])

    def test_negative_duration(self):
        row = {"End date": "", "End time": "",
               "Duration": "-01:00:00", "Billable": "No",
               "Amount (USD)": "0.00"}
        self.assertEqual(codes([row]), ["negative-duration"])

    def test_invalid_duration(self):
        self.assertEqual(codes([{"Duration": "abc"}]),
                         ["invalid-duration"])

    def test_duration_mismatch(self):
        self.assertEqual(codes([{"Duration": "01:00:00"}]),
                         ["duration-mismatch"])

    def test_duration_drift_at_tolerance_is_clean(self):
        self.assertEqual(codes([{"Duration": "01:58:00"}]),
                         [])

    def test_duration_drift_past_tolerance(self):
        self.assertEqual(codes([{"Duration": "01:57:00"}]),
                         ["duration-mismatch"])

    def test_long_entry(self):
        row = {"End time": "21:01:00", "Duration": "12:01:00",
               "Amount (USD)": "1201.67"}
        found = codes([row])
        self.assertIn("long-entry", found)
        self.assertNotIn("forgotten-timer", found)

    def test_exactly_max_hours_is_not_long(self):
        row = {"Start time": "08:00:00",
               "End time": "20:00:00", "Duration": "12:00:00",
               "Amount (USD)": "1200.00"}
        found = codes([row])
        self.assertNotIn("long-entry", found)

    def test_forgotten_timer(self):
        row = {"End date": "2026-12-15",
               "End time": "09:01:00", "Duration": "24:01:00",
               "Amount (USD)": "2401.67"}
        found = codes([row])
        self.assertIn("forgotten-timer", found)
        self.assertNotIn("long-entry", found)

    def test_short_entry(self):
        row = {"End time": "09:01:00", "Duration": "00:01:00",
               "Billable": "No", "Amount (USD)": "0.00"}
        self.assertEqual(codes([row]), ["short-entry"])

    def test_exactly_min_minutes_is_not_short(self):
        row = {"End time": "09:02:00", "Duration": "00:02:00",
               "Billable": "No", "Amount (USD)": "0.00"}
        self.assertEqual(codes([row]), [])

    def test_weekend_work(self):
        row = {"Start date": "2026-12-19",
               "End date": "2026-12-19"}
        self.assertEqual(codes([row]), ["weekend-work"])

    def test_allow_weekends(self):
        row = {"Start date": "2026-12-19",
               "End date": "2026-12-19"}
        self.assertEqual(codes([row], allow_weekends=True),
                         [])

    def test_outside_work_hours_early(self):
        row = {"Start time": "06:59:00",
               "End time": "08:59:00"}
        self.assertEqual(codes([row]),
                         ["outside-work-hours"])

    def test_outside_work_hours_late(self):
        row = {"Start time": "18:00:00",
               "End time": "20:01:00",
               "Duration": "02:01:00",
               "Amount (USD)": "201.67"}
        self.assertEqual(codes([row]),
                         ["outside-work-hours"])

    def test_work_hour_boundaries_are_clean(self):
        row = {"Start time": "07:00:00",
               "End time": "09:00:00"}
        self.assertEqual(codes([row]), [])
        row = {"Start time": "18:00:00",
               "End time": "20:00:00"}
        self.assertEqual(codes([row]), [])

    def test_crosses_midnight(self):
        row = {"Start time": "22:00:00",
               "End date": "2026-12-15",
               "End time": "01:00:00", "Duration": "03:00:00",
               "Amount (USD)": "300.00"}
        found = codes([row])
        self.assertIn("crosses-midnight", found)
        self.assertIn("outside-work-hours", found)

    def test_ending_at_midnight_is_not_crossing(self):
        row = {"Start time": "18:00:00",
               "End date": "2026-12-15",
               "End time": "00:00:00", "Duration": "06:00:00",
               "Amount (USD)": "600.00"}
        found = codes([row])
        self.assertNotIn("crosses-midnight", found)
        self.assertNotIn("outside-work-hours", found)

    def test_running_entry_today(self):
        row = {"Start date": "2026-12-21", "End date": "",
               "End time": "", "Duration": "",
               "Billable": "No", "Amount (USD)": ""}
        _e, findings = audit_text(make_csv([row]))
        self.assertEqual([f.code for f in findings],
                         ["running-entry"])
        self.assertEqual(findings[0].severity, "warning")

    def test_stale_running_entry_is_error(self):
        row = {"Start date": "2026-12-18", "End date": "",
               "End time": "", "Duration": "",
               "Billable": "No", "Amount (USD)": ""}
        _e, findings = audit_text(make_csv([row]))
        self.assertEqual([f.code for f in findings],
                         ["stale-running-entry"])
        self.assertEqual(findings[0].severity, "error")

    def test_invalid_billable_value(self):
        row = {"Billable": "maybe"}
        self.assertEqual(codes([row]), ["invalid-billable"])

    def test_billable_no_rate_and_no_amount(self):
        row = {"Rate (USD)": "", "Amount (USD)": ""}
        self.assertEqual(
            sorted(codes([row])),
            ["billable-no-amount", "billable-no-rate"])

    def test_billable_zero_rate(self):
        row = {"Rate (USD)": "0.00"}
        self.assertEqual(codes([row]), ["billable-no-rate"])

    def test_billable_amount_mismatch(self):
        self.assertEqual(codes([{"Amount (USD)": "150.00"}]),
                         ["billable-amount-mismatch"])

    def test_amount_at_tolerance_is_clean(self):
        self.assertEqual(codes([{"Amount (USD)": "200.05"}]),
                         [])

    def test_amount_past_tolerance(self):
        self.assertEqual(codes([{"Amount (USD)": "200.06"}]),
                         ["billable-amount-mismatch"])

    def test_nonbillable_amount(self):
        row = {"Billable": "No", "Amount (USD)": "50.00"}
        self.assertEqual(codes([row]),
                         ["nonbillable-amount"])

    def test_nonbillable_zero_amount_is_clean(self):
        row = {"Billable": "No", "Amount (USD)": "0.00"}
        self.assertEqual(codes([row]), [])

    def test_negative_amount(self):
        row = {"Billable": "No", "Amount (USD)": "-50.00"}
        self.assertEqual(codes([row]), ["negative-amount"])

    def test_negative_rate(self):
        row = {"Billable": "No", "Amount (USD)": "0.00",
               "Rate (USD)": "-100.00"}
        self.assertEqual(codes([row]), ["negative-rate"])

    def test_invalid_amount_also_no_amount(self):
        found = codes([{"Amount (USD)": "lots"}])
        self.assertIn("invalid-amount", found)
        self.assertIn("billable-no-amount", found)

    def test_invalid_rate(self):
        found = codes([{"Rate (USD)": "lots"}])
        self.assertIn("invalid-rate", found)
        self.assertIn("billable-no-rate", found)


class OverlapAndDuplicateTests(unittest.TestCase):
    def test_overlap_same_user(self):
        rows = [{}, {"Start time": "10:00:00",
                     "End time": "12:00:00",
                     "Description": "Checkout form fix"}]
        self.assertEqual(codes(rows), ["overlap"])

    def test_adjacent_entries_do_not_overlap(self):
        rows = [{}, {"Start time": "11:00:00",
                     "End time": "13:00:00",
                     "Description": "Checkout form fix"}]
        self.assertEqual(codes(rows), [])

    def test_overlap_different_users_is_fine(self):
        rows = [{}, {"User": "Bob Chen",
                     "Email": "bob@example.com",
                     "Start time": "10:00:00",
                     "End time": "12:00:00"}]
        self.assertEqual(codes(rows), [])

    def test_overlap_chain_reports_each_extra(self):
        rows = [
            {"End time": "12:00:00", "Duration": "03:00:00",
             "Amount (USD)": "300.00"},
            {"Start time": "10:00:00", "End time": "11:00:00",
             "Duration": "01:00:00", "Amount (USD)": "100.00",
             "Description": "Checkout form fix"},
            {"Start time": "11:30:00", "End time": "12:30:00",
             "Duration": "01:00:00", "Amount (USD)": "100.00",
             "Description": "Footer navigation rebuild"},
        ]
        self.assertEqual(codes(rows), ["overlap", "overlap"])

    def test_exact_duplicate_is_not_also_overlap(self):
        self.assertEqual(codes([{}, {}]),
                         ["duplicate-entry"])

    def test_same_time_different_description_overlaps(self):
        rows = [{}, {"Description": "Checkout form fix"}]
        self.assertEqual(codes(rows), ["overlap"])

    def test_overlap_uses_inferred_end(self):
        header = ["User", "Project", "Description",
                  "Start date", "Start time", "Duration"]
        text = make_csv(
            [{"Duration": "03:00:00"},
             {"Start time": "10:00:00",
              "Description": "Checkout form fix"}],
            header=header)
        _e, findings = audit_text(text)
        self.assertEqual([f.code for f in findings],
                         ["overlap"])


class AggregateCheckTests(unittest.TestCase):
    def test_daily_total_high(self):
        rows = [
            {"Start time": "07:00:00", "End time": "13:00:00",
             "Duration": "06:00:00", "Amount (USD)": "600.00"},
            {"Start time": "14:00:00", "End time": "20:00:00",
             "Duration": "06:00:00", "Amount (USD)": "600.00",
             "Description": "Checkout form fix"},
            {"Start time": "20:00:00", "End time": "20:00:00",
             "Duration": "00:00:00", "Billable": "No",
             "Amount (USD)": "0.00",
             "Description": "Zero length marker"},
        ]
        found = codes(rows)
        self.assertNotIn("daily-total-high", found)
        rows[1]["End time"] = "20:00:00"
        rows[0]["End time"] = "13:30:00"
        rows[0]["Duration"] = "06:30:00"
        rows[0]["Amount (USD)"] = "650.00"
        self.assertIn("daily-total-high", codes(rows))

    def test_weekly_over_capacity(self):
        rows = []
        for day in ("2026-12-14", "2026-12-15", "2026-12-16",
                    "2026-12-17", "2026-12-18"):
            rows.append({
                "Start date": day, "End date": day,
                "Start time": "08:00:00",
                "End time": "13:00:00", "Duration": "05:00:00",
                "Amount (USD)": "500.00",
                "Description": "Morning build block %s" % day})
            rows.append({
                "Start date": day, "End date": day,
                "Start time": "14:00:00",
                "End time": "19:00:00", "Duration": "05:00:00",
                "Amount (USD)": "500.00",
                "Description": "Afternoon build block %s"
                               % day})
        found = codes(rows)
        self.assertEqual(found.count("weekly-over-capacity"),
                         1)
        self.assertNotIn("daily-total-high", found)
        self.assertNotIn("no-break-day", found)

    def test_weekly_at_capacity_is_clean(self):
        rows = []
        for day in ("2026-12-14", "2026-12-15", "2026-12-16",
                    "2026-12-17", "2026-12-18"):
            rows.append({
                "Start date": day, "End date": day,
                "Start time": "08:00:00",
                "End time": "12:30:00", "Duration": "04:30:00",
                "Amount (USD)": "450.00",
                "Description": "Morning build block %s" % day})
            rows.append({
                "Start date": day, "End date": day,
                "Start time": "13:30:00",
                "End time": "18:00:00", "Duration": "04:30:00",
                "Amount (USD)": "450.00",
                "Description": "Afternoon build block %s"
                               % day})
        self.assertNotIn("weekly-over-capacity", codes(rows))

    def test_no_break_day(self):
        rows = [
            {"Start time": "09:00:00", "End time": "12:00:00",
             "Duration": "03:00:00", "Amount (USD)": "300.00"},
            {"Start time": "12:10:00", "End time": "15:10:00",
             "Duration": "03:00:00", "Amount (USD)": "300.00",
             "Description": "Checkout form fix"},
        ]
        self.assertEqual(codes(rows), ["no-break-day"])

    def test_thirty_minute_gap_counts_as_break(self):
        rows = [
            {"Start time": "09:00:00", "End time": "12:00:00",
             "Duration": "03:00:00", "Amount (USD)": "300.00"},
            {"Start time": "12:30:00", "End time": "15:30:00",
             "Duration": "03:00:00", "Amount (USD)": "300.00",
             "Description": "Checkout form fix"},
        ]
        self.assertEqual(codes(rows), [])

    def test_short_day_needs_no_break(self):
        row = {"End time": "14:00:00", "Duration": "05:00:00",
               "Amount (USD)": "500.00"}
        self.assertEqual(codes([row]), [])

    def test_low_billable_share(self):
        rows = []
        for day in ("2026-12-14", "2026-12-15", "2026-12-16"):
            rows.append({
                "Start date": day, "End date": day,
                "Start time": "08:00:00",
                "End time": "12:00:00", "Duration": "04:00:00",
                "Billable": "No", "Amount (USD)": "0.00",
                "Description": "Internal tooling %s" % day})
            rows.append({
                "Start date": day, "End date": day,
                "Start time": "13:00:00",
                "End time": "17:00:00", "Duration": "04:00:00",
                "Billable": "No", "Amount (USD)": "0.00",
                "Description": "Internal docs %s" % day})
        self.assertEqual(codes(rows), ["low-billable-share"])

    def test_low_billable_needs_twenty_hours(self):
        row = {"Billable": "No", "Amount (USD)": "0.00"}
        self.assertEqual(codes([row]), [])

    def test_suspicious_rounding(self):
        rows = []
        days = ("2026-12-07", "2026-12-08", "2026-12-09",
                "2026-12-10", "2026-12-11", "2026-12-14",
                "2026-12-15", "2026-12-16")
        for index, day in enumerate(days):
            rows.append({
                "Start date": day, "End date": day,
                "Start time": "09:00:00",
                "End time": "10:00:00", "Duration": "01:00:00",
                "Amount (USD)": "100.00",
                "Description": "Build task number %d" % index})
        self.assertEqual(codes(rows), ["suspicious-rounding"])

    def test_varied_durations_are_not_suspicious(self):
        rows = []
        days = ("2026-12-07", "2026-12-08", "2026-12-09",
                "2026-12-10", "2026-12-11", "2026-12-14",
                "2026-12-15", "2026-12-16")
        for index, day in enumerate(days):
            rows.append({
                "Start date": day, "End date": day,
                "Start time": "09:00:00",
                "End time": "10:17:00", "Duration": "01:17:00",
                "Amount (USD)": "128.33",
                "Description": "Build task number %d" % index})
        self.assertEqual(codes(rows), [])

    def test_long_streak(self):
        rows = []
        for offset in range(7):
            day = "2026-12-%02d" % (14 + offset)
            rows.append({
                "Start date": day, "End date": day,
                "Start time": "09:00:00",
                "End time": "10:00:00", "Duration": "01:00:00",
                "Amount (USD)": "100.00",
                "Description": "Daily build task %d" % offset})
        found = codes(rows, allow_weekends=True)
        self.assertEqual(found, ["long-streak"])

    def test_six_day_streak_is_clean(self):
        rows = []
        for offset in range(6):
            day = "2026-12-%02d" % (14 + offset)
            rows.append({
                "Start date": day, "End date": day,
                "Start time": "09:00:00",
                "End time": "10:00:00", "Duration": "01:00:00",
                "Amount (USD)": "100.00",
                "Description": "Daily build task %d" % offset})
        self.assertEqual(codes(rows, allow_weekends=True), [])

    def test_rate_outlier(self):
        rows = [
            {},
            {"Start time": "13:00:00", "End time": "15:00:00",
             "Description": "Checkout form fix"},
            {"Start date": "2026-12-15",
             "End date": "2026-12-15",
             "Rate (USD)": "300.00",
             "Amount (USD)": "600.00",
             "Description": "Accessibility audit pass"},
        ]
        self.assertEqual(codes(rows), ["rate-outlier"])

    def test_rate_at_half_again_is_not_outlier(self):
        rows = [
            {},
            {"Start time": "13:00:00", "End time": "15:00:00",
             "Description": "Checkout form fix"},
            {"Start date": "2026-12-15",
             "End date": "2026-12-15",
             "Rate (USD)": "150.00",
             "Amount (USD)": "300.00",
             "Description": "Accessibility audit pass"},
        ]
        self.assertEqual(codes(rows), [])

    def test_rate_outlier_needs_three_entries(self):
        rows = [{}, {"Start time": "13:00:00",
                     "End time": "15:00:00",
                     "Rate (USD)": "300.00",
                     "Amount (USD)": "600.00",
                     "Description": "Checkout form fix"}]
        self.assertEqual(codes(rows), [])

    def test_project_multiple_clients(self):
        rows = [{}, {"Client": "Globex",
                     "Start time": "13:00:00",
                     "End time": "15:00:00",
                     "Description": "Checkout form fix"}]
        self.assertEqual(codes(rows),
                         ["project-multiple-clients"])

    def test_user_multiple_emails(self):
        rows = [{}, {"Email": "alice.baker@example.com",
                     "Start time": "13:00:00",
                     "End time": "15:00:00",
                     "Description": "Checkout form fix"}]
        self.assertEqual(codes(rows),
                         ["user-multiple-emails"])


class ParsingFileTests(unittest.TestCase):
    def test_semicolon_delimiter(self):
        text = make_csv([{}], delimiter=";")
        entries, findings = audit_text(text)
        self.assertEqual(len(entries), 1)
        self.assertEqual(findings, [])

    def test_tab_delimiter(self):
        text = make_csv([{}], delimiter="\t")
        entries, findings = audit_text(text)
        self.assertEqual(len(entries), 1)
        self.assertEqual(findings, [])

    def test_combined_start_and_stop_columns(self):
        text = ("User,Project,Description,Start,Stop,"
                "Duration\n"
                "Alice Baker,Website,Homepage build work,"
                "2026-12-14 09:00:00,2026-12-14 11:00:00,"
                "02:00:00\n")
        entries, findings = audit_text(text)
        self.assertEqual(findings, [])
        self.assertEqual(entries[0].seconds, 7200)

    def test_end_time_without_end_date_crosses_midnight(self):
        header = ["User", "Project", "Description",
                  "Start date", "Start time", "End time",
                  "Duration"]
        text = make_csv(
            [{"Start time": "22:00:00", "End time": "01:00:00",
              "Duration": "03:00:00"}], header=header)
        entries, findings = audit_text(text)
        self.assertEqual(entries[0].end,
                         datetime(2026, 12, 15, 1, 0))
        self.assertIn("crosses-midnight",
                      [f.code for f in findings])

    def test_absent_optional_columns_switch_checks_off(self):
        header = ["User", "Start date", "Start time",
                  "Duration"]
        text = make_csv([{}], header=header)
        _entries, findings = audit_text(text)
        self.assertEqual(findings, [])

    def test_malformed_row_is_error_and_skipped(self):
        text = make_csv([{}]) + "Broken,Row\n"
        entries, findings = audit_text(text)
        self.assertEqual(len(entries), 1)
        self.assertEqual([f.code for f in findings],
                         ["malformed-row"])
        self.assertEqual(findings[0].row, 3)

    def test_blank_lines_are_skipped(self):
        text = make_csv([{}]) + "\n\n"
        entries, findings = audit_text(text)
        self.assertEqual(len(entries), 1)
        self.assertEqual(findings, [])

    def test_not_a_timesheet_rejected(self):
        with self.assertRaises(ValueError):
            audit_text("Fruit,Colour\nApple,Red\n")

    def test_empty_file_rejected(self):
        with self.assertRaises(ValueError):
            audit_text("")

    def test_missing_file_rejected(self):
        with self.assertRaises(ValueError):
            doctor.parse_entries("/nonexistent/nope.csv")

    def test_tags_split_on_semicolons_and_commas(self):
        entries, _f = audit_text(make_csv(
            [{"Tags": "dev; urgent, client"}]))
        self.assertEqual(entries[0].tags,
                         ["dev", "urgent", "client"])

    def test_extra_columns_ignored(self):
        header = HEADER + ["Workspace", "Group"]
        row = {"Workspace": "Acme HQ", "Group": "Eng"}
        entries, findings = audit_text(
            make_csv([row], header=header))
        self.assertEqual(len(entries), 1)
        self.assertEqual(findings, [])


class SummaryTests(unittest.TestCase):
    def test_health_formula(self):
        rows = [{"Project": ""}, {"Tags": "",
                                  "Start time": "13:00:00",
                                  "End time": "15:00:00",
                                  "Description": "Other task "
                                                 "description"}]
        entries, findings = audit_text(make_csv(rows))
        summary = doctor.summarize(entries, findings)
        self.assertEqual(summary["warnings"], 2)
        self.assertEqual(summary["health_score"],
                         100 - 40 // 2)

    def test_health_floors_at_zero(self):
        rows = [{"User": "", "Email": ""}] * 3
        entries, findings = audit_text(make_csv(rows))
        summary = doctor.summarize(entries, findings)
        self.assertEqual(summary["health_score"], 0)

    def test_totals_and_billable_share(self):
        rows = [{}, {"Billable": "No", "Amount (USD)": "0.00",
                     "Start time": "13:00:00",
                     "End time": "15:00:00",
                     "Description": "Internal tooling work"}]
        entries, findings = audit_text(make_csv(rows))
        summary = doctor.summarize(entries, findings)
        self.assertEqual(summary["total_hours"], "4.00")
        self.assertEqual(summary["billable_hours"], "2.00")
        self.assertEqual(summary["billable_share_percent"],
                         50.0)
        self.assertEqual(summary["amount_total"], "200.00")
        self.assertEqual(summary["date_from"], "2026-12-14")
        self.assertEqual(summary["date_to"], "2026-12-14")

    def test_per_user_project_client_tables(self):
        entries, findings = audit_text(make_csv([{}]))
        summary = doctor.summarize(entries, findings)
        self.assertEqual(summary["per_user"][0]["user"],
                         "Alice Baker")
        self.assertEqual(summary["per_project"][0]["project"],
                         "Website Redesign")
        self.assertEqual(summary["per_client"][0]["client"],
                         "Acme")
        self.assertEqual(summary["per_user"][0]["risk"], "OK")

    def test_weekly_totals(self):
        entries, findings = audit_text(make_csv([{}]))
        summary = doctor.summarize(entries, findings)
        self.assertEqual(summary["weekly"][0]["iso_year"],
                         2026)
        self.assertEqual(summary["weekly"][0]["hours"],
                         "2.00")

    def test_risk_levels(self):
        self.assertEqual(doctor.risk_level(0), "OK")
        self.assertEqual(doctor.risk_level(2), "LOW")
        self.assertEqual(doctor.risk_level(10), "MEDIUM")
        self.assertEqual(doctor.risk_level(20), "HIGH")


class CliTests(unittest.TestCase):
    def test_clean_exit_zero(self):
        code, out, _err = run_cli(make_csv([{}]),
                                  "--as-of", "2026-12-21")
        self.assertEqual(code, 0)
        self.assertIn("Health score: 100/100", out)
        self.assertIn("No findings", out)

    def test_error_exit_one(self):
        code, out, _err = run_cli(
            make_csv([{"User": "", "Email": ""}]),
            "--as-of", "2026-12-21")
        self.assertEqual(code, 1)
        self.assertIn("missing-user", out)

    def test_warning_exit_zero_by_default(self):
        code, _out, _err = run_cli(
            make_csv([{"Project": ""}]),
            "--as-of", "2026-12-21")
        self.assertEqual(code, 0)

    def test_strict_fails_on_warnings(self):
        code, _out, _err = run_cli(
            make_csv([{"Project": ""}]),
            "--as-of", "2026-12-21", "--strict")
        self.assertEqual(code, 1)

    def test_check_fails_on_errors_only(self):
        code, _out, _err = run_cli(
            make_csv([{"Project": ""}]),
            "--as-of", "2026-12-21", "--check")
        self.assertEqual(code, 0)
        code, _out, _err = run_cli(
            make_csv([{"User": "", "Email": ""}]),
            "--as-of", "2026-12-21", "--check")
        self.assertEqual(code, 1)

    def test_fail_on_never(self):
        code, _out, _err = run_cli(
            make_csv([{"User": "", "Email": ""}]),
            "--as-of", "2026-12-21", "--fail-on", "never")
        self.assertEqual(code, 0)

    def test_fail_on_warning(self):
        code, _out, _err = run_cli(
            make_csv([{"Project": ""}]),
            "--as-of", "2026-12-21", "--fail-on", "warning")
        self.assertEqual(code, 1)

    def test_strict_overrides_fail_on_never(self):
        code, _out, _err = run_cli(
            make_csv([{"Project": ""}]),
            "--as-of", "2026-12-21", "--fail-on", "never",
            "--strict")
        self.assertEqual(code, 1)

    def test_json_output(self):
        code, out, _err = run_cli(make_csv([{}]),
                                  "--as-of", "2026-12-21",
                                  "--json")
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertEqual(payload["tool"],
                         "toggl-timesheet-doctor")
        self.assertEqual(payload["summary"]["health_score"],
                         100)
        self.assertEqual(payload["findings"], [])

    def test_format_json_matches_json_flag(self):
        _c1, out1, _e1 = run_cli(make_csv([{}]),
                                 "--as-of", "2026-12-21",
                                 "--json")
        _c2, out2, _e2 = run_cli(make_csv([{}]),
                                 "--as-of", "2026-12-21",
                                 "--format", "json")
        self.assertEqual(out1, out2)

    def test_csv_format(self):
        code, out, _err = run_cli(
            make_csv([{"Project": ""}]),
            "--as-of", "2026-12-21", "--format", "csv")
        self.assertEqual(code, 0)
        lines = out.strip().splitlines()
        self.assertEqual(
            lines[0],
            "severity,code,row,user,project,client,message")
        self.assertIn("warning,missing-project,2", lines[1])

    def test_out_file(self):
        with tempfile.NamedTemporaryFile(
                "w", suffix=".csv", delete=False,
                encoding="utf-8") as handle:
            handle.write(make_csv([{}]))
            path = handle.name
        out_path = path + ".txt"
        try:
            with redirect_stdout(io.StringIO()):
                code = doctor.main(
                    [path, "--as-of", "2026-12-21",
                     "--out", out_path])
            self.assertEqual(code, 0)
            with open(out_path, encoding="utf-8") as fh:
                self.assertIn("Health score: 100/100",
                              fh.read())
        finally:
            os.unlink(path)
            if os.path.exists(out_path):
                os.unlink(out_path)

    def test_stdin(self):
        out = io.StringIO()
        with mock.patch.object(sys, "stdin",
                               io.StringIO(make_csv([{}]))):
            with redirect_stdout(out):
                code = doctor.main(["-", "--as-of",
                                    "2026-12-21"])
        self.assertEqual(code, 0)
        self.assertIn("Rows: 1", out.getvalue())

    def test_missing_file_exit_two(self):
        err = io.StringIO()
        with redirect_stderr(err):
            code = doctor.main(["/nonexistent/nope.csv"])
        self.assertEqual(code, 2)
        self.assertIn("error:", err.getvalue())

    def test_bad_as_of_exit_two(self):
        code, _out, err = run_cli(make_csv([{}]),
                                  "--as-of", "whenever")
        self.assertEqual(code, 2)
        self.assertIn("--as-of", err)

    def test_invalid_flag_values_exit_two(self):
        for args in (["--work-start", "24"],
                     ["--work-end", "0"],
                     ["--work-start", "10", "--work-end", "9"],
                     ["--max-entry-hours", "0"],
                     ["--forgotten-hours", "4"],
                     ["--min-billable-share", "2"],
                     ["--amount-tolerance", "-1"],
                     ["--weekly-capacity", "0"],
                     ["--max-examples", "-1"]):
            code, _out, _err = run_cli(make_csv([{}]), *args)
            self.assertEqual(code, 2, args)

    def test_tuning_flags_change_findings(self):
        row = {"Start date": "2026-12-19",
               "End date": "2026-12-19"}
        code, out, _err = run_cli(make_csv([row]),
                                  "--as-of", "2026-12-21",
                                  "--allow-weekends")
        self.assertEqual(code, 0)
        self.assertNotIn("weekend-work", out)
        row = {"Start time": "06:00:00",
               "End time": "08:00:00"}
        code, out, _err = run_cli(make_csv([row]),
                                  "--as-of", "2026-12-21",
                                  "--work-start", "6")
        self.assertNotIn("outside-work-hours", out)

    def test_max_examples_and_verbose(self):
        rows = []
        for index in range(7):
            rows.append({
                "User": "User %d" % index,
                "Email": "user%d@example.com" % index,
                "Project": "",
                "Description": "Support task %d" % index})
        _code, out, _err = run_cli(make_csv(rows),
                                   "--as-of", "2026-12-21")
        self.assertIn("... and 2 more", out)
        _code, out, _err = run_cli(make_csv(rows),
                                   "--as-of", "2026-12-21",
                                   "--verbose")
        self.assertNotIn("... and", out)
        self.assertEqual(out.count("entry has no project"),
                         7)

    def test_version(self):
        out = io.StringIO()
        with redirect_stdout(out):
            with self.assertRaises(SystemExit) as caught:
                doctor.main(["--version"])
        self.assertEqual(caught.exception.code, 0)
        self.assertIn("toggl-timesheet-doctor 1.0.0",
                      out.getvalue())


class ExampleTests(unittest.TestCase):
    def run_example(self, name, *args):
        path = os.path.join(os.path.dirname(__file__), "..",
                            "examples", name)
        out = io.StringIO()
        with redirect_stdout(out):
            code = doctor.main(
                [path, "--as-of", "2026-12-21"] + list(args))
        return code, out.getvalue()

    def test_clean_example(self):
        code, out = self.run_example("clean.csv")
        self.assertEqual(code, 0)
        self.assertIn("Rows: 6", out)
        self.assertIn("Errors: 0  Warnings: 0", out)
        self.assertIn("Health score: 100/100", out)

    def test_warnings_only_example(self):
        code, out = self.run_example("warnings-only.csv")
        self.assertEqual(code, 0)
        self.assertIn("Rows: 9", out)
        self.assertIn("Errors: 0  Warnings: 11", out)
        self.assertIn("Health score: 76/100", out)
        code, _out = self.run_example("warnings-only.csv",
                                      "--strict")
        self.assertEqual(code, 1)

    def test_sample_example(self):
        code, out = self.run_example("sample.csv")
        self.assertEqual(code, 1)
        self.assertIn("Rows: 39", out)
        self.assertIn("Errors: 16  Warnings: 30", out)
        self.assertIn("Health score: 44/100", out)


class DiffModeTests(unittest.TestCase):
    def write(self, text):
        handle = tempfile.NamedTemporaryFile(
            "w", suffix=".csv", delete=False, encoding="utf-8")
        handle.write(text)
        handle.close()
        self.addCleanup(os.unlink, handle.name)
        return handle.name

    def run_diff(self, old_text, new_text, *args):
        old = self.write(old_text)
        new = self.write(new_text)
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = doctor.main([new, "--diff", old, "--as-of",
                                AS_OF.isoformat()] + list(args))
        return code, out.getvalue(), err.getvalue()

    OLD = [
        {"Description": "Kept", "Start time": "09:00:00"},
        {"Description": "Longer", "Start time": "10:00:00",
         "End time": "11:00:00", "Duration": "01:00:00"},
        {"Description": "Moved", "Start time": "12:00:00",
         "Project": "Website Redesign"},
        {"Description": "Billed", "Start time": "14:00:00",
         "Billable": "No"},
        {"Description": "Gone", "Start time": "16:00:00"},
    ]
    NEW = [
        {"Description": "Kept", "Start time": "09:00:00"},
        {"Description": "Longer", "Start time": "10:00:00",
         "End time": "11:30:00", "Duration": "01:30:00"},
        {"Description": "Moved", "Start time": "12:00:00",
         "Project": "Mobile App"},
        {"Description": "Billed", "Start time": "14:00:00",
         "Billable": "Yes"},
        {"Description": "Fresh", "Start time": "17:00:00"},
    ]

    def diff_json(self, old_rows, new_rows):
        _code, out, _err = self.run_diff(
            make_csv(old_rows), make_csv(new_rows),
            "--format", "json")
        return json.loads(out)["diff"]

    def test_added_removed_changed_unchanged(self):
        diff = self.diff_json(self.OLD, self.NEW)
        self.assertEqual(
            [e["description"] for e in diff["added"]], ["Fresh"])
        self.assertEqual(
            [e["description"] for e in diff["removed"]], ["Gone"])
        self.assertEqual(diff["unchanged"], 1)
        changed = {e["description"]: e["changes"]
                   for e in diff["changed"]}
        self.assertEqual(sorted(changed),
                         ["Billed", "Longer", "Moved"])
        self.assertEqual(changed["Longer"]["duration"]["old"],
                         "1:00:00")
        self.assertEqual(changed["Longer"]["duration"]["new"],
                         "1:30:00")
        self.assertEqual(changed["Longer"]["duration"]
                         ["new_seconds"], 5400)
        self.assertEqual(changed["Moved"]["project"], {
            "old": "Website Redesign", "new": "Mobile App"})
        self.assertEqual(changed["Billed"]["billable"],
                         {"old": False, "new": True})

    def test_identical_exports_have_no_differences(self):
        diff = self.diff_json(self.OLD, self.OLD)
        self.assertEqual(diff["added"], [])
        self.assertEqual(diff["removed"], [])
        self.assertEqual(diff["changed"], [])
        self.assertEqual(diff["unchanged"], len(self.OLD))

    def test_text_report_appends_diff_section(self):
        _code, out, _err = self.run_diff(
            make_csv(self.OLD), make_csv(self.NEW))
        self.assertIn("Diff against the old export:", out)
        self.assertIn("Added: 1  Removed: 1  Changed: 3  "
                      "Unchanged: 1", out)
        self.assertIn("duration 1:00:00 -> 1:30:00", out)
        self.assertIn("billable no -> yes", out)
        self.assertIn(
            "project Website Redesign -> Mobile App", out)

    def test_messy_sample_against_clean_example(self):
        examples = os.path.join(os.path.dirname(__file__),
                                "..", "examples")
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            doctor.main([os.path.join(examples, "clean.csv"),
                         "--diff",
                         os.path.join(examples, "sample.csv"),
                         "--format", "json"])
        diff = json.loads(out.getvalue())["diff"]
        self.assertTrue(diff["added"])
        self.assertTrue(diff["removed"])
        self.assertEqual(len(diff["changed"]), 1)
        self.assertIn("duration", diff["changed"][0]["changes"])

    def test_missing_old_file_exits_two(self):
        new = self.write(make_csv([{}]))
        err = io.StringIO()
        with redirect_stdout(io.StringIO()), redirect_stderr(err):
            code = doctor.main([new, "--diff",
                                "/nonexistent/old.csv"])
        self.assertEqual(code, 2)
        self.assertIn("--diff", err.getvalue())

    def test_without_diff_output_has_no_diff_block(self):
        path = self.write(make_csv(self.NEW))
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            doctor.main([path, "--format", "json"])
        self.assertNotIn("diff", json.loads(out.getvalue()))
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            doctor.main([path])
        self.assertNotIn("Diff against", out.getvalue())


if __name__ == "__main__":
    unittest.main()
