---
name: audit-the-list
description: Use when the maintainer asks to audit, sweep, prune, re-check, or maintain README.md sections, or asks whether a listed or proposed entry deserves its slot or what a section is missing. Re-verifies every entry against the shortlist rules with live data, promotes or demotes challengers, restructures oversized use cases, prunes, and finds and judges additions.
argument-hint: "[all, specific sections, or none for a recommendation]"
---

# Audit the list

Read CONTRIBUTING.md first: it holds the rules (Admission, Evidence, Entry Ordering), and this skill is the process that applies them.

## 1. Scope

Resolve the scope from the arguments. Named sections mean exactly those, whether or not they were audited before (a re-run is how a past verdict gets rechecked). `all` is ambiguous — `AskUserQuestion` whether it means every section or only never-audited ones. Batch the work one Thematic Group per sitting. Done when the section list is settled.

With no arguments, or to see which sections were never audited, run `uv run python .agents/skills/audit-the-list/scripts/audit_priority.py` and print its ranking, then AskUserQuestion with the top four sections as options, the first marked Recommended, each description carrying its changed entries or its last-audit date. A renamed section loses its audit history and ranks as never audited; the script lists the orphaned subjects, so say so when that happens.

## 2. Evidence

**Find the candidates first.** Word each use case as the reader's job ("I want to mock AWS in tests") and search for what people answer. An audit that checks only listed entries can't see a missing one: the October 2026 Testing sweep passed over moto, which was added only in December, at 59M downloads/month. Search by the job rather than by tool names you already know, since your own recall favors libraries that are already popular. Look in:

- the official Python docs, and the docs of the frameworks and services the job involves
- the listed entries' own docs, for successors and comparison pages
- recent write-ups and discussions by people who use the tools

