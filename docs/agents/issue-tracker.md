# Issue tracker: Linear

Issues and specs for this repo live in Linear, not GitHub Issues.

- **Workspace**: `demschooltools`
- **Team**: `DEM` (issue keys look like `DEM-123`)
- **Projects**: https://linear.app/demschooltools/team/DEM/projects/all

Use the Linear MCP connector's tools for all operations (`list_issues`, `get_issue`, `save_issue`, `save_comment`, `list_comments`, `list_issue_labels`, `save_issue_label`, etc.). If no Linear tools are available in the session, stop and ask the user to connect the Linear connector; don't fall back to `gh issue` or local files.

## Conventions

- **Create an issue**: first check `list_issues` for a duplicate, then `save_issue` (no `id`) in team `DEM`. Put it in the relevant project when one is obvious from context; otherwise leave it unassigned to a project.
- **Read an issue**: `get_issue` with the `DEM-<n>` identifier, plus `list_comments` for the discussion.
- **List issues**: `list_issues` filtered by team `DEM`, plus state / label / project filters as needed.
- **Comment on an issue**: `save_comment`.
- **Apply / remove labels**: `save_issue` with `id` plus `addLabels` / `removeLabels` (not `labels`, which replaces the whole set). Labels are team-level; check `list_issue_labels` for `DEM`, and if a triage label doesn't exist yet, create it once with `save_issue_label` rather than inventing a variant.
- **Close**: `save_issue` with `id` to move the issue to a completed state (e.g. `Done`) or, for won't-fix, a canceled state (check `list_issue_statuses` for `DEM`'s names), and leave a comment explaining why.

## When a skill says "publish to the issue tracker"

Create a Linear issue in team `DEM`.

## When a skill says "fetch the relevant ticket"

`get_issue` on the `DEM-<n>` identifier, then `list_comments`.

## Wayfinding operations

Used by `/wayfinder`. The **map** is a single parent issue with **child** issues as tickets.

- **Map**: a single issue labelled `wayfinder:map`, holding the Notes / Decisions-so-far / Fog body.
- **Child ticket**: a Linear sub-issue of the map (set the parent when creating). Labels: `wayfinder:<type>` (`research`/`prototype`/`grilling`/`task`). Once claimed, the ticket is assigned to the driving dev.
- **Blocking**: Linear's native "blocked by" issue relations. A ticket is unblocked when every blocker is in a completed or canceled state.
- **Frontier query**: list the map's open sub-issues, drop any with an open blocker or an assignee; first in map order wins.
- **Claim**: assign the ticket to the current user, the session's first write.
- **Resolve**: comment the answer, move the ticket to `Done`, then append a context pointer (gist + link) to the map's Decisions-so-far.
