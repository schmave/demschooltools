"""
Fetch the same page from main's Play app and from Django, and diff them.

    uv run python compare.py html|index|zip HOST PATH

html:  diff every table cell by position.
index: like html, but match columns by header (for columns in HashMap order).
zip:   diff each CSV in a zip download.

Run it from django/: it uses the parsing in dst/html_tables.py, which the
Java parity tests use too.

Env: COOKIE_FILE (required), JAVA_URL (default http://localhost:9100),
PY_URL (default http://localhost:8100). Names are printed as short hashes.
"""

import hashlib
import os
import re
import sys
import urllib.request

sys.path.insert(0, os.getcwd())

from dst.html_tables import (  # noqa: E402
    columns_by_header,
    csv_files_in_zip,
    match_java_blank_first_cell,
    match_java_divide_by_zero,
    parse_tables,
)

JAVA = os.environ.get("JAVA_URL", "http://localhost:9100")
PY = os.environ.get("PY_URL", "http://localhost:8100")
COOKIE = open(os.environ["COOKIE_FILE"]).read().strip()


def fetch(base, host, path):
    req = urllib.request.Request(base + path, headers={"Host": host, "Cookie": COOKIE})
    with urllib.request.urlopen(req, timeout=900) as r:
        return r.read()


def anon(s):
    return "P" + hashlib.sha1(s.encode()).hexdigest()[:6]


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


def compare_html(host, path, name_cols=2, by_header=False):
    jh, jr = parse_tables(fetch(JAVA, host, path).decode("utf-8"))
    ph, pr = parse_tables(fetch(PY, host, path).decode("utf-8"))
    if by_header:
        jr, pr = columns_by_header(jr), columns_by_header(pr)
    match_java_divide_by_zero(jr, pr)
    print(f"{host.split('.')[0]} {path}: java rows={len(jr)} python rows={len(pr)}")
    if jh != ph:
        print("  headings differ:", jh, "|", ph)
    n = diff_rows("table", jr, pr, name_cols)
    if n == 0 and jh == ph:
        print("  IDENTICAL")
    return n


def compare_zip(host, path):
    jz = csv_files_in_zip(fetch(JAVA, host, path))
    pz = csv_files_in_zip(fetch(PY, host, path))
    print(f"{host.split('.')[0]} {path}: files java={list(jz)} python={list(pz)}")
    total = 0
    for name in jz:
        j, p = jz[name], pz[name]
        # Java's "" for an empty first cell reads the same in a spreadsheet.
        jl = match_java_blank_first_cell(j.splitlines())
        pl = p.splitlines()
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
        compare_zip(host, path)
    else:
        compare_html(host, path, by_header=(kind == "index"))
