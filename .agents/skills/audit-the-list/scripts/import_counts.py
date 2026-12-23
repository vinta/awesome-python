#!/usr/bin/env python3
"""Print how many PyPI projects import each module, and how the most-downloaded importers depend on it.

Usage: python3 import_counts.py <module>[=<package>] ...

Reads py-code.org's static JSON index (https://py-code.org/about/#api).
Modules are top-level import names, not PyPI package names: add the package
when the two differ (PIL=pillow, yaml=pyyaml), or its importers all print as
undeclared. The top importers are grouped by their PyPI requires_dist:
"required", "optional" (only behind an extra), or "undeclared" (an
integration it doesn't install, or a vendored file that imports the module).
"""

import gzip
import json
import re
import sys
import urllib.error
import urllib.request
import zlib
from concurrent.futures import ThreadPoolExecutor
from itertools import repeat

API = "https://data.py-code.org/api"
TOP = 10


def fetch(url: str) -> dict:
    # py-code.org blocks urllib's default User-Agent.
    request = urllib.request.Request(url, headers={"User-Agent": "import-counts/1.0", "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(request, timeout=30) as response:
        body = response.read()
        return json.loads(gzip.decompress(body) if response.headers["Content-Encoding"] == "gzip" else body)


def normalize(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def dependency(project: str, package: str) -> str:
    """How the project's latest release depends on the package."""
    try:
        requires = fetch(f"https://pypi.org/pypi/{project}/json")["info"]["requires_dist"] or []
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return "not on PyPI"
        raise
    specs = [spec for spec in requires if normalize(re.match(r"[\w.-]+", spec)[0]) == normalize(package)]
    if not specs:
        return "undeclared"
    return "optional" if all(re.search(r"\bextra\s*==", spec) for spec in specs) else "required"


def main() -> None:
    manifest = fetch(f"{API}/manifest.json")
    print(f"index built {manifest['built']}")
    for arg in sys.argv[1:]:
        module, _, package = arg.partition("=")
        crc = zlib.crc32(module.encode())
        if module in manifest["big"]:
            names = fetch(f"{API}/big/{module}/{crc % manifest['big'][module]}.json")
        else:
            names = fetch(f"{API}/idx/{crc % manifest['idx_shards']:03x}.json").get(module, {})
        print(f"{module}\t{names[module]['total'] if module in names else 0}")
        # Rows come sorted by downloads, high to low: [project, version, downloads, ...].
        top = names[module]["rows"][:TOP] if module in names else []
        with ThreadPoolExecutor() as pool:
            kinds = list(pool.map(dependency, [row[0] for row in top], repeat(package or module)))
        for kind in dict.fromkeys(kinds):
            print(f"  {kind}: " + ", ".join(f"{row[0]} {row[2]:,}" for row, k in zip(top, kinds) if k == kind))


if __name__ == "__main__":
    main()
