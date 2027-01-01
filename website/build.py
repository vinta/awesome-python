#!/usr/bin/env python3
"""Build a single-page HTML site from README.md for the awesome-python website."""

import hashlib
import json
import re
import shutil
import subprocess
import tempfile
import threading
import xml.etree.ElementTree as ET
from collections import Counter
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import NamedTuple, TypedDict, cast

from jinja2 import Environment, FileSystemBytecodeCache, FileSystemLoader
from markdown_it import MarkdownIt
from markdown_it.tree import SyntaxTreeNode

from pypi_names import OVERRIDES_FILE, normalize
from readme_parser import AlsoSee, ParsedGroup, ParsedSection, parse_readme, parse_sponsors, render_inline_text, slugify

GITHUB_REPO_URL_RE = re.compile(r"^https?://github\.com/([^/]+/[^/]+?)(?:\.git)?/?$")
MARKDOWN_LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")
BULLET_LINE_RE = re.compile(r"^\s*-\s")
ANCHOR_LINK_ATTRS_RE = re.compile(r'href="(#[^"]*)" target="_blank" rel="noopener"')
# Starting at "\n" instead of using "^" makes the scan several times faster.
README_HISTORY_RE = re.compile(rb"\n(?:commit (\w+)((?: \w+)*)(?: \(from (\w+)\))?|CommitDate: +(\S+)|@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@)")
INTRO_MARKDOWN = MarkdownIt("commonmark", {"html": False})
CATEGORY_LINK_RE = re.compile(r'<a href="/categories/[^"]*">.*?</a>')
SITE_URL = "https://awesome-python.com/"
SITEMAP_URL = f"{SITE_URL}sitemap.xml"
SITEMAP_NS = "http://www.sitemaps.org/schemas/sitemap/0.9"
INTROS_PATH = "website/data/category_intros/"
PLURAL_NOUNS = {
    "APIs",
    "Agents",
    "Clients",
    "Drivers",
    "Engines",
    "Files",
    "Frameworks",
    "Generators",
    "Implementations",
    "Panels",
    "Patterns",
    "Queues",
    "Repositories",
    "Schedulers",
    "Servers",
    "Stdlib",
    "Systems",
    "Tools",
}

BUILTIN_FILTER = "Stdlib"
BUILTIN_SLUG = "built-in"

SPONSORSHIP_PUBLIC_URL = f"{SITE_URL}sponsorship/"
SPONSORSHIP_DESCRIPTION = "Sponsor Awesome Python from $99 a month. Reach Python developers in the GitHub README, on the homepage, and on every category page."

# Category intros name projects as their docs do, README entries by their PyPI name
PICK_ALIASES = {
    "Airflow": "apache-airflow",
    "ast-grep": "ast-grep-cli",
    "AWS SDK for pandas": "awswrangler",
    "Beautiful Soup": "beautifulsoup4",
    "Cacheops": "django-cacheops",
    "Chroma": "chromadb",
    "Colour": "colour-science",
    "Coverage.py": "coverage",
    "Django AI Skills": "django-ai-plugins",
    "Django ORM": "django.db.models",
    "Faiss": "faiss-cpu",
    "gRPC": "grpcio",
    "Google Cloud client libraries": "google-cloud-python",
    "Grappelli": "django-grappelli",
    "Hydra": "hydra-core",
    "Ibis": "ibis-framework",
    "Jupyter Notebook": "notebook",
    "Material for MkDocs": "mkdocs-material",
    "MCP Python SDK": "mcp",
    "Monty": "pydantic-monty",
    "OpenAI Agents SDK": "openai-agents",
    "OpenCV": "opencv-python",
    "pgvector-python": "pgvector",
    "Playwright": "playwright-python",
    "PyAV": "av",
    "Python-Markdown": "markdown",
    "python-oracledb": "oracledb",
    "Ray Core": "ray",
    "redis-py": "redis",
    "Sherlock": "sherlock-project",
    "Silk": "django-silk",
    "Surprise": "scikit-surprise",
    "Temporal": "temporalio",
    "The Algorithms - Python": "thealgorithms",
    "Unfold": "django-unfold",
    "Vega-Altair": "altair",
}

SOURCE_TYPE_DOMAINS = {
    "docs.python.org": BUILTIN_FILTER,
    "gitlab.com": "GitLab",
    "bitbucket.org": "Bitbucket",
}


class TemplateSubcategory(TypedDict):
    name: str
    category: str
    slug: str
    url: str


class TemplateEntry(TypedDict):
    name: str
    url: str
    description: str
    categories: list[str]
    groups: list[str]
    subcategories: list[TemplateSubcategory]
    stars: int | None
    downloads: int | None
    owner: str | None
    last_commit_at: str | None
    source_type: str | None
    badge: str | None  # shown in place of a missing download count
    also_see: list[AlsoSee]


class EntryGroup(TypedDict):
    name: str  # empty for a page with a single unnamed group
    slug: str
    url: str  # links the group heading to its own page, empty when it has none
    lead: str  # the section intro's first paragraph as HTML, shown under the heading on group pages
    entries: list[TemplateEntry]


