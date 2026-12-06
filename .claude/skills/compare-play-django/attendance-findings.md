# Attendance: Play vs Django findings

Compared in December 2026 against main at 858500c6. Pages: `/attendance`, `/attendance/viewWeek` and `/attendance/download`. Schools: The Open School, Fairhaven, Tallgrass, Philly Free School and Wicklow. Each school was checked for school years 2022–2025, one custom range, five weeks, and downloads for 2022 and 2024.

## Fixed in Django to match Java

- **Number format:** Java's `"%,.1f"` adds thousands separators and rounds halves up from the shortest decimal form. Django does the same in `format_number` / `format_as_percent` (`dst/templatetags/dst_tags.py`).
- **Milliseconds:** hours keep the milliseconds of sign-in times, as Java's `Time.getTime()` does.
- **Heading date:** the index heading date follows the school's `euro_dates` setting, as the CSV dates do.
- **CSV details:** names are trimmed and lines end in `\n`, as with Java's `CsvWriter`.
- **School settings:** templates read the school's settings from `request.org`, which is loaded for each request, as Java's `getOrgConfig()` does. It used to keep the one loaded when the process started, so a settings change didn't show until a restart. The test school turned this up.

## Accepted differences (Django is intended to differ)

Each one is marked in `django/dst/attendance_views.py` or the templates with a `Differs from Java` comment. `JavaAttendanceParityTests` lists the ones its made-up data shows.

- **Negative hours:** when departure is before arrival, off-campus return is before departure, or off-campus time is longer than the day, Django counts 0 hours. Java counted negative hours. The user chose 0. This explains every remaining total-hours difference; Tallgrass has the most such days.
- **Partial-day rules:** a person's own `AttendanceRule` overrides rules for everyone. Java applied rules in database order, so a later school-wide rule could override a person's own rule. This affected 17 of 8,527 TOS days in 2023–25.
- **Division by zero:** Django shows `0.0` / `0.0%` where Java showed `NaN` or `Infinity`.
- **Ordering:** absence-code columns follow database order, where Java used `HashMap` order. Row order follows Postgres collation.
- **Same names in the CSV matrices:** in `daily_hours.csv` and `daily_signins.csv`, two people with the same name get a row each. Java keyed those rows by name, so it mixed their days into one row in an unstable order.
- **Extra hours:** `attendance_week.extra_hours` is a single-precision (`real`) column. Java sometimes printed it widened to a double (1234.55 as `1234.550048828125`) in the weekly view and `all_data.csv`, and sometimes not: probably whether the JDBC driver fetched it as binary, which it starts doing after a query has run 5 times on a connection. Django always prints `1234.55`. The parity tests accept either.
- **Blank first cell:** for an empty first CSV cell (the second row of each person in daily sign-ins, or a person with a blank name), Java writes `""` and Django writes nothing.
