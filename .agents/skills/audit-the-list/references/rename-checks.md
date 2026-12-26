# Rename checks

A rename can expose an entry to the ClickPy sweep for the first time, and no automatic check catches it: the sweep queries only names matching `PYPI_NAME_RE`, so `uv audit` was skipped, but `uv-audit` matched an unrelated third-party package by rocshers.

For each renamed entry, fetch `https://pypi.org/pypi/{new-name}/json` and confirm the package is the project the entry links to. When it is not, add a null entry to `website/data/pypi_name_overrides.json` with the reason.

## Rejected automatic checks

Only `(part of X)` entries are guarded automatically, by `test_bundled_entries_are_never_queried_on_pypi`. Two broader checks were measured against the full list and rejected. Do not re-propose either.

- **PyPI metadata links back to the entry's GitHub repo.** It misses the `uv-audit` case completely, since `uv-audit` declares no repo URL at all, as do 26 legitimate entries including numba, selenium and pyglet. It also flags 10 benign org moves and binding splits (gensim, msgspec, pendulum, instructor, duckdb).
- **Display name differs from repo name.** It returns 46 hits, every one legitimate, and `uv-build` sits among them with the shape identical to `uv-audit` despite being a real Astral package.
