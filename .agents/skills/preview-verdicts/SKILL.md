---
name: preview-verdicts
description: Use when a prune sweep, batch entry edit, or restructure needs maintainer review before README.md changes, or when the maintainer pastes back the review page's feedback JSON or its "(no changes" note. Builds an HTML page of seeded verdicts with per-row feedback controls and applies what comes back. Not for deciding the verdicts themselves (`audit-the-list`).
---

# Verdict preview

The maintainer reviews your seeded verdicts on an HTML page, then pastes their feedback back. README.md changes only after that review, on their go.

## Generate the preview

1. Build the `DATA` array. A group is `[section, subcategory, rows]`; a row is `[entry, url, downloads, kind, verdict, reason]`, plus an optional seventh `source` field. The page shows every field as plain text, so don't use HTML or Markdown.
   - `subcategory` may carry a note after ` — ` (rendered muted): use it for proposed splits, re-homes, or anything the maintainer should weigh for the whole group.
   - `downloads` is PyPI last-month as a comma-formatted string; use `—` when no signal exists (e.g. agent skill packs), `stdlib` for standard-library modules, `fetch failed` when the lookup failed.
   - `kind` sets the buttons, whatever the seeded `verdict`:
     - `listed`: `keep` (with any description fix or tier change its reason proposes), `remove` (taken out of README.md), or `park`.
     - `candidate`: `add`, `reject` (not added), or `park`.
     - `structure`: `restructure` (take the change the reason or group note describes), `park`, or `reject` (structure stays as it is).
   - `verdict` is seeded from the current adjudication or dry-run. `park` defers the decision to a later review; a parked row keeps its `kind`, so its choices stay available.
   - `reason` is plain language the maintainer reads cold, with no invented shorthand. When fresh evidence contradicts the seeded verdict (a big download count on a remove or reject, a dead repo on a keep), say so there, whether or not you change the seed.
   - `source` says where a row came from when that is not obvious, such as the page that named a candidate, the starred repo behind it, or an incumbent pulled in during the audit. The page links full URLs, and links `owner/repo` to GitHub (`starred: piskvorky/smart_open`).
   - Show a replacement as two rows: the old entry `listed` / `remove`, the new entry `candidate` / `add`. Show a re-home the same way, with one row in each subcategory.
2. Copy [assets/template.html](assets/template.html) and replace the placeholders:
   - `__TITLE__`: page title.
   - `__SUB__`: sub-header, as HTML: the scope, where the seeds came from, the fetch date, and the instruction to flip or comment, then Copy feedback.
   - `__KEY__`: localStorage key, unique per review, as slug plus date (`awesome-python-science-2026-09-01`). A reused key carries a previous review's flips into matching rows.
   - `__DATA__`: the array, as JSON.
3. Write the page to `local/awesome-python-<slug>-preview.html` in the repo root (git-ignored; create the directory if needed) and `open` it. Tell the maintainer the path and what to do: flip or comment rows (they highlight yellow), press **Copy feedback**, and paste the JSON into the chat. Done when the page is open and they have both.

## Process the pasted feedback

**Copy feedback** exports only the rows the maintainer flipped or commented, each as `{section, subcategory, entry, kind, my_verdict, your_verdict, reason}`; every other row keeps your seeded verdict. When nothing changed, the page copies a `(no changes — all verdicts accepted as-is: …)` note instead, which accepts every seeded verdict. The maintainer's verdict is final, with or without a reason: apply it, never re-argue it.

First surface anything the verdicts imply that the maintainer has not decided: a use case pushed past its cap, an entry left homeless by a proposed split, a replacement or re-home with only one of its two rows flipped, an added or kept row whose tier (obvious choice or challenger) is undecided, a request that is already satisfied (a no-op). Ask about those and wait for their go. When nothing is undecided, the pasted feedback is the go. Apply an audit's verdicts by `audit-the-list` step 5, and a star scan's by `scan-github-stars` step 5.

Done when every pasted row is either applied or surfaced back, none silently dropped.
