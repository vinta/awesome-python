#!/usr/bin/env python3
"""Print how many PyPI projects import each module in their latest release.

Usage: python3 import_counts.py <module> ...

Reads py-code.org's static JSON index (https://py-code.org/about/#api).
Modules are top-level import names (PIL, yaml), not PyPI package names.
"""

import gzip
import json
import sys
import urllib.request
import zlib

API = "https://data.py-code.org/api"


def fetch(path: str) -> dict:
    # The API blocks urllib's default User-Agent.
    request = urllib.request.Request(f"{API}/{path}", headers={"User-Agent": "import-counts/1.0", "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(request, timeout=30) as response:
        body = response.read()
        return json.loads(gzip.decompress(body) if response.headers["Content-Encoding"] == "gzip" else body)


def main() -> None:
    manifest = fetch("manifest.json")
    print(f"index built {manifest['built']}")
    for module in sys.argv[1:]:
        crc = zlib.crc32(module.encode())
        if module in manifest["big"]:
            names = fetch(f"big/{module}/{crc % manifest['big'][module]}.json")
        else:
            names = fetch(f"idx/{crc % manifest['idx_shards']:03x}.json").get(module, {})
        print(f"{module}\t{names[module]['total'] if module in names else 0}")


if __name__ == "__main__":
    main()
