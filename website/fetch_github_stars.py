#!/usr/bin/env python3
"""Fetch GitHub star counts and owner info for all GitHub repos in README.md.

The output file (data/github_stars.json) is gitignored; CI fetches it at
deploy time, so local runs are for previews only — never commit the data.
"""

import json
import os
import re
import sys
from collections.abc import Sequence
from itertools import batched
from pathlib import Path

import httpx2

from build import extract_github_repo, load_stars

CACHE_FILE = Path(__file__).parent / "data" / "github_stars.json"
README_PATH = Path(__file__).parent.parent / "README.md"
GRAPHQL_URL = "https://api.github.com/graphql"
BATCH_SIZE = 50

# GitHub usernames: alphanumeric and hyphens, must start/end with alphanumeric.
GITHUB_OWNER_RE = re.compile(r"^[a-zA-Z0-9](?:[a-zA-Z0-9-]*[a-zA-Z0-9])?$")
# GitHub repo names: alphanumeric, hyphens, underscores, dots, must start with alphanumeric.
GITHUB_NAME_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]*$")


class GraphQLQueryError(Exception):
    """A GraphQL response with no data, so no repo in the batch was looked up."""


def extract_github_repos(text: str) -> set[str]:
    """Extract unique owner/repo pairs from GitHub URLs in markdown text."""
    repos = set()
    for url in re.findall(r"https?://github\.com/[^\s)\]]+", text):
        repo = extract_github_repo(url.split("#")[0].rstrip("/"))
        if repo:
            repos.add(repo)
    return repos


def build_graphql_query(repos: Sequence[str]) -> str:
    """Build a GraphQL query with aliases for up to 100 repos."""
    parts = []
    for i, repo in enumerate(repos):
        owner, name = repo.split("/", 1)
        if not GITHUB_OWNER_RE.match(owner) or not GITHUB_NAME_RE.match(name):
            continue
        parts.append(f'repo_{i}: repository(owner: "{owner}", name: "{name}") {{ stargazerCount owner {{ login }} defaultBranchRef {{ target {{ ... on Commit {{ committedDate }} }} }} }}')
    if not parts:
        return ""
    return "query { " + " ".join(parts) + " }"


def parse_graphql_response(
    data: dict,
    repos: Sequence[str],
) -> dict[str, dict]:
    """Parse GraphQL response into {owner/repo: {stars, owner}} dict."""
    result = {}
    for i, repo in enumerate(repos):
        node = data.get(f"repo_{i}")
        if node is None:
            continue
        default_branch = node.get("defaultBranchRef") or {}
        target = default_branch.get("target") or {}
        result[repo] = {
            "stars": node.get("stargazerCount", 0),
            "owner": node.get("owner", {}).get("login", ""),
            "last_commit_at": target.get("committedDate", ""),
        }
    return result


def fetch_batch(repos: Sequence[str], client: httpx2.Client) -> dict[str, dict]:
    """Fetch star data for a batch of repos via GitHub GraphQL API."""
    query = build_graphql_query(repos)
    if not query:
        return {}
    resp = client.post(GRAPHQL_URL, json={"query": query})
    if resp.status_code == 401:
        sys.exit("Error: Invalid GITHUB_TOKEN.")
    resp.raise_for_status()
    result = resp.json()
    if "errors" in result:
        for err in result["errors"]:
            print(f"  Warning: {err.get('message', err)}", file=sys.stderr)
    # Per-repo misses arrive as null aliases inside data. A response with no data
    # at all (a 200 rate limit, or "data": null on an execution error) looked up nothing.
    data = result.get("data")
    if not data:
        raise GraphQLQueryError("; ".join(str(err.get("message", err)) for err in result.get("errors", [])) or "response has no data")
    return parse_graphql_response(data, repos)


def main() -> None:
    """Fetch GitHub stars for all repos in README.md, rewriting the JSON file."""
    token = os.environ.get("GITHUB_TOKEN", "")
    if not token:
        print("Error: GITHUB_TOKEN environment variable is required.", file=sys.stderr)
        sys.exit(1)

    readme_text = README_PATH.read_text(encoding="utf-8")
    current_repos = extract_github_repos(readme_text)
    current_repos.add("vinta/awesome-python")
    print(f"Found {len(current_repos)} GitHub repos in README.md")

    # A repo the API can't return right now keeps its last known stars
    stars = {repo: entry for repo, entry in load_stars(CACHE_FILE).items() if repo in current_repos}
    fetched_count = 0
    batches = list(batched(sorted(current_repos), BATCH_SIZE))
    with httpx2.Client(
        headers={"Authorization": f"bearer {token}", "Content-Type": "application/json"},
        transport=httpx2.HTTPTransport(retries=2, proxy=os.environ.get("HTTPS_PROXY") or None),
        timeout=30,
    ) as client:
        for batch_num, batch in enumerate(batches, start=1):
            print(f"Fetching batch {batch_num}/{len(batches)} ({len(batch)} repos)...")
            try:
                results = fetch_batch(batch, client)
            except (httpx2.HTTPError, GraphQLQueryError) as e:
                sys.exit(f"Error: GitHub star fetch failed: {e}")
            if not results:
                continue
            stars.update(results)
            fetched_count += len(results)
            # The deploy can use completed batches even if a later request fails.
            CACHE_FILE.write_text(json.dumps(stars, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    if not fetched_count:
        sys.exit(f"Error: GitHub returned no usable data for any of {len(current_repos)} repos. Check the warnings above and token access.")
    print(f"Done. Fetched {fetched_count} repos, skipped {len(current_repos) - fetched_count} (deleted/private/renamed).")


if __name__ == "__main__":
    main()
