# Contributing

awesome-python is a shortlist, not a catalog. Each use case lists only its obvious choices, and most rejections mean "the use case is full", not "your project is bad".

Before opening a PR, read the part that matches it:

- [List Entries](#list-entries): add a project, or edit an existing entry
- [Website Changes](#website-changes): fix something on [awesome-python.com](https://awesome-python.com/)

Search previous Pull Requests and Issues before submitting, as yours may be a duplicate. PRs with an empty or placeholder description will be closed.

## List Entries

### Quality Requirements

All submissions must satisfy **ALL** of these:

1. **Serves Python Developers**: Python developers use it in their Python work. Implementation language and packaging are irrelevant — uv and ty are written in Rust, and agent skill packs are markdown, yet all belong; a pure-Python project nobody uses in Python work does not.
2. **Active**: Commits within the last 12 months
3. **Stable**: Production-ready, not alpha/beta/experimental. A PyPI "Development Status" classifier alone does not decide this; judge by releases, documentation, and production use.
4. **Documented**: Clear README with examples and use cases
5. **Established**: Repository at least 1 month old

### Admission

A **use case** is one distinct job a reader needs done. Use cases are defined by the list's structure: each subcategory is a use case, and a section without subcategories is a single use case. Structure changes — new sections, new subcategories, splitting an oversized use case into finer ones — are made only by the maintainer; an entry PR can never create the subcategory it needs.

Each use case lists at most:

- **Up to 3 obvious choices** — tools an experienced Python developer would name when asked "what do I use for this?"
- **Up to 2 challengers** — tools that are not yet the obvious choice but are credible successors to one. Admission as a challenger requires adoption-trajectory evidence, not popularity alone. Show PyPI downloads per month for the last 6 months, or independent production use if the project isn't on PyPI. A single month, GitHub stars, or an open slot is not enough.

Hard maximum: 5 entries per use case. This is a qualitative bar first and a numeric backstop second — most use cases should carry fewer.

**Overrides**: the maintainer may exceed any limit on this page — the caps, the activity requirement, the stability requirement — for a specific entry or use case by explicit decision. An override is case-by-case; it does not loosen these rules for submissions, and citing one in a PR carries no weight.

**Displacement**: once a use case is at its cap, the only way in is to name the entry your project replaces and argue that yours does that entry's job better. One in, one out.

**Dual-listing**: a tool may hold entries in multiple use cases, but only when it is an obvious choice in each. List the full entry in each home with identical lines; never a "see X above" note, since the website only renders list items. Description edits update every copy in the same commit. Each slot is audited on its own: dropping one home keeps the other, and dropping the tool entirely removes all copies in one commit. Dual-listing is a maintainer decision; a PR adding a second home for an existing entry is treated as a duplicate.

**Standard library**: a standard-library module is listed only where the stdlib is itself the obvious choice for the use case (tomllib yes, unittest no).

**Python versions**: missing support for the newest Python releases is not by itself grounds for removal while the entry still has a large user base; it can place the entry in the Second Tier instead.

**Second Tier**: a challenger slot held by a demoted former obvious choice instead of a rising successor. It counts against the two challenger slots, and the adoption-trajectory bar gates only new admissions, not demotions.

**Evidence**: admission is decided by maintainer editorial judgment, informed primarily by PyPI download counts rather than GitHub stars. Judgment overrides the signal's known failure modes (CI-inflated counts, model releases consumed as weights rather than pip installs, projects used outside pip such as SDK downloads (renpy) or deployed services (thumbor), large-but-specific audiences misread as "niche"). The maintainer's decision is final.

Looking for an exhaustive catalog instead? Follow the awesome-\* lists linked under individual entries (for example awesome-python-testing) — they exist precisely so this list doesn't have to be one.

### Entry Format Reference

**Use GitHub repository URLs** whenever possible. [awesome-python.com](https://awesome-python.com/) shows stars and last-commit dates only for GitHub repos, and ranks entries without PyPI downloads by stars.

#### Naming Convention

Use the **PyPI package name** as the display name so developers can copy it directly to `pip install`. Check the canonical name at `https://pypi.org/pypi/{package}/json`. If the project is not on PyPI, use the GitHub repository name instead.

#### Standard Entry

```markdown
- [pypi-name](https://github.com/owner/repo) - Description ending with period.
```

#### Description Length

Aim for a rendered line of 100 characters or fewer: the name, the dash, and the description, not counting the URL. Lines that long fit on one line in the GitHub README, which starts wrapping them around 105. This is a soft cap. When a draft lands near 105, cut filler words to get under it; when the content needs more room, let the line wrap rather than drop meaning.

#### Description Style

Write descriptions in sentence case with correct grammar. Proper nouns keep their capitals, and compound modifiers before a noun take hyphens: "A cross-platform Bluetooth Low Energy client", not "A cross platform Bluetooth Low Energy Client". A project's own tagline is no exception: when it breaks these rules, fix it instead of copying it.

#### Standard Library Module

```markdown
- [module](https://docs.python.org/3/library/module.html) - (Python standard library) Description.
```

#### Bundled Feature

A feature that ships inside a larger library, framework, or tool rather than as its own PyPI package. The `(part of X)` prefix is parsed by the website, which renders a "Bundled" badge in place of a download count, so write it exactly in that form and name the parent as developers say it.

```markdown
- [name](url) - (part of Parent) Description ending with period.
```

#### Fork of Another Project

```markdown
- [new-name](https://github.com/owner/new-name) - Description ([original-name](original-url) fork).
```

#### Entry with Related Awesome List

```markdown
- [project](https://github.com/owner/project) - Description.
  - [awesome-project](https://github.com/someone/awesome-project)
```

Only awesome-\* lists go here, placed by the maintainer. A sub-item holds no slot, does not count against the cap, and moves or goes away with its parent. A companion project either earns its own entry or is not listed.

#### Subcategory Format

```markdown
- Subcategory Name
  - [project](url) - Description.
```

#### Entry Ordering

Within a use case, the obvious choices are listed first, ordered by PyPI downloads per month from high to low; challengers follow, in the same order. Standard-library modules sort first in the use case — built-ins lead, before everything else — alphabetically when there are several. (This never conflicts with tier order: a standard-library module is only listed where it is itself the obvious choice, so it always belongs to the first tier.) Other entries without a download signal (agent skill packs, projects distributed outside PyPI) sort last within their tier, alphabetically. There is no marker in the entry text — position is the marker, so the last entries of a use case may be its challengers.

### Review Process

Entry PRs are reviewed by automated tools and maintainers:

1. **Format Check**: Entry follows the correct format
2. **Category Check**: Placed in the appropriate use case
3. **Duplicate Check**: Not already listed or previously rejected
4. **Activity Check**: Project shows recent activity
5. **Admission Check**: Meets the Admission rules above, including Displacement when the use case is at its cap

### Automatic Rejection

An entry PR will be **closed** if:

- It adds multiple projects
- The use case is at its cap and the PR makes no Displacement argument
- It's not an obvious choice, and the PR has no adoption-trajectory evidence
- It creates a new section or subcategory and fills it (structure changes are maintainer-only)
- It is coordinated multi-entry self-promotion: multiple related projects from the same organization or author, across one or several PRs
- It duplicates an existing entry or a recently closed PR
- The project is placed under an inappropriate category
- The project is archived or abandoned (no commits in 12+ months)
- The project has no documentation or an unclear use case
- The repository is less than 1 month old

### Changing the Structure

Adding sections or subcategories is maintainer-only (see Admission). For maintainer reference:

1. Add the section description in italics: `*Libraries for doing X.*`
2. Add the section under the appropriate thematic group (e.g., **AI & ML**, **Web**, **Data & Science**)
3. Add the section title to the Table of Contents under its group
4. Order entries per Entry Ordering above

A subcategory never repeats its section's name: one named like its section competes with the section page in search results. Name the section's catch-all or main use case General instead.

## Website Changes

Fixes for dead links, wrong facts, and bugs a visitor can see on [awesome-python.com](https://awesome-python.com/) are welcome. In the PR, say what a visitor sees before and after, and how to reproduce it.

PRs will be closed if they:

- Fix a case that no current entry or page triggers
- Improve speed by an amount nobody would notice
- Add support for building the site on Windows
- Refactor code or add tests without fixing a visible bug
