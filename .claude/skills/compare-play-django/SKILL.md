---
name: compare-play-django
description: Compare a Django page converted from Play against main's Play page, side by side on the local copy of production data. Use after converting a Play view to Django, or when asked to check that Django and Java output match.
---

# Compare Play and Django output

The goal is **parity**: every difference between the two outputs is either fixed or written down as an accepted difference. Steps run from the repo root unless they say otherwise. Keep scratch files (cookie, logs, results) in the session scratchpad, written below as `$SCRATCH`.

The local Postgres database is a copy of production: real people's names, attendance and contact data. Report differences with the hashed names `compare.py` prints, and never show names in chat or notes.

## 1. Start main's Play on port 9100

The developer usually has their own Play on 9000 and Django on 8000. Leave those alone and run your own copies on other ports.

```bash
git fetch origin
git worktree add --detach .claude/worktrees/java-main origin/main
ln -s "$PWD/node_modules" .claude/worktrees/java-main/node_modules
```

Then, from the worktree, run Play in the background:

```bash
tail -f /dev/null | ./sbt.sh -Dsbt.supershell=false -Dsbt.color=false "run 9100" > $SCRATCH/play-main.log 2>&1
```

- `tail -f /dev/null` keeps stdin open; Play stops `run` on EOF.
- The node_modules link exists because Play's run hook starts `npm run watch`. The root `package.json` matches on both branches.
- sbt-dotenv reads `.env` from the worktree, where git already put it. Never read or print `.env`.
- Wait for `Listening for HTTP on ...:9100` in the log. Play compiles on the first request, which takes minutes, so give that first curl a long timeout.

Done when a request to port 9100 (step 3) returns 200.

## 2. Start a comparison Django on port 8100

Run your own Django so you know which code it serves. From `django/`, in the background:

```bash
uv run manage.py runserver 8100 > $SCRATCH/django-8100.log 2>&1
```

It reloads on code changes. The development settings allow every school's `.demschooltools.com` host.

## 3. Sign requests as an all-access user

IP-based access only grants view-JC, so the requests need a session. Find an active user with no organization and the `all-access` role (`User.objects.filter(organization__isnull=True)`). Such a user passes role checks in every school, in both apps. From `django/`:

```bash
uv run python ../.claude/skills/compare-play-django/scripts/make_cookie.py USER_ID $SCRATCH/cookie.txt
export COOKIE_FILE=$SCRATCH/cookie.txt
```

The school comes from the `Host` header. Use `<school>.demschooltools.com` hosts: Play's host filter allows `.demschooltools.com`. Get the hosts from `OrganizationHost`.

## 4. Pick schools and dates

Rank schools by `AttendanceDay` count (or whatever table the page reads), then choose a set that covers every setting the page's code branches on. For attendance that meant partial days, per-person rules, off-campus time, percentages shown, and `euro_dates`. Check each school's `Organization` fields and `dst/org_config.py`.

Pick dates inside each school's data. The current school year is often empty in the local copy, so pass explicit dates. Take the query parameter names from the Play route in `conf/routes` on main. Django must use the same names, so that old links keep working; a name that differs is a bug to fix.

## 5. Compare

Run `scripts/compare.py` from `django/`. Its docstring describes the modes (`html`, `index`, `zip`). Write one shell loop per page over schools × dates, and save the output to `$SCRATCH/results.txt`.

Look up every difference until you know its cause. Tools that worked:
- **Day-by-day checks:** in `uv run manage.py shell`, recompute a value with Java's exact logic beside the Python function, and count the days that differ by category.
- **Masked CSV lines:** replace letters with `x` to look at quoting and whitespace without exposing names.

Known traps in the comparison itself:
- **Rows match by the first two cells** (first and last name). Two people with the same name pair up wrongly and show large false differences.
- **Java keeps maps in `HashMap` order**, so its column and row order is effectively random. Use `index` mode, and don't treat row order as a difference.
- **Java prints `NaN` and `Infinity`** for divisions by zero. `compare.py` already treats Java's `NaN`/`Infinity` and Python's `0.0` as equal.

Done when every remaining line in the results is explained: either fixed in Django, or listed as an accepted difference that the user has confirmed.

## 6. Fix, retest, record

- **Fixes:** fix each real difference in Django, add a test for it in the app's `tests.py`, and rerun step 5. Where the difference comes from a kind of data, add that case to the test school (step 7) too.
- **Choices for the user:** where Java's behaviour looks like a bug (negative hours, for example), ask the user which output they want before matching Java.
- **Record:** mark each accepted difference in the code with a `# Differs from Java:` comment saying what Java did, and list it in the page's findings file. For attendance that's [attendance-findings.md](attendance-findings.md); start a new file for a new area. `grep -rn "Differs from Java" django/` should find every entry in the findings file, and nothing that isn't in it.
- **Cleanup:** stop servers 9100 and 8100, then run `git worktree remove .claude/worktrees/java-main` when the user is finished looking.

## 7. Update the Java parity tests

`dst/attendance_test_data.py` builds a made-up school whose data covers the edge cases. `JavaAttendanceParityTests` in `dst/tests.py` builds it in the test database and compares Django's pages with Java's saved output (`dst/test_data/java_attendance.json`). The pages are listed in `PAGES`, and the accepted differences in `EXPECTED_DIFFERENCES`. Because the data is made up, the saved output can be committed, and the test runs without Play.

Recapture Java's output whenever the test school's data or `PAGES` changes, with Play running from step 1. From `django/`:

```bash
uv run manage.py seed_attendance_test_data --replace
uv run python ../.claude/skills/compare-play-django/scripts/capture_java_attendance.py
uv run manage.py test --keepdb dst.tests.JavaAttendanceParityTests
```

- **Play caches each school by host name for 60 seconds** (`Utils.getOrg`), so after a settings change it keeps serving the old ones. To make Play reload a school, ask for it under a host Play hasn't seen: the capture script adds a temporary `OrganizationHost` with a random `.demschooltools.com` name for each variant, and deletes it afterwards. The same trick works by hand in step 5.
- **A new difference** goes in `EXPECTED_DIFFERENCES` only once the user has accepted it, with its `# Differs from Java:` comment and findings entry.
- **Another area** (not attendance) gets its own test-data module, `PAGES` list and saved output, built the same way.

Done when the parity tests pass on the recaptured output.
