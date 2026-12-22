#!/usr/bin/env python3
"""Build a single-page HTML site from README.md for the awesome-python website."""

import hashlib
import json
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from collections import Counter
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import TypedDict, cast
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from jinja2 import Environment, FileSystemLoader
from markdown_it import MarkdownIt
from markdown_it.tree import SyntaxTreeNode

from fetch_pypi_downloads_via_clickpy import OVERRIDES_FILE, normalize
from readme_parser import AlsoSee, ParsedGroup, ParsedSection, parse_readme, parse_sponsors, render_inline_text, slugify

GITHUB_REPO_URL_RE = re.compile(r"^https?://github\.com/([^/]+/[^/]+?)(?:\.git)?/?$")
MARKDOWN_LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")
BULLET_LINE_RE = re.compile(r"^\s*-\s")
ANCHOR_LINK_ATTRS_RE = re.compile(r'href="(#[^"]*)" target="_blank" rel="noopener"')
SITE_URL = "https://awesome-python.com/"
SITEMAP_URL = f"{SITE_URL}sitemap.xml"
SITEMAP_NS = "http://www.sitemaps.org/schemas/sitemap/0.9"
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
BUILTIN_PATH = f"/categories/{BUILTIN_SLUG}/"
BUILTIN_PUBLIC_URL = f"{SITE_URL}categories/{BUILTIN_SLUG}/"

SPONSORSHIP_PATH = "/sponsorship/"
SPONSORSHIP_PUBLIC_URL = f"{SITE_URL}sponsorship/"
SPONSORSHIP_DESCRIPTION = "Sponsorship for Awesome Python: tiers, audience, and how to get your product in front of professional Python developers evaluating tools for production use."

BUNDLED_PREFIX_RE = re.compile(r"^\(part of ")