An unlisted tool that does the job and could hold a slot becomes a `candidate` row whose `source` is the page that named it (row kinds are the `preview-verdicts` skill's). A common job in the section that no use case covers becomes a `structure` row seeded `park`, unless the maintainer already declined that use case (`git log -i --grep=<topic>`). Skip this search when the run only judges named proposals.

Then fetch live evidence for every entry and candidate before judging anything:

- **Downloads/month**: the ClickPy sweep, `make fetch_pypi_downloads` from the repo root, when the `fetched_at` dates in `website/data/pypi_downloads.tsv` are more than 7 days old. Cross-check a few names with `uv run python website/fetch_pypi_downloads_via_pepy.py <name> ...`, or `https://pypistats.org/api/packages/{name}/recent` paced 8s or slower. pypistats excludes mirror/CI traffic; ClickPy and pepy include it — never mix sources within one comparison. Compare trends only between figures from September 2026 on: ClickPy and pypistats both fell in one step on 2026-08-25 (the median listed package by 30%, sphinx by 79%), so a drop from an earlier figure doesn't show lost demand. The sweep covers only README names, so for a candidate, or a monthly trend, query the same table (last 30 days, then calendar months, the current one partial):

  ```bash
  curl -sS 'https://sql-clickhouse.clickhouse.com/?user=demo' --data-binary "SELECT project, sumIf(count, date >= today() - 30 AND date < today()) AS last_30d, sumMap(map(formatDateTime(date, '%Y-%m'), count)) AS by_month FROM pypi.pypi_downloads_per_day WHERE project IN ('<name>', '<name>') AND date >= '2026-09-01' GROUP BY project"
  ```
- **Import counts**, for libraries: `python3 .agents/skills/audit-the-list/scripts/import_counts.py <module>[=<package>] ...` gives how many PyPI projects import the module in their latest release, and whether each of its 10 most-downloaded importers requires the package. Pass the package when its name differs from the module (`PIL=pillow`, `yaml=pyyaml`). Downloads far ahead of importers mean other packages pull it in, as SDKs pull in httpx2: run the `requires_dist` check (AGENTS.md) before that count backs a verdict. Entry order stays by downloads. Skip what nobody imports (CLI tools, themes, plugins, apps), which reads near zero, and expect web frameworks to read low, since apps rarely publish to PyPI.
- **Repo state**: archived flag, created date, stars, and description from `gh api repos/{owner}/{repo}`, and the last commit date from `gh api 'repos/{owner}/{repo}/commits?per_page=1'`; the GitLab API for GitLab-hosted projects. The Active rule counts commits, and `pushed_at` also moves on pushes to other branches: factory_boy's read 2026-01-01 when its last commit was 2025-12-14.
- **Status notice**: read the README and docs home page of every entry and proposed addition for a maintenance-mode, end-of-life, or successor notice. mkdocstrings passed every other check here while its docs home page said it was in maintenance mode.
- **Who names it**, for every candidate and every tier call: find people outside the project who chose it for this job. Search results and their summaries only lead to a page; open it and cite what it says, with its author and date.
  - **Projects that depend on it**: the `required` importers from `import_counts.py`. Leave out ones by the same author (Flask-SocketIO requires python-socketio, and Miguel Grinberg writes both), and count `optional` ones as weak evidence.
  - **Other projects' official docs**: WebSearch with `allowed_domains` set to the frameworks and services the job involves. socket.io's own docs list python-socketio as the Python server. Official pages can lag, so check that they are current.
  - **Developers' own experience**: WebSearch, plus Hacker News comments at `https://hn.algolia.com/api/v1/search?query=<name>&tags=comment`. Search for people leaving it ("moved away from <name>") as well as adopting it. These are often scarce, so write "none found" rather than count silence against it.
  - **Not evidence**: a vendor's comparison or an unsigned "best tools" page, since vendors tend to rank themselves first.
- **PyPI metadata** (`https://pypi.org/pypi/{name}/json`) wherever a name might not be the canonical package — ownership collisions and wrong display names surface here. Wrong-package cache rows are common: the sweep looks up README display names, so when the display name differs from the canonical package, the row silently measures an unrelated squatter or a dead predecessor. When a famous entry shows a count that looks off (too small, or absurdly round), verify identity before citing it. When the row measures the wrong package, map the README name to the canonical package in `website/data/pypi_name_overrides.json` with a reason and re-run the sweep, so the fix outlasts this audit and every compared count still comes from ClickPy. A name already mapped there is kept on purpose, so don't propose renaming it.

Done when every use case has been searched for candidates, or the run judges only named proposals; every entry and candidate has downloads (or a stated no-signal reason), repo state, a status-notice check, and a confirmed PyPI name; every library also has its import count; and every candidate and tier call has a source that names it or a note that none was found.

## 3. Verdicts

Draft a verdict and reason for every entry, restructure before cap: decide Splits, mints, and re-homes first — cutting before restructuring destroys entries — then apply the cap tier by tier, including promotions and demotions between obvious choice and challenger. Where fresh evidence contradicts the standing verdict, say so in the reason instead of silently keeping the seed. A candidate rejected before, in an earlier audit commit (`git log -i --grep=<name>`), seeds as reject from that record unless there is new evidence. Judge a proposal from a PR from scratch when only a commit records its rejection. Check every description in scope against CONTRIBUTING.md Description Style, since taglines copied verbatim often break it; put each fix in its row's reason as old and new text, so the maintainer reviews it with the verdict.

Judge each candidate by these questions in order, and seed reject at the first "no". The last two and the at-cap advice below are guidance for seeding, not admission rules: the maintainer often keeps what they would drop, so when only one of those decides a reject, say so in the reason along with the best case for adding.

1. **Does it meet CONTRIBUTING.md's Quality Requirements?**
2. **Does it do this job itself?** An add-on, an engine with no Python API of its own, or a tool for a neighboring job doesn't: django-filter filters querysets for an API framework but isn't one, and dolphie monitors MySQL but isn't a query shell.
3. **Would someone starting this job today choose it?** Weigh who names it, and its downloads after setting aside what other packages pull in. An old tool's downloads stay high long after new projects move on, because existing projects rarely switch.
4. **Is there a case where a reader should pick it over each listed entry?** Put that case in the reason: "for code that calls AWS through boto3; responses only mocks requests". A candidate for the same cases as a listed entry has to do them better, and then displaces it.

A candidate that passes all four is an add when it also fits CONTRIBUTING.md's definition of an obvious choice or a challenger, and a reject when it fits neither. At the cap, name the listed entry it displaces because that one answers the reader's question worse; when none does, propose a split or reject it. An empty slot is never a reason to add.

## 4. Review and go

Run the `preview-verdicts` skill for the maintainer's review. Change README.md only on their explicit go.

## 5. Execute

When the run opens a branch, name it `audit/<section-slug>`, such as `audit/documentation`. One commit per section, with the subject `audit: sweep <Section>`, since `scripts/audit_priority.py` dates an audit only from a commit subject starting `audit: sweep`, `prune: sweep`, or `style: audit`, or from a Last Audited line in `docs/audit-logs.md`: body lists each removal with its reason and downloads figure, naming the figure's source and fetch date so a later audit can tell whether a trend compares like with like, and each rejected candidate with its reason, since `docs/audit-logs.md` doesn't record rejections; restructures, tier moves, reorders, and description fixes ride the same commit. Each added entry gets its own `feat: add <entry> to <Section>` commit after the sweep commit. Name each demotion into the Second Tier in the body as `Second Tier: <entry>`, since nothing in README.md marks it and later work reads it from these bodies. A line under Overrides in `docs/audit-logs.md` stands only while the entry still breaks the rule it covers: delete it in the same commit once the entry meets that rule, since git keeps the history. A restructure that renames or dissolves a category or subcategory adds `"old path": "new path"` to `website/data/redirects.json` in that commit, so the old URL keeps its search ranking; the build fails when a redirect target no longer exists, so a later rename also updates the entries pointing at the renamed path. Format-only outcomes (no removals) are a single style commit whose subject starts `style: audit <Section>`. When an audit of a whole section needs no sweep or style commit, it gets a line under Last Audited in `docs/audit-logs.md` instead (`- <Section> -- <yyyy-mm-dd>, no changes.`, or `additions only.`, replacing its earlier line), committed with any rejected candidates in the body. Commit that line after the adds, since the script counts later ones as changes since the audit. `make test-python` before every commit. After the last add or rename, re-run the ClickPy sweep, since new names have no cache row and the build would count them without downloads. A rename can also expose an entry to the sweep for the first time, and no automatic check catches it: the sweep queries only names matching `PYPI_NAME_RE`, so `uv audit` was skipped, but `uv-audit` matched an unrelated third-party package by rocshers. For each renamed entry, fetch `https://pypi.org/pypi/{new-name}/json` and confirm the package is the project the entry links to; when it is not, add a null entry to `website/data/pypi_name_overrides.json` with the reason. Only `(part of X)` entries are guarded automatically, by `test_bundled_entries_are_never_queried_on_pypi`; before proposing a broader check, read [references/rename-checks.md](references/rename-checks.md), which records two that were measured and rejected. Then `make build`. Generic commit helpers tend to split a section audit into structural and per-subcategory commits — if that happens, squash back to one sweep commit per section. Done when the tree is clean, tests passed before each commit, and the build count reconciles with the adjudicated changes.

## 6. Record

A conclusion that outlives the sitting goes into the repo before the audit ends: admission or evidence rules into CONTRIBUTING.md, repo process and environment facts into AGENTS.md. Done when nothing the next audit needs is stranded in conversation.