class Hunk(NamedTuple):
    start: int  # zero-based, end-exclusive lines in the commit's README.md
    end: int
    offset: int  # added to the number of any later line to get its number in the parent


class ReadmeCommit(NamedTuple):
    date: str
    parents: list[bytes]
    hunks: dict[bytes, list[Hunk]]  # by parent, without the parents whose README.md is the same


def detect_source_type(url: str) -> str | None:
    """Detect source type from URL domain. Returns None for GitHub URLs."""
    if GITHUB_REPO_URL_RE.match(url):
        return None
    for domain, source_type in SOURCE_TYPE_DOMAINS.items():
        if domain in url:
            return source_type
    if "github.com" not in url:
        return "External"
    return None


def extract_github_repo(url: str) -> str | None:
    """Extract owner/repo from a GitHub repo URL. Returns None for non-GitHub URLs."""
    m = GITHUB_REPO_URL_RE.match(url)
    return m.group(1) if m else None


def load_stars(path: Path) -> dict[str, dict]:
    """Load star data from JSON. Returns empty dict if file doesn't exist or is corrupt."""
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {}
    return {}


def load_pypi_badges() -> dict[str, str]:
    """Load the badge each entry shows in place of a download count.

    Keyed by normalized README name. Only entries whose missing count needs
    explaining beyond "Not on PyPI" carry one, e.g. the SDK monorepos that do
    ship on PyPI, just as many per-service packages.
    """
    raw = json.loads(OVERRIDES_FILE.read_text())
    return {name: entry["badge"] for name, entry in raw.items() if entry.get("badge")}


def load_downloads(path: Path) -> dict[str, int]:
    """Load last-30-day download counts from the TSV cache, keyed by normalized README name.

    Columns: name, package, downloads, fetched_at. Skips the header and
    NOT_FOUND rows. Returns empty dict if the file doesn't exist.
    """
    if not path.exists():
        return {}
    downloads: dict[str, int] = {}
    for line in path.read_text(encoding="utf-8").splitlines()[1:]:
        parts = line.split("\t")
        if len(parts) >= 3 and parts[2].isdigit():
            downloads[parts[0]] = int(parts[2])
    return downloads


def sort_entries(entries: Sequence[TemplateEntry]) -> list[TemplateEntry]:
    """Sort entries by downloads descending, then name ascending.

    Four tiers: entries with download counts first, then starred entries by
    stars descending, then stdlib, then the rest.
    """

    def sort_key(entry: TemplateEntry) -> tuple[int, int, int, str]:
        downloads = entry["downloads"]
        stars = entry["stars"]
        name = entry["name"].lower()
        if downloads is not None:
            return (0, -downloads, 0, name)
        if stars is not None:
            builtin = 1 if entry.get("source_type") == BUILTIN_FILTER else 0
            return (1, -stars, builtin, name)
        if entry.get("source_type") == BUILTIN_FILTER:
            return (2, 0, 0, name)
        return (3, 0, 0, name)

    return sorted(entries, key=sort_key)


def build_robots_txt() -> str:
    return f"User-agent: *\nContent-Signal: search=yes, ai-input=yes, ai-train=yes\nAllow: /\n\nSitemap: {SITEMAP_URL}\n"


WEBSITE_ID = f"{SITE_URL}#website"


def _website_node() -> dict:
    return {
        "@type": "WebSite",
        "@id": WEBSITE_ID,
        "name": "Awesome Python",
        "url": SITE_URL,
        "inLanguage": "en",
        "sameAs": "https://github.com/vinta/awesome-python",
    }


def _item_list_payload(entries: Sequence[TemplateEntry]) -> dict:
    return {
        "@type": "ItemList",
        "numberOfItems": len(entries),
        "itemListElement": [
            {
                "@type": "ListItem",
                "position": i,
                "name": entry["name"],
                "url": entry["url"],
            }
            for i, entry in enumerate(entries, start=1)
        ],
    }


def build_json_ld(page_type: str, *, name: str, url: str, description: str, entries: Sequence[TemplateEntry] | None = None, breadcrumbs: Sequence[tuple[str, str]] = ()) -> dict:
    page = {
        "@type": page_type,
        "@id": url,
        "name": name,
        "url": url,
        "description": description,
        "isPartOf": {"@type": "WebSite", "@id": WEBSITE_ID},
        "inLanguage": "en",
    }
    if entries is not None:
        page["mainEntity"] = _item_list_payload(entries)
    graph = [_website_node(), page]
    if breadcrumbs:
        graph.append(build_breadcrumb_json_ld(breadcrumbs))
    return {"@context": "https://schema.org", "@graph": graph}


def category_meta_title(name: str, parent_name: str | None = None) -> str:
    topic = parent_name or name
    if not parent_name and name == "AI and Agents":
        title = "Libraries for AI and Agents"
    elif parent_name and (name == "TUI Frameworks" or name in parent_name.split(" and ")):
        title = name
    elif parent_name and name == "Frameworks":
        title = f"{topic} {name}"
    else:
        if topic == "Built-in Classes Enhancement":
            title = "Built-in Class Extensions"
        elif topic.rsplit(" ", 1)[-1] in PLURAL_NOUNS:
            title = topic
        else:
            title = f"{topic} Libraries"
        if parent_name:
            title += f": {name}"
    if not title.startswith("Python "):
        title = f"Python {title}"
    # Keep the subject intact when there's no room for the site name.
    branded = f"{title} - Awesome Python"
    return branded if len(branded) <= 60 else title


