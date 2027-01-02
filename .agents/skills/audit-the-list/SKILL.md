---
name: audit-the-list
description: Use when the maintainer asks to audit, sweep, prune, or re-check README.md sections, whether a listed or proposed entry deserves its slot, or what a section is missing. Judges entries and candidates against live data, then commits what the maintainer approves. Not for finding candidates in GitHub stars (`scan-github-stars`) or applying pasted review feedback (`preview-verdicts`).
argument-hint: "[all, specific sections, or none for a recommendation]"
---

# Audit the list

Read CONTRIBUTING.md first: it holds the rules (Admission, Evidence, Entry Ordering), and this skill is the process that applies them. Ask the maintainer through `AskUserQuestion` in Claude Code or `request_user_input` in Codex.

## 1. Scope

- **Named sections**: exactly those, even when audited before, since a re-run is how a past verdict gets rechecked.
- **`all`**: ask whether it means every section or only never-audited ones.
- **No arguments**, or to see which sections were never audited: run `uv run python .agents/skills/audit-the-list/scripts/audit_priority.py` and print its ranking. Then ask with the top four sections as options, the first marked Recommended, each description carrying its changed entries or its last-audit date. A renamed section loses its audit history and ranks as never audited; the script lists the orphaned subjects, so say so when that happens.

Batch the work one Thematic Group per sitting.

## 2. Evidence

### Find the candidates

Skip this search when the run only judges named proposals. Otherwise do it first, since an audit that checks only listed entries can't see a missing one: the October 2026 Testing sweep passed over moto, at 59M downloads/month. Word each use case as the reader's job ("I want to mock AWS in tests") and search for what people answer, not for tool names you already know, since your own recall favors libraries that are already popular. Look in:

- the official Python docs, and the docs of the frameworks and services the job involves
- the listed entries' own docs, for successors and comparison pages
- recent write-ups and discussions by people who use the tools
- the "You might also like" list on a listed entry's Trendshift page, as a lead and never as evidence, since it picks similar repos in any language. Open <https://trendshift.io> in a browser and search for `{owner}/{repo}`: page URLs use numeric IDs, and its `robots.txt` disallows `/api/`.