# Category intros name projects as their docs do, README entries by their PyPI name
PICK_ALIASES = {
    "Airflow": "apache-airflow",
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
    value: str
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
    bundled: bool
    badge: str | None
    also_see: list[AlsoSee]


class EntryGroup(TypedDict):
    name: str  # empty for a page with a single unnamed group
    slug: str
    url: str  # links the group heading to its own page, empty when it has none
    lead: str  # the section intro's first paragraph as HTML, shown under the heading on group pages
    entries: list[TemplateEntry]


class SyntheticCategory(TypedDict):
    name: str
    slug: str
    description: str
    description_html: str


TemplateCategory = ParsedSection | SyntheticCategory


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


def sponsor_website_url(url: str) -> str:
    """Set utm_content=website so sponsors can tell website clicks from README clicks."""
    parts = urlsplit(url)
    pairs = parse_qsl(parts.query, keep_blank_values=True)
    if not any(k == "utm_content" for k, _ in pairs):
        return url
    query = [(k, "website" if k == "utm_content" else v) for k, v in pairs]
    return urlunsplit(parts._replace(query=urlencode(query)))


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
ISPARTOF_WEBSITE = {"@type": "WebSite", "@id": WEBSITE_ID}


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


def build_homepage_json_ld(entries: Sequence[TemplateEntry], total_categories: int) -> dict:
    description = (
        "An opinionated guide to the best Python frameworks, libraries, and tools. "
        f"Explore {len(entries)} curated projects across {total_categories} categories, "
        "from AI and agents to data science and web development."
    )
    return {
        "@context": "https://schema.org",
        "@graph": [
            _website_node(),
            {
                "@type": "CollectionPage",
                "@id": SITE_URL,
                "name": "Awesome Python",
                "url": SITE_URL,
                "description": description,
                "isPartOf": ISPARTOF_WEBSITE,
                "inLanguage": "en",
                "mainEntity": _item_list_payload(entries),
            },
        ],
    }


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
    md = MarkdownIt("commonmark", {"html": False})
    tokens = md.parse(link_intro_picks(path.read_text(encoding="utf-8"), entry_names))
    for token in tokens:
        for child in token.children or []:
            if child.type == "link_open" and not str(child.attrGet("href")).startswith("#"):
                child.attrSet("target", "_blank")
                child.attrSet("rel", "noopener")
    lead = next(node for node in SyntaxTreeNode(tokens).children if node.type == "paragraph")
    split_at = next(j for j, token in enumerate(tokens) if token.type == "paragraph_close" and token.level == 0) + 1
    for i, token in enumerate(tokens):
        if token.type == "inline" and token.level == 1 and token.content == "How to choose:" and i + 2 < len(tokens) and tokens[i + 2].type == "bullet_list_open":
            split_at = next(j for j in range(i + 3, len(tokens)) if tokens[j].type == "bullet_list_close" and tokens[j].level == 0) + 1
            break
    render = md.renderer.render
    return (
        render(tokens[:split_at], md.options, {}),
        render(tokens[split_at:], md.options, {}),
        render_inline_text(lead.children[0].children),
        render(lead.to_tokens(), md.options, {}),
    )


def group_section_entries(section: ParsedSection, entries_by_key: dict[tuple[str, str], TemplateEntry]) -> list[EntryGroup]:
    """Group a section's entries by use case (subcategory), both in README order."""
    groups: dict[str, EntryGroup] = {}
    for parsed in section["entries"]:
        name = parsed["subcategory"]
        slug = slugify(name) if name else ""
        group = groups.setdefault(name, EntryGroup(name=name, slug=slug, url=subcategory_path(section["slug"], slug) if name else "", lead="", entries=[]))
        group["entries"].append(entries_by_key[(parsed["url"], parsed["name"])])
    return list(groups.values())


def group_entries_by_section(sections: Sequence[ParsedSection], entries_by_key: dict[tuple[str, str], TemplateEntry], intros_dir: Path) -> list[EntryGroup]:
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
        groups.append(EntryGroup(name=section["name"], slug=section["slug"], url=category_path(section), lead=load_category_intro(intros_dir / f"{section['slug']}.md")[3], entries=entries))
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


def build_category_json_ld(
    name: str,
    url: str,
    description: str,
    entries: Sequence[TemplateEntry],
    breadcrumbs: Sequence[tuple[str, str]],
) -> dict:
    return {
        "@context": "https://schema.org",
        "@graph": [
            _website_node(),
            {
                "@type": "CollectionPage",
                "@id": url,
                "name": name,
                "url": url,
                "description": description,
                "isPartOf": ISPARTOF_WEBSITE,
                "inLanguage": "en",
                "mainEntity": _item_list_payload(entries),
            },
            build_breadcrumb_json_ld(breadcrumbs),
        ],
    }


def build_sponsorship_json_ld() -> dict:
    return {
        "@context": "https://schema.org",
        "@graph": [
            _website_node(),
            {
                "@type": "WebPage",
                "@id": SPONSORSHIP_PUBLIC_URL,
                "name": "Sponsor Awesome Python",
                "url": SPONSORSHIP_PUBLIC_URL,
                "description": SPONSORSHIP_DESCRIPTION,
                "isPartOf": ISPARTOF_WEBSITE,
                "inLanguage": "en",
            },
            build_breadcrumb_json_ld(
                [
                    ("Awesome Python", SITE_URL),
                    ("Sponsorship", SPONSORSHIP_PUBLIC_URL),
                ]
            ),
        ],
    }


def category_path(category: ParsedSection) -> str:
    return f"/categories/{category['slug']}/"


def category_public_url(category: ParsedSection) -> str:
    return f"{SITE_URL}categories/{category['slug']}/"


def group_path(group_slug: str) -> str:
    return f"/categories/{group_slug}/"


def group_public_url(group_slug: str) -> str:
    return f"{SITE_URL}categories/{group_slug}/"


def subcategory_path(category_slug: str, subcategory_slug: str) -> str:
    return f"/categories/{category_slug}/{subcategory_slug}/"


def subcategory_public_url(category_slug: str, subcategory_slug: str) -> str:
    return f"{SITE_URL}categories/{category_slug}/{subcategory_slug}/"


def synthetic_category(name: str, slug: str) -> SyntheticCategory:
    return {"name": name, "slug": slug, "description": "", "description_html": ""}


def git_last_change_date(repo_root: Path, *log_args: str) -> str:
    """Return the date of the last commit matching `git log` args, or "" without git history."""
    result = subprocess.run(["git", "log", "-1", "--format=%cs", "--no-patch", *log_args], cwd=repo_root, capture_output=True, text=True, check=False)
    return result.stdout.strip()


def category_intro_dates(repo_root: Path) -> dict[str, str]:
    """Read the latest change to each intro, including deletions, in one pass."""
    directory = "website/data/category_intros/"
    result = subprocess.run(["git", "log", "--format=%cs", "--name-only", "--", directory], cwd=repo_root, capture_output=True, text=True, check=False)
    dates: dict[str, str] = {}
    day = ""
    for line in result.stdout.splitlines():
        if line.startswith(directory):
            dates.setdefault(line.removeprefix(directory).removesuffix(".md"), day)
        elif line:
            day = line
    return dates


def readme_last_change(repo_root: Path, *ranges: tuple[int, int]) -> str:
    """Convert Markdown source ranges to Git's one-based, inclusive line ranges."""
    args = []
    for start, end in ranges:
        args.extend(("-L", f"{start + 1},{end}:README.md"))
    return git_last_change_date(repo_root, *args)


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


def top_level_heading_text(line: str) -> str | None:
    stripped = line.strip()
    match = re.match(r"^(#{1,2})\s+(.+)$", stripped)
    if match is None:
        return None
    return match.group(2).strip().strip("#").strip().strip("*").strip()


def extract_categories_body(markdown: str) -> str:
    """Return content from `Categories` through `Projects`, excluding later sections."""
    lines = markdown.splitlines(keepends=True)
    start_idx = None
    end_idx = len(lines)
    for i, line in enumerate(lines):
        heading = top_level_heading_text(line)
        if heading is None:
            continue
        if start_idx is None and heading.lower() == "categories":
            start_idx = i + 1
            while start_idx < len(lines) and lines[start_idx].strip() == "":
                start_idx += 1
        elif start_idx is not None and heading.lower() in ("resources", "contributing"):
            end_idx = i
            break
    if start_idx is None:
        return ""
    return "".join(lines[start_idx:end_idx]).rstrip() + "\n"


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
        public_url = category_public_url(category)
        category_urls[f"#{category['slug']}"] = public_url
        category_urls[github_markdown_anchor(category["name"])] = public_url
        for name, (start, _) in category["subcategory_lines"].items():
            url = subcategory_public_url(category["slug"], slugify(name))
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
    category_paths = {}
    for category in categories:
        category_paths[f"#{category['slug']}"] = category_path(category)
        category_paths[github_markdown_anchor(category["name"])] = category_path(category)

    def replace_attrs(match: re.Match[str]) -> str:
        path = category_paths.get(match.group(1))
        return f'href="{path}"' if path else match.group(0)

    for category in categories:
        category["description_html"] = ANCHOR_LINK_ATTRS_RE.sub(replace_attrs, category["description_html"])


def build_llms_txt(
    template_text: str,
    *,
    readme_text: str,
    subtitle: str,
    build_date: str,
    stars_data: dict[str, dict],
    downloads_data: dict[str, int],
    categories: Sequence[ParsedSection],
    total_entries: int,
) -> str:
    """Render the llms.txt entry point with the curated category shortlist."""
    linked_readme = link_llms_categories(readme_text, categories)
    categories_md = annotate_entries_with_stats(
        extract_categories_body(linked_readme).rstrip(),
        stars_data,
        downloads_data,
    )
    text_env = Environment(autoescape=False, trim_blocks=True, lstrip_blocks=True)
    rendered = text_env.from_string(template_text).render(
        subtitle=subtitle,
        build_date=build_date,
        site_url=SITE_URL,
        github_repo_url="https://github.com/vinta/awesome-python",
        contributing_url="https://github.com/vinta/awesome-python/blob/master/CONTRIBUTING.md",
        sponsorship_url=SPONSORSHIP_PUBLIC_URL,
        sitemap_url=SITEMAP_URL,
        categories_md=categories_md,
        total_entries=total_entries,
        total_categories=len(categories),
    )
    return rendered.rstrip() + "\n"


def annotate_entries_with_stats(
    markdown: str,
    stars_data: dict[str, dict],
    downloads_data: dict[str, int],
) -> str:
    """Append download and star counts to bullet entry lines.

    Downloads are looked up by the first link's display name (the same key the
    TSV cache uses); stars by the first GitHub link with known star data.
    """
    lines = markdown.splitlines(keepends=True)
    out: list[str] = []
    for line in lines:
        if not BULLET_LINE_RE.match(line):
            out.append(line)
            continue
        links = MARKDOWN_LINK_RE.findall(line)
        parts: list[str] = []
        if links:
            name, url = links[0]
            # Category-index bullets link into the site itself, and stdlib entries
            # would hit same-named PyPI backports (e.g. logging) — no counts for either.
            if not url.startswith((SITE_URL, "#")) and detect_source_type(url) != BUILTIN_FILTER:
                downloads = downloads_data.get(normalize(name))
                if downloads is not None:
                    parts.append(f"PyPI downloads/month: {downloads}")
        for _, url in links:
            repo_key = extract_github_repo(url)
            if not repo_key:
                continue
            entry = stars_data.get(repo_key)
            if entry and "stars" in entry:
                parts.append(f"GitHub stars: {entry['stars']}")
                break
        if not parts:
            out.append(line)
            continue
        stripped = line.rstrip("\n")
        ending = line[len(stripped) :]
        out.append(f"{stripped} ({', '.join(parts)}){ending}")
    return "".join(out)


def remove_sponsors_section(markdown: str) -> str:
    lines = markdown.splitlines(keepends=True)
    start_idx = None
    for i, line in enumerate(lines):
        heading = top_level_heading_text(line)
        if heading and heading.lower() == "sponsors":
            start_idx = i
            break

    if start_idx is None:
        return markdown

    end_idx = len(lines)
    for i, line in enumerate(lines[start_idx + 1 :], start=start_idx + 1):
        if top_level_heading_text(line):
            end_idx = i
            break

    return "".join(lines[:start_idx] + lines[end_idx:])


def extract_entries(
    categories: list[ParsedSection],
    groups: list[ParsedGroup],
) -> list[TemplateEntry]:
    """Flatten categories into individual library entries for table display.

    Entries appearing in multiple categories are merged into a single entry
    with lists of categories and groups.
    """
    cat_to_group = {cat["name"]: group["name"] for group in groups for cat in group["categories"]}

    seen: dict[tuple[str, str], TemplateEntry] = {}  # (url, name) -> entry
    entries: list[TemplateEntry] = []
    for cat in categories:
        group_name = cat_to_group.get(cat["name"], "Other")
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
                    bundled=bool(BUNDLED_PREFIX_RE.match(entry["description"])),
                    badge=None,
                    also_see=entry["also_see"],
                )
                seen[key] = existing
                entries.append(existing)
            if cat["name"] not in existing["categories"]:
                existing["categories"].append(cat["name"])
            if group_name not in existing["groups"]:
                existing["groups"].append(group_name)
            subcat = entry["subcategory"]
            if subcat:
                scoped = f"{cat['name']} > {subcat}"
                if not any(s["value"] == scoped for s in existing["subcategories"]):
                    sub_slug = slugify(subcat)
                    existing["subcategories"].append(
                        TemplateSubcategory(
                            name=subcat,
                            value=scoped,
                            slug=sub_slug,
                            url=f"/categories/{cat['slug']}/{sub_slug}/",
                        )
                    )
    return entries


