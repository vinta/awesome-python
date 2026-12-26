---
name: scan-github-stars
description: Scan the maintainer's GitHub stars for README.md addition candidates; incremental by default, `full` rejudges stars judged before.
argument-hint: "[incremental | full]"
---

# Scan GitHub stars

A star scan turns the maintainer's GitHub stars into proposed additions. Every star the scan sees ends in one place: listed in README.md, excluded or rejected in `local/starred-scan.tsv`, or parked for another review. Judgment belongs to `audit-the-list` and the rules to CONTRIBUTING.md; this skill only sources candidates and records outcomes.

Work in the main checkout, not a git worktree. The ledger, `local/starred-scan.tsv`, is git-ignored, so a worktree starts without it: every star judged before comes back, and new rows are lost when the worktree is removed.

## 1. Scan

Run `uv run python .agents/skills/scan-github-stars/scripts/scan_github_stars.py`, adding `--full` when the argument is `full`. With no ledger yet, a plain run already covers every star. Print the drop and prune counts from stderr. Done when the candidate TSV is in hand.

## 2. Screen

Judge each candidate from its name, description, topics, and language against CONTRIBUTING Quality Requirement 1 (Serves Python Developers), and name the current use case it would compete in. The screen is loose: drop only what plainly fails, and pass anything uncertain on, since `audit-the-list` is the real judge. In a full scan, read the `prior` column as context and overturn a rejection only on new evidence.

Append each star you drop to `local/starred-scan.tsv` as it is decided, one `https://github.com/owner/repo<TAB>yyyy-mm-dd<TAB>reason` row (create the file with header `url	date	reason`), so an interrupted run keeps its work. The reason is `excluded: <why>`, or `listed: <entry> (<owner/repo>)` when README.md already lists the star's Python binding or client. Only append rows: the script reads the last row per repo, and it prunes rows for repos the maintainer no longer stars. A survivor no current use case fits is a structure question: carry it to review with its evidence. Done when every candidate is a ledger row, holds a target use case, or is a structure question.

## 3. Judge

Invoke `audit-the-list` once for all survivors, since each invocation loads the whole skill again: "Judge these proposed entries: <for each `section — subcategory` use case, its names, each with its GitHub repo>. Evidence and Verdicts steps only; report the verdicts back. No preview page, no README changes, no commits." A reject whose reason names an unlisted project as the better pick turns that project into a candidate too: judge it for the same use case and mark its source as found in the audit, not starred. Done when every survivor holds an add or reject verdict with a reason, and each add at cap names the entry it displaces.

## 4. Review

Run `preview-verdicts` over all use cases: survivors with kind `candidate` and verdict `add` or `reject`, displaced entries with kind `listed` and verdict `remove`, and structure questions with kind `structure` and verdict `park` or `restructure`. Quote any `prior` verdict in the reason. Seed `park` instead when a fact the verdict depends on could not be verified, such as after a failed lookup, except on an add where only the tier is in doubt; preserve its kind. Done when the maintainer's feedback is processed and they gave the go, as that skill defines it.

## 5. Record

A scan judges single entries, not whole sections, so it makes no sweep commit and no Last Audited line: either would date a section as audited that wasn't. Follow the rest of `audit-the-list` step 5, with one commit per change: `refactor: split <Section> into ...` for a restructure, then `audit: remove <entry> from <Section>` for a displaced entry, then `feat: add <entry> to <Section>`. A removal's body carries what step 5 asks of a sweep commit's.

- **Added**: when the entry links a different repo than the star (a Python binding or client of a starred engine), also append a ledger row for the star's URL with reason `listed: <entry> (<owner/repo>)`, since the script only recognizes a star whose own repo is linked.
- **Rejected**: a candidate with verdict `reject` gets a ledger row whose reason starts with `rejected: ` and gives its downloads and their source: `rejected: 8,566,258 downloads/month (ClickPy): <reason>`. A project found in the audit that the maintainer doesn't star gets no row, since the script would prune it: name it in the commit body when the run commits.
- **Parked**: leave listed entries in README.md. An unlisted repo with no prior decision needs no record. To reopen one excluded or rejected before, append `https://github.com/owner/repo<TAB>yyyy-mm-dd<TAB>parked` to the ledger. Its earlier rows stay as history, and a later `excluded: ` or `rejected: ` row drops the repo again.

Done when every candidate from step 1 is listed in README.md, a ledger row, or parked by the maintainer.