An unlisted tool that does the job and could hold a slot becomes a `candidate` row whose `source` is the page that named it (row kinds are the `preview-verdicts` skill's). A common job in the section that no use case covers becomes a `structure` row seeded `park`, unless the maintainer already declined that use case (`git log -i --grep=<topic>`).

### Fetch the evidence

Fetch all of it for every entry and candidate before judging any. Run every command from the repo root.

- **Downloads/month**: run the ClickPy sweep, `make fetch_pypi_downloads`, when the `fetched_at` dates in `website/data/pypi_downloads.tsv` are more than 7 days old. It covers only README names, so for a candidate, or a monthly trend, query the same table (last 30 days, then calendar months, the current one partial):

  ```bash
  curl -sS 'https://sql-clickhouse.clickhouse.com/?user=demo' --data-binary "SELECT project, sumIf(count, date >= today() - 30 AND date < today()) AS last_30d, sumMap(map(formatDateTime(date, '%Y-%m'), count)) AS by_month FROM pypi.pypi_downloads_per_day WHERE project IN ('<name>', '<name>') AND date >= '2026-09-01' GROUP BY project"
  ```

  - To cross-check a few names, run `uv run python website/fetch_pypi_downloads_via_pepy.py <name> ...`, or fetch `https://pypistats.org/api/packages/{name}/recent` 8s or more apart. pypistats excludes mirror and CI traffic while ClickPy and pepy include it, so never mix sources within one comparison.
  - Compare trends only between figures from September 2026 on. ClickPy and pypistats both fell in one step on 2026-08-25 (the median listed package by 30%), so a drop from an earlier figure doesn't show lost demand.
- **Import counts**, for libraries: `python3 .agents/skills/audit-the-list/scripts/import_counts.py <module>[=<package>] ...` gives how many PyPI projects import the module in their latest release, and whether each of its 10 most-downloaded importers requires the package. Pass the package when its name differs from the module (`PIL=pillow`). Downloads far ahead of importers mean other packages pull it in, as SDKs pull in httpx2: run the `requires_dist` check (AGENTS.md) before that count backs a verdict. Entry order stays by downloads. Skip what nobody imports (CLI tools, themes, plugins, apps), which reads near zero, and expect web frameworks to read low, since apps rarely publish to PyPI.
- **Repo state**: archived flag, created date, stars, and description from `gh api repos/{owner}/{repo}`, and the last commit date from `gh api 'repos/{owner}/{repo}/commits?per_page=1'`; the GitLab API for GitLab-hosted projects. The Active rule counts commits, and `pushed_at` also moves on pushes to other branches: factory_boy's read 2026-01-01 when its last commit was 2025-12-14.
- **Status notice**: read the README and docs home page for a maintenance-mode, end-of-life, or successor notice. mkdocstrings passed every other check here while its docs home page said it was in maintenance mode.
- **Who names it**, for every candidate and every tier call: find people outside the project who chose it for this job. Search results and their summaries only lead to a page; open it and cite what it says, with its author and date.
  - **Projects that depend on it**: the `required` importers from `import_counts.py`. Leave out ones by the same author (Flask-SocketIO requires python-socketio, and Miguel Grinberg writes both), and count `optional` ones as weak evidence.
  - **Other projects' official docs**: web search limited to the domains of the frameworks and services the job involves. socket.io's own docs list python-socketio as the Python server. Official pages can lag, so check that they are current.
  - **Developers' own experience**: web search, plus Hacker News comments at `https://hn.algolia.com/api/v1/search?query=<name>&tags=comment&typoTolerance=false&queryType=prefixNone`. Keep the last two parameters: without them, none of the top 20 results for `moto` contained the word. When the name means something else too, add a word from the job, as in `moto%20aws`, since `moto` alone finds Motorola phones. Search for people leaving it ("moved away from <name>") as well as adopting it. These are often scarce, so write "none found" rather than count silence against it.
  - **Not evidence**: a vendor's comparison or an unsigned "best tools" page, since vendors tend to rank themselves first.
- **PyPI identity** (`https://pypi.org/pypi/{name}/json`), wherever the display name might not be the canonical package or a famous entry's count looks off (too small, or absurdly round). The sweep looks up display names, so a wrong one silently measures a squatter or a dead predecessor. Map such a name to the canonical package in `website/data/pypi_name_overrides.json` with a reason and re-run the sweep, so the fix outlasts this audit and every compared count still comes from ClickPy. A name already mapped there is kept on purpose, so don't propose renaming it.

Done when every use case has been searched for candidates, or the run judges only named proposals; every entry and candidate has downloads (or a stated no-signal reason), repo state, a status-notice check, and a confirmed PyPI name; every library also has its import count; and every candidate and tier call has a source that names it or a note that none was found.

## 3. Verdicts

Draft a verdict and reason for every entry and candidate.

- Restructure before applying the cap: decide splits, mints, and re-homes first, since cutting first destroys entries a split would have kept. Then apply the cap tier by tier, including promotions and demotions between obvious choice and challenger.
- Where fresh evidence contradicts the standing verdict, say so in the reason instead of silently keeping the seed.
- A candidate rejected in an earlier audit commit (`git log -i --grep=<name>`) seeds as reject from that record unless there is new evidence. Judge a proposal from a PR from scratch when only a commit records its rejection.
- Check every description in scope against the project's current README and docs, and against CONTRIBUTING.md Description Length and Description Style. Fix one that is wrong, outdated, or breaks those rules; leave one that is accurate but worded differently from the project's tagline. Put each fix in its row's reason as old and new text, so the maintainer reviews it with the verdict.

Judge each candidate by these questions in order, and seed reject at the first "no". The last two and the at-cap advice below are guidance for seeding, not admission rules: the maintainer often keeps what they would drop, so when only one of those decides a reject, say so in the reason along with the best case for adding.

1. **Does it meet CONTRIBUTING.md's Quality Requirements?**
2. **Does it do this job itself?** An add-on, an engine with no Python API of its own, or a tool for a neighboring job doesn't: django-filter filters querysets for an API framework but isn't one, and dolphie monitors MySQL but isn't a query shell.
3. **Would someone starting this job today choose it?** Weigh who names it, and its downloads after setting aside what other packages pull in. An old tool's downloads stay high long after new projects move on, because existing projects rarely switch.
4. **Is there a case where a reader should pick it over each listed entry?** Put that case in the reason: "for code that calls AWS through boto3; responses only mocks requests". A candidate for the same cases as a listed entry has to do them better, and then displaces it.

A candidate that passes all four is an add when it also fits CONTRIBUTING.md's definition of an obvious choice or a challenger, and a reject when it fits neither. At the cap, name the listed entry it displaces because that one answers the reader's question worse; when none does, propose a split or reject it. An empty slot is never a reason to add.

## 4. Review and go

Run the `preview-verdicts` skill for the maintainer's review. Change README.md only on their go, as that skill defines it.

## 5. Execute

When the run opens a branch, name it `audit/<section-slug>`, such as `audit/documentation`. Run `make test-python` before every commit.

**Sweep commit**: one per section, holding its removals, restructures, tier moves, and reorders. Tell any commit helper so, since helpers tend to split it by subcategory; squash it back if one does.

- `scripts/audit_priority.py` dates an audit only from a commit subject starting `audit: sweep`, `prune: sweep`, or `style: audit`, or from a Last Audited line. Use `audit: sweep <Section>`, or `style: audit <Section>` when only format changed.
- The body lists each removal with its reason and downloads figure, naming the figure's source and fetch date so a later audit can tell whether a trend compares like with like. It also lists each rejected candidate with its reason, since `docs/audit-logs.md` doesn't record rejections, and each demotion into the Second Tier as `Second Tier: <entry>`, since nothing in README.md marks it and later work reads it from these bodies.
- A line under Overrides in `docs/audit-logs.md` stands only while the entry still breaks the rule it covers: delete it in this commit once the entry meets that rule, since git keeps the history.
- A restructure that renames or dissolves a category or subcategory adds `"old path": "new path"` to `website/data/redirects.json` in this commit, so the old URL keeps its search ranking. The build fails on a redirect whose target no longer exists, so also update entries pointing at the renamed path.

**Description fixes**: one `docs: fix <Section> descriptions` commit per section, after its sweep commit, so a wording fix can be reverted without restoring removed entries.

**Added entries**: one `feat: add <entry> to <Section>` commit each, after the sweep commit. Commit both on a branch and land it with `git merge --no-ff`, since the script reads adds after the sweep as part of the audit only when a merge commit holds them all.

**No sweep commit**: when an audit of a whole section needed none, commit a line under Last Audited in `docs/audit-logs.md` (`- <Section> -- <yyyy-mm-dd>, no changes.`, `additions only.`, or `description fixes only.`), replacing its earlier line, with any rejected candidates in the body. Commit it after the adds, since the script counts later ones as changes since the audit.

After the last add or rename, re-run the ClickPy sweep, since new names have no cache row and the build would count them without downloads. After a rename, also follow [references/rename-checks.md](references/rename-checks.md) to confirm the sweep measures the right package; read it too before proposing an automatic check for that. Then run `make build`.

Done when the tree is clean, tests passed before each commit, and the build count reconciles with the adjudicated changes.

## 6. Record

Before the audit ends, put each conclusion a later audit needs into the repo: admission or evidence rules into CONTRIBUTING.md, repo process and environment facts into AGENTS.md.