def category_meta_description(name: str, entry_count: int, description: str) -> str:
    count_sentence = f"Explore {entry_count} curated Python project{'s' if entry_count != 1 else ''} in {name}."
    if description:
        lead = description if description.endswith((".", "!", "?")) else f"{description}."
        return f"{lead} {count_sentence}"
    return f"{count_sentence} Part of the Awesome Python list."


def subcategory_meta_description(name: str, parent_name: str, entry_names: Sequence[str]) -> str:
    names = entry_names[0] if len(entry_names) == 1 else f"{', '.join(entry_names[:-1])}{',' if len(entry_names) > 2 else ''} and {entry_names[-1]}"
    return f"The {name} picks in Awesome Python's {parent_name} list: {names}."


def entry_name_key(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def link_pick_names(pick: str, slugs_by_key: dict[str, str]) -> str:
    """Link entry names in a "How to choose" pick to their rows, preferring the longest match.

    Names match ignoring case and punctuation, so the README's PyPI-style
    "django-ninja" matches the intro's "Django Ninja".
    """
    words = list(re.finditer(r"`[^`]*`|[^\s,;]+", pick))
    parts, pos, i = [], 0, 0
    while i < len(words):
        for j in range(min(len(words), i + 4), i, -1):
            start, end = words[i].start(), words[j - 1].end()
            # A possessive like "Jinja's sandbox" links the name and leaves "'s" outside
            span = pick[start:end].removesuffix("'s")
            slug = slugs_by_key.get(entry_name_key(span))
            # Code spans and dangling punctuation like "Django -" stay outside links
            if slug and span[0].isalnum() and span[-1].isalnum() and "," not in span and "`" not in span:
                parts.append(f"{pick[pos:start]}[{span}](#entry-{slug})")
                pos, i = start + len(span), j
                break
        else:
            i += 1
    return "".join(parts) + pick[pos:]


def link_intro_picks(text: str, entry_names: Sequence[str]) -> str:
    """Link the picks in an intro's "How to choose:" list to their rows in the table below."""
    head, marker, rest = text.partition("\nHow to choose:\n\n")
    if not marker:
        return text
    slugs_by_key = {entry_name_key(name): slugify(name) for name in entry_names}
    for alias, name in PICK_ALIASES.items():
        if entry_name_key(name) in slugs_by_key:
            slugs_by_key[entry_name_key(alias)] = slugs_by_key[entry_name_key(name)]
    lines = rest.split("\n")
    for i, line in enumerate(lines):
        if not line.startswith("- "):
            break
        # A line can pair several situations with their picks: "- Physical units: Pint; astronomy: Astropy"
        # A "; " that no "situation: " follows belongs to the pick
        segments = []
        for segment in re.split(r"; (?=[^;]*: )", line):
            situation, sep, pick = segment.rpartition(": ")
            segments.append(f"{situation}{sep}{link_pick_names(pick, slugs_by_key)}" if sep else segment)
        lines[i] = "; ".join(segments)
    return head + marker + "\n".join(lines)


def load_category_intro(path: Path, entry_names: Sequence[str] = ()) -> tuple[str, str, str, str]:
    """Render a category intro file to HTML, split at the end of its "How to choose:" list.

    Returns the part shown above the table, the guide shown below it, and the
    first paragraph as plain text for the meta description and as HTML for
    group pages. A file without the list, like a one-project category's,
    keeps only its lead above the table.
    Returns empty strings if the category has no intro file.
    """
    if not path.exists():
        return "", "", "", ""
    md = INTRO_MARKDOWN
    tokens = md.parse(link_intro_picks(path.read_text(encoding="utf-8"), entry_names))
    for token in tokens:
        for child in token.children or []:
            if child.type == "link_open" and not str(child.attrGet("href")).startswith("#"):
                child.attrSet("target", "_blank")
                child.attrSet("rel", "noopener")
    split_at = next(j for j, token in enumerate(tokens) if token.type == "paragraph_close" and token.level == 0) + 1
    # A paragraph is always three tokens: open, inline, close
    lead_tokens = tokens[split_at - 3 : split_at]
    for i, token in enumerate(tokens):
        if token.type == "inline" and token.level == 1 and token.content == "How to choose:" and i + 2 < len(tokens) and tokens[i + 2].type == "bullet_list_open":
            split_at = next(j for j in range(i + 3, len(tokens)) if tokens[j].type == "bullet_list_close" and tokens[j].level == 0) + 1
            break
    render = md.renderer.render
    return (
        render(tokens[:split_at], md.options, {}),
        render(tokens[split_at:], md.options, {}),
        render_inline_text(SyntaxTreeNode(lead_tokens).children[0].children[0].children),
        render(lead_tokens, md.options, {}),
    )


def group_section_entries(section: ParsedSection, entries_by_key: dict[tuple[str, str], TemplateEntry]) -> list[EntryGroup]:
    """Group a section's entries by use case (subcategory), both in README order."""
    groups: dict[str, EntryGroup] = {}
    for parsed in section["entries"]:
        name = parsed["subcategory"]
        slug = slugify(name) if name else ""
        group = groups.setdefault(name, EntryGroup(name=name, slug=slug, url=category_path(section["slug"], slug) if name else "", lead="", entries=[]))
        group["entries"].append(entries_by_key[(parsed["url"], parsed["name"])])
    return list(groups.values())


def group_entries_by_section(sections: Sequence[ParsedSection], entries_by_key: dict[tuple[str, str], TemplateEntry], leads: dict[str, str]) -> list[EntryGroup]:
    """Group a thematic group's entries by section, both in README order, listing each entry once."""
    placed: set[tuple[str, str]] = set()
    groups: list[EntryGroup] = []
    for section in sections:
        entries: list[TemplateEntry] = []
        for parsed in section["entries"]:
            key = (parsed["url"], parsed["name"])
            if key not in placed:
                placed.add(key)
                entries.append(entries_by_key[key])
        groups.append(EntryGroup(name=section["name"], slug=section["slug"], url=category_path(section["slug"]), lead=leads[category_path(section["slug"])], entries=entries))
    return groups


def build_breadcrumb_json_ld(items: Sequence[tuple[str, str]]) -> dict:
    return {
        "@type": "BreadcrumbList",
        "itemListElement": [
            {
                "@type": "ListItem",
                "position": i,
                "name": name,
                "item": url,
            }
            for i, (name, url) in enumerate(items, start=1)
        ],
    }


def category_path(*slugs: str) -> str:
    return f"/categories/{'/'.join(slugs)}/"


def public_url(path: str) -> str:
    return SITE_URL + path.lstrip("/")


def start_clear_dir(path: Path) -> Callable[[], None]:
    """Remove path in a background thread and return a waiter that re-raises any error."""
    error: OSError | None = None

    def run() -> None:
        nonlocal error
        try:
            if path.exists():
                shutil.rmtree(path)
        except OSError as exc:
            error = exc

    thread = threading.Thread(target=run)
    thread.start()

    def wait() -> None:
        thread.join()
        if error is not None:
            raise error

    return wait


def start_git_log(repo_root: Path, *args: str) -> Callable[[], bytes]:
    """Start `git log` in the background and return a function that waits for its output, empty without git history."""
    # git would stall on a full pipe, since nothing reads it until the pages are rendered.
    output = tempfile.TemporaryFile()  # noqa: SIM115 open-file-with-context-handler
    process = subprocess.Popen(["git", "log", *args], cwd=repo_root, stdout=output, stderr=subprocess.DEVNULL)

    def read() -> bytes:
        process.wait()
        with output:
            output.seek(0)
            return output.read()

    return read


def start_readme_history(repo_root: Path) -> list[Callable[[], bytes]]:
    """Start reading every README.md commit with its diff against each parent, newest first."""
    # The diff options match what `git log -L` uses, whatever the user's git config says.
    options = "--full-history --parents --root --diff-merges=separate -p -U0 --inter-hunk-context=0 --diff-algorithm=myers --no-indent-heuristic --no-ext-diff --no-textconv --no-color --no-decorate --format=fuller --date=short"
    # Diffing is the slow part, so each process takes a slice of the commits and the last one takes the rest.
    slices = [["--skip=0", "--max-count=500"], ["--skip=500", "--max-count=500"], ["--skip=1000", "--max-count=500"], ["--skip=1500"]]
    return [start_git_log(repo_root, *options.split(), *commit_slice, "--", "README.md") for commit_slice in slices]


def parse_intro_dates(log: str) -> dict[str, str]:
    """Map each intro to its latest change, including deletions."""
    dates: dict[str, str] = {}
    day = ""
    for line in log.splitlines():
        if line.startswith(INTROS_PATH):
            dates.setdefault(line.removeprefix(INTROS_PATH).removesuffix(".md"), day)
        elif line:
            day = line
    return dates


def parse_readme_history(log: bytes) -> dict[bytes, ReadmeCommit]:
    commits: dict[bytes, ReadmeCommit] = {}
    sha = parent = b""
    parents: list[bytes] = []
    hunks: list[Hunk] = []
    for match in README_HISTORY_RE.finditer(b"\n" + log):
        commit, commit_parents, diff_parent, commit_date, old_count, new_start, new_count = match.groups()
        if commit:
            sha, parents, hunks = commit, commit_parents.split(), []
            parent = diff_parent or (parents[0] if parents else b"")
        elif commit_date:
            commits.setdefault(sha, ReadmeCommit(commit_date.decode(), parents, {})).hunks[parent] = hunks
        else:
            added = int(new_count or 1)
            # For a pure deletion, git gives the line before it.
            start = int(new_start) - 1 if added else int(new_start)
            hunks.append(Hunk(start, start + added, int(old_count or 1) - added))
    return commits


def map_ranges_to_parent(ranges: Sequence[tuple[int, int]], hunks: Sequence[Hunk]) -> list[tuple[int, int]] | None:
    """Return where sorted line ranges were in the parent, or None if a hunk changes them."""
    mapped: list[tuple[int, int]] = []
    offset = i = 0
    for start, end in ranges:
        while i < len(hunks) and hunks[i].start <= start:
            if hunks[i].end > start:
                return None
            offset += hunks[i].offset
            i += 1
        if i < len(hunks) and hunks[i].start < end:
            return None
        if mapped and mapped[-1][1] == start + offset:
            mapped[-1] = (mapped[-1][0], end + offset)
        else:
            mapped.append((start + offset, end + offset))
    return mapped


def readme_last_change(commits: dict[bytes, ReadmeCommit], *ranges: tuple[int, int]) -> str:
    """Return the date `git log -1 -L` gives for README.md line ranges, or "" without git history.

    One git process per page takes seconds in total, so this follows the ranges through one shared log by git's own rule:
    go to the first parent that has them unchanged, and stop at the commit where no parent does.
    """
    sha = next(iter(commits), None)
    # With no hunks, this only joins adjacent ranges.
    current = map_ranges_to_parent(ranges, []) or []
    while sha:
        commit = commits[sha]
        for parent in commit.parents:
            mapped = map_ranges_to_parent(current, commit.hunks.get(parent, []))
            if mapped is not None:
                sha, current = parent, mapped
                break
        else:
            return commit.date
    return ""


def write_sitemap_xml(path: Path, urls: Sequence[tuple[str, str]]) -> None:
    ET.register_namespace("", SITEMAP_NS)
    urlset = ET.Element(f"{{{SITEMAP_NS}}}urlset")
    for url, lastmod in urls:
        url_el = ET.SubElement(urlset, f"{{{SITEMAP_NS}}}url")
        loc_el = ET.SubElement(url_el, f"{{{SITEMAP_NS}}}loc")
        loc_el.text = url
        lastmod_el = ET.SubElement(url_el, f"{{{SITEMAP_NS}}}lastmod")
        lastmod_el.text = lastmod

    tree = ET.ElementTree(urlset)
    ET.indent(tree, space="  ")
    tree.write(path, encoding="utf-8", xml_declaration=True)
    with path.open("ab") as f:
        f.write(b"\n")


def extract_categories_body(markdown: str) -> str:
    """Return content from `Categories` through `Projects`, excluding later sections."""
    match = re.search(r"^#{1,2} Categories\n+(.*?)(?=^#{1,2} (?:Resources|Contributing)$|\Z)", markdown, re.MULTILINE | re.DOTALL)
    return match[1].rstrip() + "\n" if match else ""


def github_markdown_anchor(text: str) -> str:
    anchor = text.strip().lower()
    anchor = re.sub(r"[^\w\s-]", "", anchor)
    anchor = re.sub(r"\s", "-", anchor)
    return f"#{anchor}"


def link_llms_categories(readme_text: str, categories: Sequence[ParsedSection]) -> str:
    """Link the category index and use-case labels to their canonical pages."""
    # Subcategory line numbers refer to the full README, before we trim it for llms.txt.
    lines = readme_text.splitlines(keepends=True)
    category_urls = {}
    for category in categories:
        category_urls[github_markdown_anchor(category["name"])] = public_url(category_path(category["slug"]))
        for name, (start, _) in category["subcategory_lines"].items():
            url = public_url(category_path(category["slug"], slugify(name)))
            lines[start] = lines[start].replace(name, f"[{name}]({url})", 1)

    def replace_link(match: re.Match[str]) -> str:
        target = match.group(2)
        url = category_urls.get(target)
        if url is None:
            return match.group(0)
        return match.group(0).replace(f"({target})", f"({url})", 1)

    return "".join(MARKDOWN_LINK_RE.sub(replace_link, line) for line in lines)


def link_description_anchors_to_category_pages(categories: Sequence[ParsedSection]) -> None:
    """Point README anchor links in section descriptions at category pages, which lack those anchors."""
    category_paths = {github_markdown_anchor(category["name"]): category_path(category["slug"]) for category in categories}

    def replace_attrs(match: re.Match[str]) -> str:
        path = category_paths.get(match.group(1))
        return f'href="{path}"' if path else match.group(0)

    for category in categories:
        category["description_html"] = ANCHOR_LINK_ATTRS_RE.sub(replace_attrs, category["description_html"])


def annotate_entries_with_stats(
    markdown: str,
    stars_data: dict[str, dict],
    downloads_data: dict[str, int],
) -> str:
    """Append download and star counts to bullet entry lines.

    Both come from the first link that leaves this site: downloads by its display
    name (the same key the TSV cache uses), stars by its repository. Links in the
    description can point to other projects.
    """
    lines = markdown.splitlines(keepends=True)
    out: list[str] = []
    for line in lines:
        if not BULLET_LINE_RE.match(line):
            out.append(line)
            continue
        # Category and subcategory names link into the site itself, so they carry no counts.
        links = [(name, url) for name, url in MARKDOWN_LINK_RE.findall(line) if not url.startswith((SITE_URL, "#"))]
        parts: list[str] = []
        if links:
            name, url = links[0]
            # Stdlib entries would hit same-named PyPI backports (e.g. logging).
            if detect_source_type(url) != BUILTIN_FILTER:
                downloads = downloads_data.get(normalize(name))
                if downloads is not None:
                    parts.append(f"PyPI downloads/month: {downloads}")
            repo_key = extract_github_repo(url)
            entry = stars_data.get(repo_key) if repo_key else None
            if entry and "stars" in entry:
                parts.append(f"GitHub stars: {entry['stars']}")
        if not parts:
            out.append(line)
            continue
        stripped = line.rstrip("\n")
        ending = line[len(stripped) :]
        out.append(f"{stripped} ({', '.join(parts)}){ending}")
    return "".join(out)


def extract_entries(groups: list[ParsedGroup]) -> list[TemplateEntry]:
    """Flatten categories into individual library entries for table display.

    Entries appearing in multiple categories are merged into a single entry
    with lists of categories and groups.
    """
    seen: dict[tuple[str, str], TemplateEntry] = {}  # (url, name) -> entry
    entries: list[TemplateEntry] = []
    for group in groups:
        for cat in group["categories"]:
            for entry in cat["entries"]:
                key = (entry["url"], entry["name"])
                existing = seen.get(key)
                if existing is None:
                    existing = TemplateEntry(
                        name=entry["name"],
                        url=entry["url"],
                        description=entry["description"],
                        categories=[],
                        groups=[],
                        subcategories=[],
                        stars=None,
                        downloads=None,
                        owner=None,
                        last_commit_at=None,
                        source_type=detect_source_type(entry["url"]),
                        badge="Bundled" if entry["description"].startswith("(part of ") else None,
                        also_see=entry["also_see"],
                    )
                    seen[key] = existing
                    entries.append(existing)
                if cat["name"] not in existing["categories"]:
                    existing["categories"].append(cat["name"])
                if group["name"] not in existing["groups"]:
                    existing["groups"].append(group["name"])
                subcat = entry["subcategory"]
                if subcat:
                    sub_slug = slugify(subcat)
                    sub_url = category_path(cat["slug"], sub_slug)
                    if not any(s["url"] == sub_url for s in existing["subcategories"]):
                        existing["subcategories"].append(
                            TemplateSubcategory(
                                name=subcat,
                                category=cat["name"],
                                slug=sub_slug,
                                url=sub_url,
                            )
                        )
    return entries


def build(repo_root: Path) -> None:
    """Main build: parse README, render single-page HTML via Jinja2 templates."""
    website = repo_root / "website"
    readme_text = (repo_root / "README.md").read_text(encoding="utf-8")

    # git reads the history the sitemap needs while the pages render.
    last_change = ("-1", "--format=%cs", "--no-patch")
    readme_history = start_readme_history(repo_root)
    readme_change = start_git_log(repo_root, *last_change, "--", "README.md")
    # Stdlib entries span sections. Match their primary links, including removed entries.
    builtin_change = start_git_log(repo_root, *last_change, "-G", r"^ *- \[[^]]+\]\(https?://docs\.python\.org/", "--", "README.md")
    sponsorship_change = start_git_log(repo_root, *last_change, "--", "SPONSORSHIP.md")
    intro_changes = start_git_log(repo_root, "--format=%cs", "--name-only", "--", INTROS_PATH)

    subtitle = ""
    for line in readme_text.split("\n"):
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            subtitle = stripped
            break

    parsed_groups = parse_readme(readme_text)
    sponsors = parse_sponsors(readme_text)
    for sponsor in sponsors:
        # Lets sponsors tell website clicks from README clicks
        sponsor["url"] = sponsor["url"].replace("utm_content=readme", "utm_content=website")

    categories = [cat for g in parsed_groups for cat in g["categories"]]
    cat_slugs = [cat["slug"] for cat in categories]
    group_slugs = [g["slug"] for g in parsed_groups]
    all_top_level_slugs = cat_slugs + group_slugs + [BUILTIN_SLUG]
    duplicates = {s for s, n in Counter(all_top_level_slugs).items() if n > 1}
    if duplicates:
        raise ValueError(f"slug collision in /categories/ namespace: {sorted(duplicates)}. Rename a category or group so their slugs differ.")
    link_description_anchors_to_category_pages(categories)
    total_entries = sum(c["entry_count"] for c in categories)
    entries = extract_entries(parsed_groups)
    build_date = datetime.now(UTC)

    stars_data = load_stars(website / "data" / "github_stars.json")
    downloads_data = load_downloads(website / "data" / "pypi_downloads.tsv")
    pypi_badges = load_pypi_badges()

    repo_self = stars_data.get("vinta/awesome-python", {})
    repo_stars = None
    if "stars" in repo_self:
        stars_val = repo_self["stars"]
        repo_stars = f"{stars_val // 1000}k" if stars_val >= 1000 else str(stars_val)

    for entry in entries:
        repo_key = extract_github_repo(entry["url"])
        if not repo_key and entry.get("source_type") == BUILTIN_FILTER:
            repo_key = "python/cpython"
        if repo_key and repo_key in stars_data:
            sd = stars_data[repo_key]
            entry["stars"] = sd["stars"]
            entry["owner"] = sd["owner"]
            entry["last_commit_at"] = sd.get("last_commit_at", "")
        # Stdlib entries would hit same-named PyPI backports (e.g. asyncio), not the stdlib.
        if entry["source_type"] == BUILTIN_FILTER:
            entry["badge"] = BUILTIN_FILTER
        else:
            entry["downloads"] = downloads_data.get(normalize(entry["name"]))
            entry["badge"] = entry["badge"] or pypi_badges.get(normalize(entry["name"]), "Not on PyPI")

    entries = sort_entries(entries)
    category_urls = {section["name"]: category_path(section["slug"]) for section in [*categories, *parsed_groups]}
    builtin_entries = [e for e in entries if e.get("source_type") == BUILTIN_FILTER]

    template_cache = website / "__pycache__"
    template_cache.mkdir(exist_ok=True)
    env = Environment(
        loader=FileSystemLoader(website / "templates"),
        bytecode_cache=FileSystemBytecodeCache(str(template_cache)),
        autoescape=True,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    env.filters["slugify"] = slugify
    site_dir = website / "output"
    # Pages render into memory first, while a background thread deletes the last build's hundreds of files.
    wait_clearing = start_clear_dir(site_dir)

    def asset_url(filename: str) -> str:
        version = hashlib.sha256((website / "static" / filename).read_bytes()).hexdigest()[:12]
        return f"/static/{filename}?v={version}"

    # Jinja's inferred globals type only includes its built-in functions.
    template_globals = cast(dict[str, object], env.globals)
    template_globals["stylesheet_url"] = asset_url("style.css")
    template_globals["main_js_url"] = asset_url("main.js")

    homepage_description = (
        "An opinionated guide to the best Python frameworks, libraries, and tools. "
        f"Explore {len(entries)} curated projects across {len(categories)} categories, "
        "from AI and agents to data science and web development."
    )

    pages: dict[str, str] = {}  # HTML by URL path
    pages["/"] = env.get_template("index.html").render(
        categories=categories,
        subtitle=subtitle,
        entries=entries,
        total_categories=len(categories),
        repo_stars=repo_stars,
        sponsors=sponsors,
        category_urls=category_urls,
        homepage_description=homepage_description,
        json_ld=build_json_ld("CollectionPage", name="Awesome Python", url=SITE_URL, description=homepage_description, entries=entries),
    )

    tpl_category = env.get_template("category.html")
    leads: dict[str, str] = {}  # by page path, filled as pages render

    def render_category(
        name: str,
        *,
        path: str,
        description: str = "",
        description_html: str = "",
        entries: Sequence[TemplateEntry],
        parent_category: ParsedSection | None = None,
        group_categories: Sequence[ParsedSection] | None = None,
        entry_groups: Sequence[EntryGroup] = (),
    ) -> None:
        category_url = public_url(path)
        parent_name = parent_category["name"] if parent_category else None
        category_title = category_meta_title(name, parent_name)
        page_entries = [entry for group in entry_groups for entry in group["entries"]] if entry_groups else entries
        intro_path = repo_root / INTROS_PATH / f"{path.removeprefix('/categories/').strip('/')}.md"
        intro_html, guide_html, intro_lead, leads[path] = load_category_intro(intro_path, [e["name"] for e in page_entries])
        if intro_lead:
            category_description = intro_lead
        elif parent_name:
            category_description = subcategory_meta_description(name, parent_name, [e["name"] for e in entries])
        else:
            category_description = category_meta_description(name, len(entries), description)
        breadcrumbs = [("Awesome Python", SITE_URL)]
        if parent_category:
            breadcrumbs.append((parent_category["name"], public_url(category_path(parent_category["slug"]))))
        breadcrumbs.append((name, category_url))
        pages[path] = tpl_category.render(
            category_name=name,
            description_html=description_html,
            category_title=category_title,
            category_url=category_url,
            category_description=category_description,
            intro_html=intro_html,
            guide_html=guide_html,
            related_html=", ".join(CATEGORY_LINK_RE.findall(description_html)),
            entries=entries,
            entry_groups=entry_groups,
            category_urls=category_urls,
            current_path=path,
            parent_category=parent_category,
            group_categories=group_categories,
            json_ld=build_json_ld(
                "CollectionPage", name=category_title.removesuffix(" - Awesome Python"), url=category_url, description=category_description, entries=page_entries, breadcrumbs=breadcrumbs
            ),
            sponsors=sponsors,
        )

    entries_by_key = {(e["url"], e["name"]): e for e in entries}
    section_groups = {category["name"]: group_section_entries(category, entries_by_key) for category in categories}
    for category in categories:
        render_category(
            category["name"],
            path=category_path(category["slug"]),
            description=category["description"],
            description_html=category["description_html"],
            entries=[e for e in entries if category["name"] in e["categories"]],
            entry_groups=section_groups[category["name"]],
        )

    # Group pages show their categories' leads, so they render after them.
    for group in parsed_groups:
        render_category(
            group["name"],
            path=category_path(group["slug"]),
            entries=[e for e in entries if group["name"] in e["groups"]],
            group_categories=group["categories"],
            entry_groups=group_entries_by_section(group["categories"], entries_by_key, leads),
        )

    if builtin_entries:
        render_category(
            BUILTIN_FILTER,
            path=category_path(BUILTIN_SLUG),
            entries=builtin_entries,
        )

    use_cases = [(category, group) for category in categories for group in section_groups[category["name"]] if group["name"]]
    for category, use_case in use_cases:
        render_category(
            use_case["name"],
            path=use_case["url"],
            entries=sort_entries(use_case["entries"]),
            parent_category=category,
            entry_groups=[EntryGroup(name="", slug="", url="", lead="", entries=use_case["entries"])],
        )

    pages["/sponsorship/"] = env.get_template("sponsorship.html").render(
        repo_stars=repo_stars,
        sponsors=sponsors,
        sponsorship_description=SPONSORSHIP_DESCRIPTION,
        json_ld=build_json_ld(
            "WebPage",
            name="Sponsor Awesome Python",
            url=SPONSORSHIP_PUBLIC_URL,
            description=SPONSORSHIP_DESCRIPTION,
            breadcrumbs=[("Awesome Python", SITE_URL), ("Sponsorship", SPONSORSHIP_PUBLIC_URL)],
        ),
    )

    wait_clearing()
    shutil.copytree(website / "static", site_dir / "static")
    for path, html in pages.items():
        page_dir = site_dir / path.strip("/")
        page_dir.mkdir(parents=True, exist_ok=True)
        (page_dir / "index.html").write_text(html, encoding="utf-8")

    # GitHub Pages serves a root 404.html for every missing URL.
    (site_dir / "404.html").write_text(
        env.get_template("404.html").render(
            categories=categories,
            category_urls=category_urls,
        ),
        encoding="utf-8",
    )

    redirects_file = website / "data" / "redirects.json"
    redirects = json.loads(redirects_file.read_text(encoding="utf-8")) if redirects_file.exists() else {}
    for old_path, new_path in redirects.items():
        tpl_redirect = env.get_template("redirect.html")
        stub = site_dir / old_path.strip("/") / "index.html"
        if stub.exists():
            raise ValueError(f"redirect source {old_path} is a live page; remove it from redirects.json")
        if not (site_dir / new_path.strip("/") / "index.html").exists():
            raise ValueError(f"redirect target {new_path} for {old_path} does not exist")
        stub.parent.mkdir(parents=True, exist_ok=True)
        stub.write_text(tpl_redirect.render(target_url=SITE_URL + new_path.lstrip("/")), encoding="utf-8")

    llms_txt = env.get_template("llms.txt").render(
        subtitle=subtitle,
        build_date=build_date.date().isoformat(),
        site_url=SITE_URL,
        sponsorship_url=SPONSORSHIP_PUBLIC_URL,
        sitemap_url=SITEMAP_URL,
        categories_md=annotate_entries_with_stats(extract_categories_body(link_llms_categories(readme_text, categories)), stars_data, downloads_data),
        total_entries=total_entries,
        total_categories=len(categories),
    )
    (site_dir / "robots.txt").write_text(build_robots_txt(), encoding="utf-8")
    # Daily star and download refreshes are not significant changes, so lastmod follows commits to the page's own content.
    build_day = build_date.date().isoformat()
    readme_date = readme_change().decode().strip() or build_day
    intro_dates = parse_intro_dates(intro_changes().decode())
    readme_commits = parse_readme_history(b"\n".join(read() for read in readme_history))

    def category_lastmod(slug: str, content_date: str) -> str:
        return max(content_date, intro_dates.get(slug, "")) or build_day

    section_dates = {c["slug"]: category_lastmod(c["slug"], readme_last_change(readme_commits, c["lines"])) for c in categories}
    sitemap_urls = [(SITE_URL, readme_date)]
    sitemap_urls.extend((public_url(category_path(c["slug"])), section_dates[c["slug"]]) for c in categories)
    for group in parsed_groups:
        latest_section = max(section_dates[c["slug"]] for c in group["categories"])
        sitemap_urls.append((public_url(category_path(group["slug"])), category_lastmod(group["slug"], latest_section)))
    if builtin_entries:
        sitemap_urls.append((public_url(category_path(BUILTIN_SLUG)), category_lastmod(BUILTIN_SLUG, builtin_change().decode().strip())))
    for parent, use_case in use_cases:
        # The parent heading sets the breadcrumb and URL. Its guide and sibling lists aren't on this page.
        heading = parent["lines"][0]
        entries_date = readme_last_change(readme_commits, (heading, heading + 1), parent["subcategory_lines"][use_case["name"]])
        sitemap_urls.append((public_url(use_case["url"]), category_lastmod(f"{parent['slug']}/{use_case['slug']}", entries_date)))
    sitemap_urls.append((SPONSORSHIP_PUBLIC_URL, sponsorship_change().decode().strip() or build_day))
    write_sitemap_xml(site_dir / "sitemap.xml", sitemap_urls)
    (site_dir / "llms.txt").write_text(llms_txt.rstrip() + "\n", encoding="utf-8")

    print(f"Built site with {len(parsed_groups)} groups, {len(categories)} categories")
    print(f"Total entries: {total_entries}")
    print(f"Output: {site_dir}")


if __name__ == "__main__":
    build(Path(__file__).parent.parent)
