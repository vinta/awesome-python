"""Match README display names to PyPI package names."""

import json
import re
from pathlib import Path

OVERRIDES_FILE = Path(__file__).parent / "data" / "pypi_name_overrides.json"

# PyPI normalizes names to lowercase with runs of -, _, . collapsed to -.
PYPI_NAME_RE = re.compile(r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?$")


def normalize(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name.lower())


def load_overrides() -> dict[str, str | None]:
    """Load curated overrides: normalized README name -> PyPI package to measure (None = never query).

    Each file entry is {"package": str | null, "reason": str | null} plus an
    optional "badge" the website renders in place of a download count; the
    reason is documentation only — required for null packages, optional for
    remaps.
    """
    raw = json.loads(OVERRIDES_FILE.read_text())
    return {name: entry["package"] for name, entry in raw.items()}


def resolve(name: str) -> str | None:
    """Map a README display name to the PyPI package to measure. None = not pip-installable."""
    normalized = normalize(name)
    return load_overrides().get(normalized, normalized)
