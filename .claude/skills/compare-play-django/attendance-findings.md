# Attendance: Play vs Django findings

Compared in December 2026 against main at 858500c6. Pages: `/attendance`, `/attendance/viewWeek` and `/attendance/download`. Schools: The Open School, Fairhaven, Tallgrass, Philly Free School and Wicklow. Each school was checked for school years 2022–2025, one custom range, five weeks, and downloads for 2022 and 2024.

## Fixed in Django to match Java

- **Number format:** Java's `"%,.1f"` adds thousands separators and rounds halves up from the shortest decimal form. Django does the same in `format_number` / `format_as_percent` (`dst/templatetags/dst_tags.py`).
- **Milliseconds:** hours keep the milliseconds of sign-in times, as Java's `Time.getTime()` does.
- **Heading date:** the index heading date follows the school's `euro_dates` setting, as the CSV dates do.
- **CSV details:** names are trimmed and lines end in `\n`, as with Java's `CsvWriter`.

## Accepted differences (Django is intended to differ)

Each one is marked in `django/dst/attendance_views.py` with a `# Differs from Java:` comment.

- **Negative hours:** when departure is before arrival, off-campus return is before departure, or off-campus time is longer than the day, Django counts 0 hours. Java counted negative hours. The user chose 0. This explains every remaining total-hours difference; Tallgrass has the most such days.
- **Partial-day rules:** a person's own `AttendanceRule` overrides rules for everyone. Java applied rules in database order, so a later school-wide rule could override a person's own rule. This affected 17 of 8,527 TOS days in 2023–25.
- **Division by zero:** Django shows `0.0` / `0.0%` where Java showed `NaN` or `Infinity`.
- **Ordering:** absence-code columns follow database order, where Java used `HashMap` order. Row order follows Postgres collation.
- **Blank first cell:** for an empty first CSV cell (the second row of each person in daily sign-ins, or a person with a blank name), Java writes `""` and Django writes nothing.
