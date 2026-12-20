---
name: audit-the-list
description: Use when the maintainer asks to audit, sweep, prune, re-check, or maintain README.md sections, or asks whether a listed or proposed entry deserves its slot. Re-verifies every entry against the shortlist rules with live data, promotes or demotes challengers, restructures oversized use cases, prunes, and judges proposed additions. For the open PR queue, use review-prs, which delegates its admission judgment here.
argument-hint: "[all, specific sections, or none for a recommendation]"
---

# Audit the list

An Audit re-runs the admission test over live sections of README.md: every entry re-verified against current data, tiers reassessed, structure reconsidered, then the maintainer adjudicates and the result is committed. The rules live in CONTRIBUTING.md (Admission, Evidence, Entry Ordering) — this skill is the process that applies them, not a second copy of them.

## 1. Scope

Resolve the scope from the arguments. Named sections mean exactly those, whether or not they were audited before (a re-run is how a past verdict gets rechecked). `all` is ambiguous — `AskUserQuestion` whether it means every section or only never-audited ones. Batch the work one Thematic Group per sitting. Done when the section list is settled.

With no arguments, or to see which sections were never audited, run `uv run python .agents/skills/audit-the-list/scripts/audit_priority.py` and print its ranking, then AskUserQuestion with the top four sections as options, the first marked Recommended, each description carrying its changed entries or its last-audit date. A renamed section loses its audit history and ranks as never audited; the script lists the orphaned subjects, so say so when that happens.

## 2. Evidence

Fetch live evidence for every entry in scope before judging anything (AGENTS.md verification rule):

- **Downloads/month**: `cd website && uv run python fetch_pypi_downloads_via_clickpy.py` — free keyless ClickPy sweep of the full README, sole writer of `data/pypi_downloads.tsv`, every row stamped with its `fetched_at` date. A cache whose `fetched_at` is within the last 7 days is current enough for verdicts — skip the sweep; older than that, re-run it (costs ~1s). Cross-checks print to stdout, take explicit names, and never touch the cache: `fetch_pypi_downloads_via_bigquery.py <name> ...` (canonical source, maintainer's own GCP account, `--dry-run` first — the docstring carries the cost constraints), `fetch_pypi_downloads_via_pepy.py <name> ...` (needs `PEPY_TECH_API_KEY` in repo-root `.env`, throttled to 5 requests/minute), or `https://pypistats.org/api/packages/{name}/recent` paced 8s or slower. pypistats excludes mirror/CI traffic; ClickPy, BigQuery, and pepy include it — never mix sources within one comparison.
- **Import counts**, for libraries: `curl -s https://py-code.org/badge/<module>.svg | grep -o 'used by: [^<"]*' | head -1` gives how many PyPI projects import the module in their latest release, keyed by import name (`PIL`, `yaml`). Downloads far ahead of importers mean other packages pull it in, as SDKs pull in httpx2: run the `requires_dist` check (AGENTS.md) before that count backs a verdict. Entry order stays by downloads. Skip what nobody imports (CLI tools, themes, plugins, apps), which reads near zero, and expect web frameworks to read low, since apps rarely publish to PyPI.
- **Repo state**: archived flag, last push, created date, stars, description — `gh api repos/{owner}/{repo}`, GitLab API for GitLab-hosted projects.
- **PyPI metadata** (`https://pypi.org/pypi/{name}/json`) wherever a name might not be the canonical package — ownership collisions and wrong display names surface here. Wrong-package cache rows are common: the sweep looks up README display names, so when the display name differs from the canonical package, the row silently measures an unrelated squatter or a dead predecessor. When a famous entry shows a count that looks off (too small, or absurdly round), verify identity before citing it. When the row measures the wrong package, map the README name to the canonical package in `website/data/pypi_name_overrides.json` with a reason and re-run the sweep, so the fix outlasts this audit and every compared count still comes from ClickPy.

Done when every entry in scope has downloads (or a stated no-signal reason), repo state, and a confirmed PyPI name, and every library also has its import count.

## 3. Verdicts

Draft a verdict and reason for every entry, restructure before cap: decide Splits, mints, and re-homes first — cutting before restructuring destroys entries — then apply the cap tier by tier, including promotions and demotions between obvious choice and challenger. Ground every reason in the fetched evidence; label anything unverifiable as a judgment call. Where fresh evidence contradicts the standing verdict, say so in the reason instead of silently keeping the seed. A proposed addition under `docs/audit-logs.md` "Rejected Additions" seeds as reject from that line. Check every description in scope against CONTRIBUTING.md Description Style, since taglines copied verbatim often break it; put each fix in its row's reason as old and new text, so the maintainer reviews it with the verdict.

## 4. Review and go

Run the `preview-verdicts` skill: it generates the interactive review page and defines how the maintainer's feedback JSON comes back and gets processed. Their verdicts are final. Before touching README.md, get an explicit go.

## 5. Execute

When the run opens a branch, name it `audit/<section-slug>`, such as `audit/documentation`. One commit per section, with the subject `audit: sweep <Section>`, since `scripts/audit_priority.py` dates an audit only from a commit subject starting `audit: sweep`, `prune: sweep`, or `style: audit`, or from a Last Audited line in `docs/audit-logs.md`: body lists each removal with its reason and downloads figure, naming the figure's source and fetch date so a later audit can tell whether a trend compares like with like; restructures, tier moves, and reorders ride the same commit. Name each demotion into the Second Tier in the body as `Second Tier: <entry>`, since nothing in README.md marks it and later work reads it from these bodies. A restructure that renames or dissolves a category or subcategory adds `"old path": "new path"` to `website/data/redirects.json` in that commit, so the old URL keeps its search ranking; the build fails when a redirect target no longer exists, so a later rename also updates the entries pointing at the renamed path. Format-only outcomes (no removals) are a single style commit whose subject starts `style: audit <Section>`. A section whose audit changes nothing gets a line under Last Audited in `docs/audit-logs.md` instead (`- <Section> -- <yyyy-mm-dd>, no changes.`, replacing its earlier line), committed. `make test` before every commit. After the last add or rename, re-run the ClickPy sweep, since new names have no cache row and the build would count them without downloads. A rename can also expose an entry to the sweep for the first time, and no automatic check catches it: the sweep queries only names matching `PYPI_NAME_RE`, so `uv audit` was skipped, but `uv-audit` matched an unrelated third-party package by rocshers. For each renamed entry, fetch `https://pypi.org/pypi/{new-name}/json` and confirm the package is the project the entry links to; when it is not, add a null entry to `website/data/pypi_name_overrides.json` with the reason. Only `(part of X)` entries are guarded automatically, by `test_bundled_entries_are_never_queried_on_pypi`; before proposing a broader check, read [references/rename-checks.md](references/rename-checks.md), which records two that were measured and rejected. Then `make build`. Generic commit helpers tend to split a section audit into structural and per-subcategory commits — if that happens, squash back to one commit per section. Done when the tree is clean, tests passed before each commit, and the build count reconciles with the adjudicated changes.

## 6. Record

A conclusion that outlives the sitting goes into the repo before the audit ends: admission or evidence rules into CONTRIBUTING.md, repo process and environment facts into AGENTS.md. Done when nothing the next audit needs is stranded in conversation.
