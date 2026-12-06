"""
Turn a page's tables into lists of cell strings, so that the output of Play
and Django pages can be compared. Used by the Java parity tests in
dst/tests.py and by .claude/skills/compare-play-django/scripts/compare.py.
"""

import io
import re
import struct
import zipfile
from html.parser import HTMLParser

# Attributes kept with a cell's text, since they carry meaning (code colours,
# error cells, merged day columns).
_KEPT_ATTRIBUTES = ("colspan", "style", "class")


class _TableParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows: list[list[str]] = []
        self.headings: list[str] = []
        self._row: list[str] | None = None
        self._cell: list[str] | None = None
        self._cell_attrs: dict[str, str] = {}
        self._heading: list[str] | None = None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self._row = []
            self.rows.append(self._row)
        elif tag in ("td", "th"):
            if self._row is None:  # a <thead> with <th>s but no <tr>
                self._row = []
                self.rows.append(self._row)
            self._cell = []
            values = dict(attrs)
            self._cell_attrs = {
                k: values[k] or "" for k in _KEPT_ATTRIBUTES if k in values
            }
        elif tag in ("h3", "h4"):
            self._heading = []

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._cell is not None:
            text = _squash("".join(self._cell))
            attrs = self._cell_attrs
            if "colspan" in attrs:
                text += f"[cs={attrs['colspan']}]"
            if "attendance" in attrs.get("class", ""):
                text += f"[{attrs['class']}]"
            if "style" in attrs:
                text += f"[{attrs['style'].replace(' ', '')}]"
            self._row.append(text)
            self._cell = None
        elif tag in ("tr", "thead"):
            self._row = None
        elif tag in ("h3", "h4") and self._heading is not None:
            self.headings.append(_squash("".join(self._heading)))
            self._heading = None

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)
        if self._heading is not None:
            self._heading.append(data)


def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def parse_tables(html: str) -> tuple[list[str], list[list[str]]]:
    """The page's h3/h4 headings, and every non-empty table row's cells."""
    parser = _TableParser()
    parser.feed(html)
    return parser.headings, [row for row in parser.rows if row]


def columns_by_header(rows: list[list[str]], fixed: int = 2) -> list[list[str]]:
    """
    Put every row's columns in sorted header order, keeping the first `fixed`
    columns first. Java's attendance index orders its code columns by HashMap,
    so only the headers say which column is which.
    """
    if not rows:
        return rows
    header = rows[0]
    order = sorted(range(len(header)), key=lambda i: (i >= fixed, header[i]))
    return [[row[i] if i < len(row) else "" for i in order] for row in rows]


def _value(cell: str) -> tuple[str, str]:
    text, _, suffix = cell.partition("[")
    return text, suffix


def match_java_divide_by_zero(java_rows: list[list[str]], django_rows: list[list[str]]):
    """
    Where Java shows NaN or Infinity (a division by zero) and Django shows 0.0
    in the same row and column, take Django's value. Rows are matched by
    their first two cells. Changes java_rows in place.
    """
    django_by_name = {tuple(row[:2]): row for row in django_rows}
    for row in java_rows:
        other = django_by_name.get(tuple(row[:2]))
        if other is None:
            continue
        for i, cell in enumerate(row):
            if i >= len(other):
                continue
            text, suffix = _value(cell)
            other_text, other_suffix = _value(other[i])
            if (
                text in ("NaN", "NaN%", "Infinity")
                and other_text in ("0.0", "0.0%")
                and suffix == other_suffix
            ):
                row[i] = other[i]


def csv_files_in_zip(content: bytes) -> dict[str, str]:
    """Each file in a zip download, decoded as UTF-8 text."""
    with zipfile.ZipFile(io.BytesIO(content)) as zip_file:
        return {
            name: zip_file.read(name).decode("utf-8") for name in zip_file.namelist()
        }


def match_java_blank_first_cell(lines: list[str]) -> list[str]:
    """
    Java's CsvWriter wrote "" for an empty first value in a row, where Python's
    csv module writes nothing. Spreadsheets read both as an empty cell.
    """
    return [
        line[2:] if line == '""' or line.startswith('"",') else line for line in lines
    ]


def drop_csv_rows_for(lines: list[str], name: str, rows_per_person: int) -> list[str]:
    """Remove the rows (and any rows after them that belong to them) for `name`."""
    result = []
    skip = 0
    for line in lines:
        if skip:
            skip -= 1
        elif line.split(",", 1)[0] == name:
            skip = rows_per_person - 1
        else:
            result.append(line)
    return result


def _shortest_single_precision(text: str) -> str:
    value = float(text)
    packed = struct.pack("f", value)
    if struct.unpack("f", packed)[0] != value:
        return text  # Not exactly a single-precision value
    for digits in range(1, 10):
        shorter = f"{value:.{digits}g}"
        if struct.pack("f", float(shorter)) == packed:
            return shorter if "." in shorter or "e" in shorter else shorter + ".0"
    return text


def match_java_widened_floats(text: str) -> str:
    """
    Java sometimes prints a single-precision column (attendance_week.extra_hours)
    widened to a double, 1234.55 as 1234.550048828125, depending on whether the
    JDBC driver fetched it as text or binary. Rewrite such numbers in their
    shortest form, as Django prints them.
    """
    return re.sub(r"\d+\.\d{9,}", lambda m: _shortest_single_precision(m.group()), text)
