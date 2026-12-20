# Rejected rename checks

Two checks broader than `test_bundled_entries_are_never_queried_on_pypi` were measured against the full list and rejected. Do not re-propose either.

- **PyPI metadata links back to the entry's GitHub repo.** It misses the `uv-audit` case completely, since `uv-audit` declares no repo URL at all, as do 26 legitimate entries including numba, selenium and pyglet. It also flags 10 benign org moves and binding splits (gensim, msgspec, pendulum, instructor, duckdb).
- **Display name differs from repo name.** It returns 46 hits, every one legitimate, and `uv-build` sits among them with the shape identical to `uv-audit` despite being a real Astral package.
