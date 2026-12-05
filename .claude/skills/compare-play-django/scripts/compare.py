"""
Fetch the same page from main's Play app and from Django, and diff them.

    uv run python compare.py html|index|zip HOST PATH [JAVA_PATH]

html:  diff every table cell by position.
index: like html, but match columns by header (for columns in HashMap order).
zip:   diff each CSV in a zip download. JAVA_PATH is for when Play's
       query parameters differ from Django's.

Env: COOKIE_FILE (required), JAVA_URL (default http://localhost:9100),
PY_URL (default http://localhost:8100). Names are printed as short hashes.
"""

import hashlib
import io
import os
import re
import sys
import urllib.request
import zipfile
from html.parser import HTMLParser

JAVA = os.environ.get("JAVA_URL", "http://localhost:9100")
PY = os.environ.get("PY_URL", "http://localhost:8100")
COOKIE = open(os.environ["COOKIE_FILE"]).read().strip()


def fetch(base, host, path):
    req = urllib.request.Request(base + path, headers={"Host": host, "Cookie": COOKIE})
    with urllib.request.urlopen(req, timeout=900) as r:
        return r.read()


class Tables(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows, self.row, self.cell, self.headings, self.h = [], None, None, [], None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.row = []
            self.rows.append(self.row)
        elif tag in ("td", "th"):
            if self.row is None:  # <thead><th> without <tr>
                self.row = []
                self.rows.append(self.row)
            self.cell = []
            a = dict(attrs)
            self.attrs = {k: a[k] for k in ("colspan", "style", "class") if k in a}
        elif tag in ("h3", "h4"):
            self.h = []

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.cell is not None:
            text = re.sub(r"\s+", " ", "".join(self.cell)).strip()
            extra = ""
            if "colspan" in self.attrs:
                extra += f"[cs={self.attrs['colspan']}]"
            if "class" in self.attrs and "attendance" in self.attrs["class"]:
                extra += f"[{self.attrs['class']}]"
            if "style" in self.attrs:
                extra += f"[{self.attrs['style'].replace(' ', '')}]"
            self.row.append(text + extra)
            self.cell = None
        elif tag == "tr" or tag == "thead":
            self.row = None
        elif tag in ("h3", "h4") and self.h is not None:
            self.headings.append(re.sub(r"\s+", " ", "".join(self.h)).strip())
            self.h = None

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)
        if self.h is not None:
            self.h.append(data)


def anon(s):
    return "P" + hashlib.sha1(s.encode()).hexdigest()[:6]


def parse(html):
    t = Tables()
    t.feed(html.decode("utf-8"))
    return t.headings, [r for r in t.rows if r]


def diff_rows(label, jrows, prows, name_cols=2):
    def key(r):
        return tuple(r[:name_cols])

    jd = {}
    for r in jrows:
        jd.setdefault(key(r), []).append(r)
    pd = {}
    for r in prows:
        pd.setdefault(key(r), []).append(r)
    problems = 0
    if [key(r) for r in jrows] != [key(r) for r in prows]:
        if sorted(jd) == sorted(pd):
            print(f"  {label}: same rows, different order")
        else:
            only_j = [k for k in jd if k not in pd]
            only_p = [k for k in pd if k not in jd]
            print(
                f"  {label}: rows only in Java={len(only_j)} only in Python={len(only_p)}"
            )
            for k in only_j[:5]:
                print("    J-only", anon(" ".join(k)), jd[k][0][name_cols:])
            for k in only_p[:5]:
                print("    P-only", anon(" ".join(k)), pd[k][0][name_cols:])
            problems += 1
    for k in jd:
        if k in pd and jd[k] != pd[k]:
            problems += 1
            if problems <= 8:
                j, p = jd[k][0], pd[k][0]
                cols = [
                    (i, j[i] if i < len(j) else None, p[i] if i < len(p) else None)
                    for i in range(max(len(j), len(p)))
                    if (j[i] if i < len(j) else None) != (p[i] if i < len(p) else None)
                ]
                print(f"    {anon(' '.join(k))} differs:", cols[:6])
    return problems


def normalize_nan(jrows, prows):
    """Java prints NaN where Python prints 0 for a division by zero."""
    pmap = {tuple(r[:2]): r for r in prows}
    for r in jrows:
        p = pmap.get(tuple(r[:2]))
        if p:
            for i, v in enumerate(r):
                if (
                    v in ("NaN", "NaN%", "Infinity")
                    and i < len(p)
                    and p[i] in ("0.0", "0.0%")
                ):
                    r[i] = p[i]


def by_header(rows):
    """Reorder every row's columns into sorted header order."""
    if not rows:
        return rows
    header = rows[0]
    order = sorted(range(len(header)), key=lambda i: (i >= 2, header[i]))
    return [[r[i] if i < len(r) else None for i in order] for r in rows]


def compare_html(host, path, name_cols=2, columns_by_header=False):
    jh, jr = parse(fetch(JAVA, host, path))
    ph, pr = parse(fetch(PY, host, path))
    if columns_by_header:
        jr, pr = by_header(jr), by_header(pr)
    normalize_nan(jr, pr)
    print(f"{host.split('.')[0]} {path}: java rows={len(jr)} python rows={len(pr)}")
    if jh != ph:
        print("  headings differ:", jh, "|", ph)
    n = diff_rows("table", jr, pr, name_cols)
    if n == 0 and jh == ph:
        print("  IDENTICAL")
    return n


def compare_zip(host, path, java_path=None):
    jz = zipfile.ZipFile(io.BytesIO(fetch(JAVA, host, java_path or path)))
    pz = zipfile.ZipFile(io.BytesIO(fetch(PY, host, path)))
    print(
        f"{host.split('.')[0]} {path}: files java={jz.namelist()} python={pz.namelist()}"
    )
    total = 0
    for name in jz.namelist():
        j = jz.read(name).decode("utf-8")
        p = pz.read(name).decode("utf-8")
        jl = [line.rstrip("\r") for line in j.split("\n")]
        pl = [line.rstrip("\r") for line in p.split("\n")]
        if j == p:
            print(f"  {name}: byte-identical")
            continue
        if sorted(jl) == sorted(pl):
            print(f"  {name}: same lines, different order ({len(jl)} lines)")
            continue
        sj, sp = set(jl), set(pl)
        oj, op = (
            [line for line in jl if line not in sp],
            [line for line in pl if line not in sj],
        )
        total += 1
        print(
            f"  {name}: java lines={len(jl)} python={len(pl)} only-java={len(oj)} only-python={len(op)}"
        )
        for line in oj[:3]:
            print("    J:", re.sub(r"^[^,]*", lambda m: anon(m.group()), line)[:200])
        for line in op[:3]:
            print("    P:", re.sub(r"^[^,]*", lambda m: anon(m.group()), line)[:200])
    return total


if __name__ == "__main__":
    kind, host, path = sys.argv[1:4]
    if kind == "zip":
        compare_zip(host, path, sys.argv[4] if len(sys.argv) > 4 else None)
    else:
        compare_html(host, path, columns_by_header=(kind == "index"))
