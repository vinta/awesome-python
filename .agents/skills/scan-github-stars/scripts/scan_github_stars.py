"""List the maintainer's GitHub stars that could be README.md candidates.

Drops stars that fail a check needing no judgment: already listed, own repo,
archived, no commit in 12 months, or created under a month ago. These drops are
recomputed every run, so a repo that becomes active again resurfaces. An
incremental run also drops stars already judged: the excluded, rejected and
listed rows in local/starred-scan.tsv. `--full` keeps them and shows the
earlier verdict in the `prior` column. Ledger rows for repos no longer starred
are pruned each run.
Prints survivors as TSV on stdout, drop and prune counts on stderr.
"""

import argparse
import json
import re
import subprocess
import sys
from collections import Counter
from datetime import UTC, datetime, timedelta
from itertools import batched
from pathlib import Path
from typing import TypedDict

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "website"))

from fetch_github_stars import BATCH_SIZE, build_graphql_query, parse_graphql_response
from readme_parser import parse_readme

LEDGER = ROOT / "local" / "starred-scan.tsv"
GITHUB_REPO_RE = re.compile(r"^https://github\.com/([^/#?]+/[^/#?]+)")


class Owner(TypedDict):
    login: str


class Star(TypedDict):
    full_name: str
    owner: Owner
    archived: bool
    created_at: str
    language: str | None
    stargazers_count: int
    topics: list[str]
    description: str | None


def gh(*args: str) -> str:
    return subprocess.run(["gh", *args], capture_output=True, text=True, check=True).stdout


def last_commits(repos: list[str]) -> dict[str, str]:
    """When each repo's default branch last got a commit. Pushes to other branches, such as a bot's, don't count."""
    found = {}
    for batch in batched(repos, BATCH_SIZE):
        # gh exits 1 when it can't find one of the repos, but still prints the others.
        response = subprocess.run(["gh", "api", "graphql", "-f", f"query={build_graphql_query(batch)}"], capture_output=True, text=True, check=False).stdout
        found |= parse_graphql_response(json.loads(response)["data"], batch)
    return {repo: node["last_commit_at"] for repo, node in found.items()}


def listed_repos() -> set[str]:
    repos = set()
    for group in parse_readme((ROOT / "README.md").read_text()):
        for category in group["categories"]:
            for link in [*category["entries"], *(sub for entry in category["entries"] for sub in entry["also_see"])]:
                if match := GITHUB_REPO_RE.match(link["url"]):
                    repos.add(match.group(1).removesuffix(".git").lower())
    return repos


def ledger_repo(row: str) -> str:
    """A ledger row starts with the repo's GitHub URL, or a bare owner/repo in older rows."""
    return row.split("\t", 1)[0].removeprefix("https://github.com/").lower()


def prior_verdicts() -> dict[str, str | None]:
    """The last ledger row wins; `parked` reopens a repo."""
    prior: dict[str, str | None] = {}
    if LEDGER.exists():
        for line in LEDGER.read_text().splitlines()[1:]:
            _, date, reason = line.split("\t", 2)
            prior[ledger_repo(line)] = None if reason == "parked" else f"{date}: {reason}"
    return prior


def prune_ledger(starred: set[str]) -> int:
    if not LEDGER.exists():
        return 0
    header, *rows = LEDGER.read_text().splitlines()
    kept = [row for row in rows if ledger_repo(row) in starred]
    if len(kept) < len(rows):
        LEDGER.write_text("\n".join([header, *kept]) + "\n")
    return len(rows) - len(kept)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--full", action="store_true", help="rejudge stars judged before")
    args = parser.parse_args()

    now = datetime.now(UTC)
    login = gh("api", "user", "--jq", ".login").strip().lower()
    listed = listed_repos()
    prior = prior_verdicts()

    stars: list[Star] = [json.loads(line) for line in gh("api", "--paginate", "user/starred?per_page=100", "--jq", ".[]").splitlines()]
    starred = {star["full_name"].lower() for star in stars}
    pruned = prune_ledger(starred)
    dropped = Counter()
    candidates = []
    for star in stars:
        repo = star["full_name"].lower()
        verdict = prior.get(repo)
        if repo in listed:
            dropped["already listed"] += 1
        elif star["owner"]["login"].lower() == login:
            dropped["own repo"] += 1
        elif star["archived"]:
            dropped["archived"] += 1
        elif datetime.fromisoformat(star["created_at"]) > now - timedelta(days=30):
            dropped["created under a month ago"] += 1
        elif verdict and not args.full:
            dropped["judged before"] += 1
        else:
            candidates.append((star, verdict))

    commits = last_commits([star["full_name"] for star, _ in candidates])
    year_ago = (now - timedelta(days=365)).isoformat()
    print("repo\tlanguage\tstars\tlast_commit\ttopics\tdescription\tprior")
    for star, verdict in candidates:
        last_commit = commits.get(star["full_name"], "")
        if last_commit < year_ago:
            dropped["no commit in 12 months"] += 1
            continue
        description = " ".join((star["description"] or "").split())
        print("\t".join([star["full_name"], star["language"] or "-", str(star["stargazers_count"]), last_commit[:10], ",".join(star["topics"]), description, verdict or ""]))

    print(f"{len(stars)} stars; {len(stars) - dropped.total()} candidates", file=sys.stderr)
    for reason, count in dropped.most_common():
        print(f"  dropped {count}: {reason}", file=sys.stderr)
    if pruned:
        print(f"  pruned {pruned} ledger rows for repos no longer starred", file=sys.stderr)


if __name__ == "__main__":
    main()