def build(repo_root: Path) -> None:
    """Main build: parse README, render single-page HTML via Jinja2 templates."""
    website = repo_root / "website"
    readme_text = (repo_root / "README.md").read_text(encoding="utf-8")

    subtitle = ""
    for line in readme_text.split("\n"):
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            subtitle = stripped
            break

    parsed_groups = parse_readme(readme_text)
    sponsors = parse_sponsors(readme_text)
    for sponsor in sponsors:
        sponsor["url"] = sponsor_website_url(sponsor["url"])

    categories = [cat for g in parsed_groups for cat in g["categories"]]
    cat_slugs = [cat["slug"] for cat in categories]
    group_slugs = [g["slug"] for g in parsed_groups]
    all_top_level_slugs = cat_slugs + group_slugs + [BUILTIN_SLUG]
    duplicates = {s for s, n in Counter(all_top_level_slugs).items() if n > 1}
    if duplicates:
        raise ValueError(f"slug collision in /categories/ namespace: {sorted(duplicates)}. Rename a category or group so their slugs differ.")
    link_description_anchors_to_category_pages(categories)
    total_entries = sum(c["entry_count"] for c in categories)
    entries = extract_entries(categories, parsed_groups)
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
        if entry.get("source_type") != BUILTIN_FILTER:
            entry["downloads"] = downloads_data.get(normalize(entry["name"]))
        entry["badge"] = pypi_badges.get(normalize(entry["name"]))

    entries = sort_entries(entries)
    category_urls = {cat["name"]: category_path(cat) for cat in categories}

    filter_urls: dict[str, str] = dict(category_urls)
    for group in parsed_groups:
        filter_urls[group["name"]] = group_path(group["slug"])
    builtin_entries = [e for e in entries if e.get("source_type") == BUILTIN_FILTER]

    env = Environment(
        loader=FileSystemLoader(website / "templates"),
        autoescape=True,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    env.filters["slugify"] = slugify
    site_dir = website / "output"
    if site_dir.exists():
        shutil.rmtree(site_dir)
    site_dir.mkdir(parents=True)

    static_dir = site_dir / "static"
    shutil.copytree(website / "static", static_dir)

    def asset_url(filename: str) -> str:
        version = hashlib.sha256((static_dir / filename).read_bytes()).hexdigest()[:12]
        return f"/static/{filename}?v={version}"

    # Jinja's inferred globals type only includes its built-in functions.
    template_globals = cast(dict[str, object], env.globals)
    template_globals["stylesheet_url"] = asset_url("style.css")
    template_globals["main_js_url"] = asset_url("main.js")

    homepage_json_ld = json.dumps(
        build_homepage_json_ld(entries, len(categories)),
        ensure_ascii=False,
    ).replace("</", "<\\/")

    tpl_index = env.get_template("index.html")
    (site_dir / "index.html").write_text(
        tpl_index.render(
            categories=categories,
            subtitle=subtitle,
            entries=entries,
            total_entries=total_entries,
            total_categories=len(categories),
            repo_stars=repo_stars,
            sponsors=sponsors,
            category_urls=category_urls,
            filter_urls=filter_urls,
            homepage_json_ld=homepage_json_ld,
        ),
        encoding="utf-8",
    )

    tpl_category = env.get_template("category.html")
    categories_dir = site_dir / "categories"

    def render_category(
        category: TemplateCategory,
        *,
        category_url: str,
        entries: Sequence[TemplateEntry],
        current_path: str,
        page_dir: Path,
        parent_category: ParsedSection | None = None,
        group_categories: Sequence[ParsedSection] | None = None,
        entry_groups: Sequence[EntryGroup] = (),
    ) -> None:
        page_dir.mkdir(parents=True, exist_ok=True)
        parent_name = parent_category["name"] if parent_category else None
        category_title = category_meta_title(category["name"], parent_name)
        page_entries = [entry for group in entry_groups for entry in group["entries"]] if entry_groups else entries
        intro_html, guide_html, intro_lead, _ = load_category_intro(
            website / "data" / "category_intros" / f"{current_path.removeprefix('/categories/').strip('/')}.md", [e["name"] for e in page_entries]
        )
        if intro_lead:
            category_description = intro_lead
        elif parent_name:
            category_description = subcategory_meta_description(category["name"], parent_name, [e["name"] for e in entries])
        else:
            category_description = category_meta_description(category["name"], len(entries), category["description"])
        breadcrumbs = [("Awesome Python", SITE_URL)]
        if parent_category:
            breadcrumbs.append((parent_category["name"], category_public_url(parent_category)))
        breadcrumbs.append((category["name"], category_url))
        category_json_ld = json.dumps(
            build_category_json_ld(category_title.removesuffix(" - Awesome Python"), category_url, category_description, page_entries, breadcrumbs),
            ensure_ascii=False,
        ).replace("</", "<\\/")
        (page_dir / "index.html").write_text(
            tpl_category.render(
                category=category,
                category_title=category_title,
                category_url=category_url,
                category_description=category_description,
                intro_html=intro_html,
                guide_html=guide_html,
                entries=entries,
                entry_groups=entry_groups,
                total_categories=len(categories),
                category_urls=category_urls,
                current_path=current_path,
                filter_urls=filter_urls,
                parent_category=parent_category,
                group_categories=group_categories,
                category_json_ld=category_json_ld,
                sponsors=sponsors,
            ),
            encoding="utf-8",
        )

    entries_by_key = {(e["url"], e["name"]): e for e in entries}
    section_groups = {category["name"]: group_section_entries(category, entries_by_key) for category in categories}
    for category in categories:
        render_category(
            category,
            category_url=category_public_url(category),
            entries=[e for e in entries if category["name"] in e["categories"]],
            current_path=category_path(category),
            page_dir=categories_dir / category["slug"],
            entry_groups=section_groups[category["name"]],
        )

    for group in parsed_groups:
        render_category(
            synthetic_category(group["name"], group["slug"]),
            category_url=group_public_url(group["slug"]),
            entries=[e for e in entries if group["name"] in e["groups"]],
            current_path=group_path(group["slug"]),
            page_dir=categories_dir / group["slug"],
            group_categories=group["categories"],
            entry_groups=group_entries_by_section(group["categories"], entries_by_key, website / "data" / "category_intros"),
        )

    if builtin_entries:
        render_category(
            synthetic_category(BUILTIN_FILTER, BUILTIN_SLUG),
            category_url=BUILTIN_PUBLIC_URL,
            entries=builtin_entries,
            current_path=BUILTIN_PATH,
            page_dir=categories_dir / BUILTIN_SLUG,
        )

    sponsorship_dir = site_dir / "sponsorship"
    sponsorship_dir.mkdir(parents=True, exist_ok=True)
    tpl_sponsorship = env.get_template("sponsorship.html")
    hero_stats: list[str] = []
    if repo_stars:
        hero_stats.append(f"{repo_stars}+ stars on GitHub")
    (sponsorship_dir / "index.html").write_text(
        tpl_sponsorship.render(
            hero_stats=hero_stats,
            sponsorship_description=SPONSORSHIP_DESCRIPTION,
            sponsorship_json_ld=json.dumps(build_sponsorship_json_ld(), ensure_ascii=False).replace("</", "<\\/"),
        ),
        encoding="utf-8",
    )

    # GitHub Pages serves a root 404.html for every missing URL.
    (site_dir / "404.html").write_text(
        env.get_template("404.html").render(
            categories=categories,
            entries=entries,
            total_categories=len(categories),
            category_urls=category_urls,
        ),
        encoding="utf-8",
    )

    subcat_to_entries: dict[str, list[TemplateEntry]] = {}
    subcat_meta: dict[str, tuple[str, str, str]] = {}  # value -> (cat_slug, sub_slug, sub_name)
    cat_slug_by_url_prefix = {f"/categories/{c['slug']}/": c["slug"] for c in categories}
    cat_by_slug = {c["slug"]: c for c in categories}
    for entry in entries:
        for sub in entry.get("subcategories", []):
            value = sub["value"]
            subcat_to_entries.setdefault(value, []).append(entry)
            if value not in subcat_meta:
                for prefix, cat_slug in cat_slug_by_url_prefix.items():
                    if sub["url"].startswith(prefix):
                        subcat_meta[value] = (cat_slug, sub["slug"], sub["name"])
                        break

    for value, (cat_slug, sub_slug, sub_name) in subcat_meta.items():
        render_category(
            synthetic_category(sub_name, sub_slug),
            category_url=subcategory_public_url(cat_slug, sub_slug),
            entries=subcat_to_entries[value],
            current_path=subcategory_path(cat_slug, sub_slug),
            page_dir=categories_dir / cat_slug / sub_slug,
            parent_category=cat_by_slug[cat_slug],
            entry_groups=[EntryGroup(name="", slug="", url="", lead="", entries=group["entries"]) for group in section_groups[cat_by_slug[cat_slug]["name"]] if group["name"] == sub_name],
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

    llms_template = (website / "templates" / "llms.txt").read_text(encoding="utf-8")
    llms_txt = build_llms_txt(
        llms_template,
        readme_text=readme_text,
        subtitle=subtitle,
        build_date=build_date.date().isoformat(),
        stars_data=stars_data,
        downloads_data=downloads_data,
        categories=categories,
        total_entries=total_entries,
    )
    (site_dir / "robots.txt").write_text(build_robots_txt(), encoding="utf-8")
    # Daily star and download refreshes are not significant changes, so lastmod follows commits to the page's own content.
    build_day = build_date.date().isoformat()
    readme_date = git_last_change_date(repo_root, "--", "README.md") or build_day
    intro_dates = category_intro_dates(repo_root)

    def category_lastmod(slug: str, content_date: str) -> str:
        return max(content_date, intro_dates.get(slug, "")) or build_day

    section_dates = {c["slug"]: category_lastmod(c["slug"], readme_last_change(repo_root, c["lines"])) for c in categories}
    sitemap_urls = [(SITE_URL, readme_date)]
    sitemap_urls.extend((category_public_url(c), section_dates[c["slug"]]) for c in categories)
    for group in parsed_groups:
        latest_section = max(section_dates[c["slug"]] for c in group["categories"])
        sitemap_urls.append((group_public_url(group["slug"]), category_lastmod(group["slug"], latest_section)))
    if builtin_entries:
        # Stdlib entries span sections. Match their primary links, including removed entries.
        builtin_date = git_last_change_date(repo_root, "-G", r"^ *- \[[^]]+\]\(https?://docs\.python\.org/", "--", "README.md")
        sitemap_urls.append((BUILTIN_PUBLIC_URL, category_lastmod(BUILTIN_SLUG, builtin_date)))
    for cat_slug, sub_slug, sub_name in sorted(subcat_meta.values()):
        # The parent heading sets the breadcrumb and URL. Its guide and sibling lists aren't on this page.
        parent = cat_by_slug[cat_slug]
        heading = parent["lines"][0]
        entries_date = readme_last_change(repo_root, (heading, heading + 1), parent["subcategory_lines"][sub_name])
        sitemap_urls.append((subcategory_public_url(cat_slug, sub_slug), category_lastmod(f"{cat_slug}/{sub_slug}", entries_date)))
    sitemap_urls.append((SPONSORSHIP_PUBLIC_URL, git_last_change_date(repo_root, "--", "SPONSORSHIP.md") or build_day))
    write_sitemap_xml(site_dir / "sitemap.xml", sitemap_urls)
    (site_dir / "llms.txt").write_text(llms_txt, encoding="utf-8")

    print(f"Built site with {len(parsed_groups)} groups, {len(categories)} categories")
    print(f"Total entries: {total_entries}")
    print(f"Output: {site_dir}")


if __name__ == "__main__":
    build(Path(__file__).parent.parent)
