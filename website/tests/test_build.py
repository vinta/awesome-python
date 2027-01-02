"""Tests for the build module."""

import json
import os
import re
import shutil
import subprocess
import textwrap
import xml.etree.ElementTree as ET
from datetime import UTC, date, datetime
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from build import (
    TemplateEntry,
    annotate_entries_with_stats,
    build,
    category_meta_title,
    detect_source_type,
    extract_categories_body,
    extract_entries,
    extract_github_repo,
    load_category_intro,
    load_downloads,
    load_pypi_badges,
    load_stars,
    sort_entries,
)
from readme_parser import parse_readme, slugify


class HeadMetadataParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.title_count = 0
        self.title = ""
        self.meta_by_name = {}
        self.meta_by_property = {}
        self.links_by_rel = {}
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "title":
            self.title_count += 1
            self._in_title = True
        elif tag == "meta":
            if "name" in attrs:
                self.meta_by_name[attrs["name"]] = attrs.get("content", "")
            if "property" in attrs:
                self.meta_by_property[attrs["property"]] = attrs.get("content", "")
        elif tag == "link" and attrs.get("rel"):
            for rel in attrs["rel"].split():
                self.links_by_rel[rel] = attrs.get("href", "")

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data


def project_row_names(html: str) -> list[str]:
    tbody = html.split("<tbody>", 1)[1].split("</tbody>", 1)[0]
    return re.findall(r'<td class="col-name">\s*<a\b[^>]*>\s*([^<]+?)\s*</a\s*>', tbody)


def json_ld_graph(html: str) -> dict[str, dict]:
    payload = html.partition('<script type="application/ld+json">')[2].partition("</script>")[0]
    data = json.loads(payload)
    assert data["@context"] == "https://schema.org"
    return {node["@type"]: node for node in data["@graph"]}


class TestSlugify:
    def test_simple(self):
        assert slugify("Admin Panels") == "admin-panels"

    def test_uppercase_acronym(self):
        assert slugify("RESTful API") == "restful-api"

    def test_hyphenated_input(self):
        assert slugify("Command-line Tools") == "command-line-tools"

    def test_extra_spaces(self):
        assert slugify("  Date  and  Time  ") == "date-and-time"


class TestBuild:
    @pytest.fixture(autouse=True)
    def _make_build_inputs(self, tmp_path):
        (tmp_path / "SPONSORSHIP.md").write_text("# Sponsorship\n", encoding="utf-8")
        website = tmp_path / "website"
        shutil.copytree(Path(__file__).parents[1] / "templates", website / "templates")
        (website / "static").mkdir()
        (website / "static" / "main.js").touch()
        (website / "static" / "style.css").touch()

    def _build(self, tmp_path, readme):
        """Build the site from a README and return its output directory."""
        (tmp_path / "README.md").write_text(readme, encoding="utf-8")
        build(tmp_path)
        return tmp_path / "website" / "output"

    def test_build_creates_homepage_and_category_pages(self, tmp_path):
        readme = textwrap.dedent("""\
            # Awesome Python

            Intro.

            ## Projects

            **Tools**

            ### Widgets

            _Widget libraries. Also see [awesome-widgets](https://example.com/widgets)._

            - [w1](https://example.com) - A widget.

            ### Gadgets

            _Gadget tools._

            - [g1](https://example.com) - A gadget.

            ## Resources

            Info.

            ### Newsletters

            - [NL](https://example.com)

            ## Contributing

            Help!
        """)
        site = self._build(tmp_path, readme)
        assert (site / "index.html").exists()
        assert (site / "categories" / "widgets" / "index.html").exists()
        assert (site / "categories" / "gadgets" / "index.html").exists()

    def test_build_creates_root_discovery_files(self, tmp_path):
        readme = textwrap.dedent("""\
            # Awesome Python

            Intro.

            ## Projects

            **Tools**

            ### Widgets

            - Sync

                - [w1](https://example.com) - A widget.

            ## Contributing

            Help!
        """)
        (tmp_path / "README.md").write_text(readme, encoding="utf-8")
        start_date = datetime.now(UTC).date()
        build(tmp_path)
        end_date = datetime.now(UTC).date()

        site = tmp_path / "website" / "output"
        robots = (site / "robots.txt").read_text(encoding="utf-8")
        assert robots == ("User-agent: *\nContent-Signal: search=yes, ai-input=yes, ai-train=yes\nAllow: /\n\nSitemap: https://awesome-python.com/sitemap.xml\n")

        sitemap = ET.parse(site / "sitemap.xml")
        root = sitemap.getroot()
        ns = {"sitemap": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        locs = [loc.text or "" for loc in root.findall("sitemap:url/sitemap:loc", ns)]
        lastmods = [lastmod.text or "" for lastmod in root.findall("sitemap:url/sitemap:lastmod", ns)]

        assert root.tag == "{http://www.sitemaps.org/schemas/sitemap/0.9}urlset"
        assert locs == [
            "https://awesome-python.com/",
            "https://awesome-python.com/categories/widgets/",
            "https://awesome-python.com/categories/tools/",
            "https://awesome-python.com/categories/widgets/sync/",
            "https://awesome-python.com/sponsorship/",
        ]
        assert len(lastmods) == len(locs)
        # Outside a git repository every page falls back to the build date
        assert all(start_date <= date.fromisoformat(lastmod) <= end_date for lastmod in lastmods)

    def test_sitemap_lastmod_follows_git_history_of_each_page(self, tmp_path, monkeypatch):
        # Inside a git hook or `git rebase --exec`, inherited GIT_DIR points every git call below at the real repo
        for key in [k for k in os.environ if k.startswith("GIT_")]:
            monkeypatch.delenv(key)
        readme = textwrap.dedent("""\
            # Awesome Python

            Intro.

            ## Projects

            **Tools**

            ### Widgets

            - Sync

                - [w1](https://example.com/w1) - A widget.

            - Async

                - [w2](https://example.com/w2) - Another widget.

            - Batch

                - [w3](https://example.com/w3) - A batch widget.

            ### Gadgets

            - [g1](https://docs.python.org/3/library/g1.html) - A gadget.

            ## Contributing

            Help!
        """)
        (tmp_path / "README.md").write_text(readme, encoding="utf-8")

        def commit(day, message):
            env = {**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_AUTHOR_DATE": f"{day}T12:00:00Z", "GIT_COMMITTER_DATE": f"{day}T12:00:00Z"}
            subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True)
            subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", message], cwd=tmp_path, env=env, check=True)

        subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
        commit("2024-01-01", "initial")
        readme = readme.replace("### Widgets", "### New Widgets").replace("A gadget.", "A better gadget.")
        (tmp_path / "README.md").write_text(readme, encoding="utf-8")
        commit("2024-02-01", "rename widgets and edit gadgets")
        intros_dir = tmp_path / "website" / "data" / "category_intros"
        intros_dir.mkdir(parents=True)
        (intros_dir / "built-in.md").write_text("No installation required.\n", encoding="utf-8")
        commit("2024-02-10", "add stdlib intro")
        (tmp_path / "README.md").write_text(readme.replace("A widget.", "See [the docs](https://docs.python.org/3/)."), encoding="utf-8")
        commit("2024-02-15", "link to Python docs in a third-party widget description")
        (intros_dir / "new-widgets.md").write_text("Use w1.\n", encoding="utf-8")
        commit("2024-03-01", "add widgets intro")
        (intros_dir / "tools.md").write_text("Start with widgets.\n", encoding="utf-8")
        (intros_dir / "new-widgets").mkdir()
        (intros_dir / "new-widgets" / "async.md").write_text("Use w2.\n", encoding="utf-8")
        commit("2024-04-01", "add group and subcategory intros")
        build(tmp_path)

        sitemap = (tmp_path / "website" / "output" / "sitemap.xml").read_text(encoding="utf-8")
        lastmod_by_loc = dict(re.findall(r"<loc>https://awesome-python\.com(\S*?)</loc>\s*<lastmod>(\S+)</lastmod>", sitemap))
        assert lastmod_by_loc == {
            "/": "2024-02-15",
            "/categories/new-widgets/": "2024-03-01",
            "/categories/gadgets/": "2024-02-01",
            "/categories/tools/": "2024-04-01",
            "/categories/built-in/": "2024-02-10",
            "/categories/new-widgets/sync/": "2024-02-15",
            "/categories/new-widgets/async/": "2024-04-01",
            "/categories/new-widgets/batch/": "2024-02-01",
            "/sponsorship/": "2024-01-01",
        }

    def test_sitemap_lastmod_follows_changes_through_merges(self, tmp_path, monkeypatch):
        for key in [k for k in os.environ if k.startswith("GIT_")]:
            monkeypatch.delenv(key)

        def git(day, *args):
            env = {**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_AUTHOR_DATE": f"{day}T12:00:00Z", "GIT_COMMITTER_DATE": f"{day}T12:00:00Z"}
            subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=tmp_path, env=env, check=True)

        def edit(day, old, new):
            readme = (tmp_path / "README.md").read_text(encoding="utf-8")
            (tmp_path / "README.md").write_text(readme.replace(old, new), encoding="utf-8")
            git(day, "commit", "-qam", new)

        sections = "".join(f"### {name}\n\n- [{name}](https://example.com/{name}) - A tool.\n\n" for name in ("Alpha", "Beta", "Gamma", "Delta"))
        (tmp_path / "README.md").write_text(f"# T\n\n## Projects\n\n**Tools**\n\n{sections}## Contributing\n\nHelp!\n", encoding="utf-8")
        git("2024-01-01", "init", "-q", "-b", "main")
        git("2024-01-01", "add", "-A")
        git("2024-01-01", "commit", "-qm", "initial")
        git("2024-01-01", "switch", "-qc", "topic")
        edit("2024-02-01", "[Gamma](https://example.com/Gamma) - A tool.", "[Gamma](https://example.com/Gamma) - A branch tool.")
        same_edit = ("[Beta](https://example.com/Beta) - A tool.", "[Beta](https://example.com/Beta) - The same edit on both sides.")
        edit("2024-02-10", *same_edit)
        git("2024-02-10", "switch", "-q", "main")
        # The added lines move every later section, but only on this side of the merge
        edit("2024-03-01", "### Alpha\n", "### Alpha\n\nTools that start\nwith the letter\nA.\n")
        edit("2024-03-10", *same_edit)
        git("2024-04-01", "merge", "-q", "--no-ff", "--no-commit", "topic")
        edit("2024-04-01", "[Delta](https://example.com/Delta) - A tool.", "[Delta](https://example.com/Delta) - A merge-only edit.")
        build(tmp_path)

        sitemap = (tmp_path / "website" / "output" / "sitemap.xml").read_text(encoding="utf-8")
        lastmod_by_slug = dict(re.findall(r"/categories/(\w+)/</loc>\s*<lastmod>(\S+)</lastmod>", sitemap))
        assert lastmod_by_slug == {"alpha": "2024-03-01", "beta": "2024-03-10", "gamma": "2024-02-01", "delta": "2024-04-01", "tools": "2024-04-01"}

    def test_build_creates_category_pages_with_metadata_and_links(self, tmp_path):
        readme = textwrap.dedent("""\
            # Awesome Python

            Intro.

            ## Projects

            **Tools**

            ## Widgets

            _Widget libraries. Also see [awesome-widgets](https://example.com/widgets)._

            - [w1](https://example.com/w1) - A widget.
            - [w2](https://github.com/owner/w2) - A starred widget.

            ## Gadgets

            _Gadget tools._

            - [g1](https://example.com/g1) - A gadget.

            # Contributing

            Help!
        """)
        (tmp_path / "README.md").write_text(readme, encoding="utf-8")

        data_dir = tmp_path / "website" / "data"
        data_dir.mkdir(parents=True)
        stars = {
            "owner/w2": {
                "stars": 42,
                "owner": "owner",
                "last_commit_at": "2026-01-01T00:00:00+00:00",
            },
        }
        (data_dir / "github_stars.json").write_text(json.dumps(stars), encoding="utf-8")

        build(tmp_path)

        site = tmp_path / "website" / "output"
        index_html = (site / "index.html").read_text(encoding="utf-8")
        category_html = (site / "categories" / "widgets" / "index.html").read_text(encoding="utf-8")
        parser = HeadMetadataParser()
        parser.feed(category_html)

        assert 'href="/categories/widgets/"' in index_html
        assert parser.title.strip() == "Python Widgets Libraries - Awesome Python"
        assert parser.meta_by_name["description"] == "Widget libraries. Also see awesome-widgets. Explore 2 curated Python projects in Widgets."
        assert parser.links_by_rel["canonical"] == "https://awesome-python.com/categories/widgets/"
        assert parser.meta_by_property["og:url"] == "https://awesome-python.com/categories/widgets/"
        assert '<link rel="alternate" type="text/plain" href="/llms.txt" title="LLMs text entry point" />' not in category_html
        assert '<a href="/sponsorship/" class="hero-topbar-link hero-topbar-link-strong">Sponsorship</a>' in category_html
        assert "<h1>Widgets</h1>" in category_html
        assert 'Widget libraries. Also see <a href="https://example.com/widgets" target="_blank" rel="noopener">awesome-widgets</a>.' in category_html
        project_links = re.findall(r'<a\s+class="project-link"\s+href="([^"]+)"', category_html)
        assert project_links == ["https://example.com/w1"] * 2 + ["https://github.com/owner/w2"] * 2
        assert "A widget." in category_html
        assert '<table class="table" data-default-sort="editorial">' in category_html
        assert "42" in category_html
        assert "2026-01-01T00:00:00+00:00" in category_html

        for html in (index_html, category_html):
            assert '<div class="results-intro section-shell" data-nosnippet>' in html
            assert '<section class="final-cta" data-nosnippet>' in html

    def test_build_links_description_anchors_to_category_pages(self, tmp_path):
        readme = textwrap.dedent("""\
            # Awesome Python

            Intro.

            ## Projects

            **Tools**

            ## Audio & Video

            _Media tools._

            - [a1](https://example.com/a1) - A media tool.

            ## Widgets

            _Widget libraries. Also see [Audio & Video](#audio--video) and [Gadgets](#gadgets)._

            - [w1](https://example.com/w1) - A widget.

            # Contributing

            Help!
        """)
        site = self._build(tmp_path, readme)

        category_html = (site / "categories" / "widgets" / "index.html").read_text(encoding="utf-8")
        assert 'Also see <a href="/categories/audio-video/">Audio &amp; Video</a>' in category_html
        assert '<a href="#gadgets" target="_blank" rel="noopener">Gadgets</a>' in category_html

    def test_category_with_intro_keeps_links_to_related_categories(self, tmp_path):
        readme = textwrap.dedent("""\
            # Awesome Python

            Intro.

            ## Projects

            **Tools**

            ## Audio & Video

            _Media tools._

            - [a1](https://example.com/a1) - A media tool.

            ## Widgets

            _Widget libraries. Also see [Audio & Video](#audio--video) and [awesome-widgets](https://example.com/widgets)._

            - [w1](https://example.com/w1) - A widget.

            # Contributing

            Help!
        """)
        (tmp_path / "README.md").write_text(readme, encoding="utf-8")
        intros = tmp_path / "website" / "data" / "category_intros"
        intros.mkdir(parents=True)
        (intros / "widgets.md").write_text("Pick w1 for widgets.\n", encoding="utf-8")
        (intros / "audio-video.md").write_text("Pick a1 for media.\n", encoding="utf-8")

        build(tmp_path)

        categories = tmp_path / "website" / "output" / "categories"
        widgets_html = (categories / "widgets" / "index.html").read_text(encoding="utf-8")
        assert '<p>Also see: <a href="/categories/audio-video/">Audio &amp; Video</a></p>' in widgets_html
        assert widgets_html.index("Pick w1 for widgets.</p>") < widgets_html.index("<p>Also see: ")
        assert "Also see" not in (categories / "audio-video" / "index.html").read_text(encoding="utf-8")

    def test_build_creates_llms_text_alternate_without_sponsors(self, tmp_path):
        readme = textwrap.dedent("""\
            # Awesome Python

            Intro.

            ## **Sponsors**

            - [Sponsor](https://sponsor.example.com) - Sponsored tool.

            > Become a sponsor: [Sponsor us](SPONSORSHIP.md).

            ## Categories

            **Tools**

            - [Widgets](#widgets)

            ## Projects

            **Tools**

            ### Widgets

            - [w1](https://example.com) - A widget & its <parts>.
            - [w2](https://github.com/owner/w2) - A starred widget.

            ## Contributing

            Help!
        """)
        (tmp_path / "README.md").write_text(readme, encoding="utf-8")

        data_dir = tmp_path / "website" / "data"
        data_dir.mkdir(parents=True)
        stars = {
            "owner/w2": {"stars": 42, "owner": "owner"},
        }
        (data_dir / "github_stars.json").write_text(json.dumps(stars), encoding="utf-8")
        (data_dir / "pypi_downloads.tsv").write_text(
            "name\tpackage\tdownloads\tfetched_at\nw1\tw1\t777\t2026-08-16\n",
            encoding="utf-8",
        )

        build(tmp_path)

        site = tmp_path / "website" / "output"
        index_html = (site / "index.html").read_text(encoding="utf-8")
        llms_txt = (site / "llms.txt").read_text(encoding="utf-8")

        assert '<link rel="alternate" type="text/plain" href="/llms.txt" title="LLMs text entry point" />' in index_html

        assert llms_txt.startswith("# Awesome Python\n\nIntro.\n")
        assert "2 projects across 1 category, updated on " in llms_txt
        assert "Scan the category index" in llms_txt
        assert "Homepage: https://awesome-python.com/" in llms_txt
        assert "Markdown homepage" not in llms_txt
        assert "https://awesome-python.com/index.md" not in llms_txt
        assert "GitHub repository: https://github.com/vinta/awesome-python" in llms_txt
        assert "Contributing guide: https://github.com/vinta/awesome-python/blob/master/CONTRIBUTING.md" in llms_txt
        assert "Sponsorship: https://awesome-python.com/sponsorship/" in llms_txt
        assert "sponsor.example.com" not in llms_txt
        assert "Become a sponsor" not in llms_txt
        assert "Sitemap: https://awesome-python.com/sitemap.xml" in llms_txt
        assert "## Categories" in llms_txt
        assert "**Tools**" in llms_txt
        assert "- [Widgets](https://awesome-python.com/categories/widgets/)" in llms_txt
        assert "- [Widgets](#widgets)" not in llms_txt
        assert "### Widgets" in llms_txt
        assert "- [w1](https://example.com) - A widget & its <parts>. (PyPI downloads/month: 777)" in llms_txt
        assert "- [w2](https://github.com/owner/w2) - A starred widget. (GitHub stars: 42)" in llms_txt
        assert "# Contributing" not in llms_txt

    def test_llms_links_each_use_case_under_its_own_category(self, tmp_path):
        readme = textwrap.dedent("""\
            # Awesome Python

            ## Categories

            - [Database Drivers](#database-drivers)
            - [ORM](#orm)

            ## Projects

            ### Database Drivers

            - NoSQL Databases - [More](https://example.com/more)
              - [driver](https://example.com/driver) - A driver.

            ### ORM

            - NoSQL Databases
              - [mapper](https://example.com/mapper) - A mapper.
        """)
        site = self._build(tmp_path, readme)

        text = (site / "llms.txt").read_text(encoding="utf-8")
        assert "- [NoSQL Databases](https://awesome-python.com/categories/database-drivers/nosql-databases/) - [More](https://example.com/more)\n  - [driver]" in text
        assert "- [NoSQL Databases](https://awesome-python.com/categories/orm/nosql-databases/)\n  - [mapper]" in text

    def test_homepage_sponsor_link_tags_website_clicks(self, tmp_path):
        readme = textwrap.dedent("""\
            # Awesome Python

            Intro.

            ## **Sponsors**

            - [Sponsor](https://sponsor.example.com/?ref=x&utm_source=awesome-python&utm_content=readme) - Sponsored tool.

            ## Projects

            **Tools**

            ## Widgets

            - [w1](https://example.com) - A widget.

            # Contributing

            Help!
        """)
        site = self._build(tmp_path, readme)

        index_html = (site / "index.html").read_text(encoding="utf-8")
        assert 'href="https://sponsor.example.com/?ref=x&amp;utm_source=awesome-python&amp;utm_content=website"' in index_html
        assert "utm_content=readme" not in index_html

    def test_category_page_shows_sponsor_band(self, tmp_path):
        readme = textwrap.dedent("""\
            # Awesome Python

            Intro.

            ## **Sponsors**

            - [Sponsor](https://sponsor.example.com) - Sponsored tool.

            ## Projects

            **Tools**

            ## Widgets

            - [w1](https://example.com) - A widget.

            # Contributing

            Help!
        """)
        site = self._build(tmp_path, readme)

        category_html = (site / "categories" / "widgets" / "index.html").read_text(encoding="utf-8")
        assert 'href="https://sponsor.example.com"' in category_html
        assert '<span class="sponsor-name">Sponsor</span>' in category_html

    def test_build_cleans_stale_output(self, tmp_path):
        readme = textwrap.dedent("""\
            # T

            ## Projects

            ## Only

            - [x](https://x.com) - X.

            # Contributing

            Done.
        """)
        (tmp_path / "README.md").write_text(readme, encoding="utf-8")

        stale = tmp_path / "website" / "output" / "categories" / "stale"
        stale.mkdir(parents=True)
        (stale / "index.html").write_text("old", encoding="utf-8")

        build(tmp_path)

        assert not (tmp_path / "website" / "output" / "categories" / "stale").exists()

    def test_build_with_stars_sorts_by_stars(self, tmp_path):
        readme = textwrap.dedent("""\
            # T

            ## Projects

            ## Stuff

            - [alpha](https://github.com/org/low) - Low.
            - [charlie](https://github.com/org/high) - High.
            - [bravo](https://example.com/none) - None.

            # Contributing

            Done.
        """)
        (tmp_path / "README.md").write_text(readme, encoding="utf-8")

        data_dir = tmp_path / "website" / "data"
        data_dir.mkdir(parents=True)
        stars = {
            "org/high": {"stars": 5000, "owner": "org"},
            "org/low": {"stars": 100, "owner": "org"},
        }
        (data_dir / "github_stars.json").write_text(json.dumps(stars), encoding="utf-8")

        build(tmp_path)

        html = (tmp_path / "website" / "output" / "index.html").read_text(encoding="utf-8")
        assert project_row_names(html) == ["charlie", "alpha", "bravo"]
        assert "5,000" in html
        assert "100" in html

    def test_build_with_downloads_renders_column(self, tmp_path, monkeypatch):
        readme = textwrap.dedent("""\
            # T

            ## Projects

            ## Stuff

            - [no-pypi](https://example.com/none) - Listed with no PyPI package.
            - [requests](https://github.com/psf/requests) - Missing from the restored cache.
            - [unmeasured](https://example.com/unmeasured) - No downloads found in the measurement window.
            - [asyncio](https://docs.python.org/3/library/asyncio.html) - Stdlib.
            - [my-lib.thing](https://github.com/org/mylib) - (part of My-Lib) A bundled feature.
            - [My-Lib](https://github.com/org/mylib) - On PyPI.

            # Contributing

            Done.
        """)
        (tmp_path / "README.md").write_text(readme, encoding="utf-8")

        data_dir = tmp_path / "website" / "data"
        data_dir.mkdir(parents=True)
        # Keyed by normalized README display name, like fetch_pypi_downloads_via_clickpy.py writes it
        (data_dir / "pypi_downloads.tsv").write_text(
            "name\tpackage\tdownloads\tfetched_at\nasyncio\tasyncio\t26305454\t2026-08-16\nmy-lib\tmy-lib\t1234567\t2026-08-16\nunmeasured\tunmeasured\tNOT_FOUND\t2026-08-16\n",
            encoding="utf-8",
        )
        overrides_file = data_dir / "pypi_name_overrides.json"
        overrides_file.write_text(json.dumps({"no-pypi": {"package": None, "reason": "not published on PyPI"}}), encoding="utf-8")
        monkeypatch.setattr("build.OVERRIDES_FILE", overrides_file)

        build(tmp_path)

        html = (tmp_path / "website" / "output" / "index.html").read_text(encoding="utf-8")
        assert "1,234,567" in html
        # Stdlib entries never show PyPI counts: the asyncio row is the backport package
        assert "26,305,454" not in html
        # Default sort: entries with download counts come first
        assert project_row_names(html)[0] == "My-Lib"
        # Each no-download entry gets the badge matching why it has no count
        assert html.count('<span class="source-badge">Stdlib</span>') == 1
        assert html.count('<span class="source-badge">Bundled</span>') == 1
        assert html.count('<span class="source-badge">Not on PyPI</span>') == 1
        assert html.count('<span class="source-badge">No data</span>') == 2

    def test_build_fails_when_group_and_category_slug_collide(self, tmp_path):
        readme = textwrap.dedent("""\
            # T

            ## Projects

            **Widgets**

            ## Widgets

            - [w1](https://example.com) - W.

            # Contributing

            Done.
        """)
        (tmp_path / "README.md").write_text(readme, encoding="utf-8")
        with pytest.raises(ValueError, match="slug collision"):
            build(tmp_path)

    def test_stylesheet_and_script_urls_change_independently(self, tmp_path):
        (tmp_path / "README.md").write_text(self._REDIRECT_README, encoding="utf-8")
        website = tmp_path / "website"

        def asset_urls(css, js):
            (website / "static" / "style.css").write_text(css, encoding="utf-8")
            (website / "static" / "main.js").write_text(js, encoding="utf-8")
            build(tmp_path)
            html = (website / "output" / "index.html").read_text(encoding="utf-8")
            stylesheet = re.search(r'href="(/static/style\.css[^"]*)"', html)
            script = re.search(r'src="(/static/main\.js[^"]*)"', html)
            assert stylesheet and script
            return stylesheet.group(1), script.group(1)

        css, js = asset_urls("body { margin: 1px; }", "const version = 1;")
        new_css, same_js = asset_urls("body { margin: 2px; }", "const version = 1;")
        assert new_css != css
        assert same_js == js
        same_css, new_js = asset_urls("body { margin: 2px; }", "const version = 2;")
        assert same_css == new_css
        assert new_js != js
        assert asset_urls("body { margin: 1px; }", "const version = 1;") == (css, js)

    def test_index_contains_aligned_homepage_metadata(self, tmp_path):
        readme = (Path(__file__).parents[2] / "README.md").read_text(encoding="utf-8")
        site = self._build(tmp_path, readme)

        parsed_groups = parse_readme(readme)
        categories = [cat for group in parsed_groups for cat in group["categories"]]
        entries = extract_entries(parsed_groups)
        html = (site / "index.html").read_text(encoding="utf-8")
        parser = HeadMetadataParser()
        parser.feed(html)

        expected_title = "Awesome Python - Curated Libraries, Frameworks, and Tools"
        expected_description = f"An opinionated guide to the best Python frameworks, libraries, and tools. Explore {len(entries)} curated projects across {len(categories)} categories, from AI and agents to data science and web development."
        expected_url = "https://awesome-python.com/"
        expected_image = "https://awesome-python.com/static/og-image.png"

        assert parser.title_count == 1
        assert parser.title.strip() == expected_title
        assert parser.meta_by_name["description"] == expected_description
        assert parser.links_by_rel["canonical"] == expected_url
        assert parser.meta_by_property["og:type"] == "website"
        assert parser.meta_by_property["og:title"] == expected_title
        assert parser.meta_by_property["og:description"] == expected_description
        assert parser.meta_by_property["og:image"] == expected_image
        assert parser.meta_by_property["og:url"] == expected_url
        assert parser.meta_by_name["twitter:card"] == "summary_large_image"
        assert parser.meta_by_name["twitter:title"] == expected_title
        assert parser.meta_by_name["twitter:description"] == expected_description
        assert parser.meta_by_name["twitter:image"] == expected_image
        assert '<a href="/sponsorship/" class="hero-topbar-link hero-topbar-link-strong">Sponsorship</a>' in html
        assert 'id="hero-category-heading">Browse by category</h2>' in html
        assert 'class="hero-category-link" href="/categories/ai-and-agents/"' in html

    def test_every_how_to_choose_situation_links_to_an_entry(self, tmp_path):
        repo_root = Path(__file__).parents[2]
        shutil.copytree(repo_root / "website" / "data" / "category_intros", tmp_path / "website" / "data" / "category_intros")
        site = self._build(tmp_path, (repo_root / "README.md").read_text(encoding="utf-8"))

        situations = []
        for page in sorted((site / "categories").rglob("index.html")):
            _, _, rest = page.read_text(encoding="utf-8").partition("<p>How to choose:</p>\n<ul>")
            for item in re.findall(r"<li>(.*?)</li>", rest.partition("</ul>")[0]):
                situations += [(page.parent.name, situation) for situation in re.split(r"; (?=[^;]*: )", unescape(item))]

        assert situations
        unlinked = [f"{page}: {situation}" for page, situation in situations if 'href="#entry-' not in situation]
        assert unlinked == [], "Picks that link to no entry (the name may need an alias in PICK_ALIASES):\n" + "\n".join(unlinked)

    def test_index_contains_homepage_json_ld(self, tmp_path):
        readme = (Path(__file__).parents[2] / "README.md").read_text(encoding="utf-8")
        site = self._build(tmp_path, readme)

        parsed_groups = parse_readme(readme)
        categories = [cat for group in parsed_groups for cat in group["categories"]]
        entries = extract_entries(parsed_groups)
        html = (site / "index.html").read_text(encoding="utf-8")

        graph = json_ld_graph(html)
        assert set(graph) == {"WebSite", "CollectionPage"}
        assert graph["WebSite"]["url"] == "https://awesome-python.com/"
        assert graph["WebSite"]["name"] == "Awesome Python"
        assert graph["WebSite"]["@id"] == "https://awesome-python.com/#website"

        collection = graph["CollectionPage"]
        assert collection["@id"] == "https://awesome-python.com/"
        assert collection["url"] == "https://awesome-python.com/"
        assert collection["isPartOf"] == {"@type": "WebSite", "@id": graph["WebSite"]["@id"]}
        expected_description = f"An opinionated guide to the best Python frameworks, libraries, and tools. Explore {len(entries)} curated projects across {len(categories)} categories, from AI and agents to data science and web development."
        assert collection["description"] == expected_description

        item_list = collection["mainEntity"]
        assert item_list["@type"] == "ItemList"
        assert item_list["numberOfItems"] == len(entries)
        assert len(item_list["itemListElement"]) == len(entries)

        positions = [item["position"] for item in item_list["itemListElement"]]
        assert positions == list(range(1, len(entries) + 1))
        assert all(item["@type"] == "ListItem" for item in item_list["itemListElement"])
        assert all(item["url"].startswith(("http://", "https://")) for item in item_list["itemListElement"])

        rendered_names = {item["name"] for item in item_list["itemListElement"]}
        rendered_urls = {item["url"] for item in item_list["itemListElement"]}
        assert rendered_names == {e["name"] for e in entries}
        assert rendered_urls == {e["url"] for e in entries}

    def test_category_page_contains_json_ld(self, tmp_path):
        readme = textwrap.dedent("""\
            # Awesome Python

            Intro.

            ## Projects

            **Tools**

            ## Widgets

            _Widget libraries._

            - [w1](https://example.com/w1) - A widget.
            - [w2](https://github.com/owner/w2) - A starred widget.

            # Contributing

            Help!
        """)
        site = self._build(tmp_path, readme)

        category_html = (site / "categories" / "widgets" / "index.html").read_text(encoding="utf-8")
        graph = json_ld_graph(category_html)
        assert set(graph) == {"WebSite", "CollectionPage", "BreadcrumbList"}
        assert graph["WebSite"]["@id"] == "https://awesome-python.com/#website"
        collection = graph["CollectionPage"]
        assert collection["name"] == "Python Widgets Libraries"
        assert collection["@id"] == "https://awesome-python.com/categories/widgets/"
        assert collection["url"] == "https://awesome-python.com/categories/widgets/"
        assert collection["description"] == "Widget libraries. Explore 2 curated Python projects in Widgets."
        assert collection["isPartOf"] == {"@type": "WebSite", "@id": "https://awesome-python.com/#website"}

        item_list = collection["mainEntity"]
        assert item_list["@type"] == "ItemList"
        assert item_list["numberOfItems"] == 2
        names = {item["name"] for item in item_list["itemListElement"]}
        urls = {item["url"] for item in item_list["itemListElement"]}
        assert names == {"w1", "w2"}
        assert urls == {"https://example.com/w1", "https://github.com/owner/w2"}
        positions = sorted(item["position"] for item in item_list["itemListElement"])
        assert positions == [1, 2]

        breadcrumbs = graph["BreadcrumbList"]["itemListElement"]
        assert breadcrumbs == [
            {"@type": "ListItem", "position": 1, "name": "Awesome Python", "item": "https://awesome-python.com/"},
            {"@type": "ListItem", "position": 2, "name": "Widgets", "item": "https://awesome-python.com/categories/widgets/"},
        ]

    def test_category_json_ld_follows_page_order(self, tmp_path):
        readme = textwrap.dedent("""\
            # Awesome Python

            Intro.

            ## Projects

            **Tools**

            ## Widgets

            _Widget libraries._

            - [zeta](https://example.com/zeta) - Listed first.
            - [alpha](https://example.com/alpha) - Listed second.

            # Contributing

            Help!
        """)
        site = self._build(tmp_path, readme)

        category_html = (site / "categories" / "widgets" / "index.html").read_text(encoding="utf-8")
        collection = json_ld_graph(category_html)["CollectionPage"]
        items = collection["mainEntity"]["itemListElement"]
        assert [(item["position"], item["name"]) for item in items] == [(1, "zeta"), (2, "alpha")]

    def test_group_page_falls_back_to_default_description_in_json_ld(self, tmp_path):
        readme = textwrap.dedent("""\
            # T

            ## Projects

            **AI & ML**

            ## Deep Learning

            - [dl1](https://example.com/dl1) - DL.

            # Contributing

            Done.
        """)
        site = self._build(tmp_path, readme)

        group_html = (site / "categories" / "ai-ml" / "index.html").read_text(encoding="utf-8")
        graph = json_ld_graph(group_html)
        collection = graph["CollectionPage"]
        assert collection["name"] == "Python AI & ML Libraries"
        assert collection["@id"] == "https://awesome-python.com/categories/ai-ml/"
        assert collection["url"] == "https://awesome-python.com/categories/ai-ml/"
        assert collection["description"] == "Explore 1 curated Python project in AI & ML. Part of the Awesome Python list."

    def test_category_title_skips_libraries_after_plural_noun(self, tmp_path):
        readme = textwrap.dedent("""\
            # T

            ## Projects

            **Web Development**

            ## Web Frameworks

            - [wf1](https://example.com/wf1) - WF.

            ## Web APIs

            - [api1](https://example.com/api1) - API.

            # Contributing

            Done.
        """)
        site = self._build(tmp_path, readme)

        categories_dir = site / "categories"
        frameworks_html = (categories_dir / "web-frameworks" / "index.html").read_text(encoding="utf-8")
        apis_html = (categories_dir / "web-apis" / "index.html").read_text(encoding="utf-8")
        parser = HeadMetadataParser()
        parser.feed(frameworks_html)
        graph = json_ld_graph(frameworks_html)

        assert parser.title.strip() == "Python Web Frameworks - Awesome Python"
        assert parser.meta_by_property["og:title"] == "Python Web Frameworks - Awesome Python"
        assert graph["CollectionPage"]["name"] == "Python Web Frameworks"
        assert "<title>Python Web APIs - Awesome Python</title>" in apis_html

    def test_category_title_keeps_the_subject_before_the_brand(self):
        assert category_meta_title("Natural Language Processing") == "Python Natural Language Processing Libraries"
        assert category_meta_title("Chinese", "Natural Language Processing") == "Python Natural Language Processing Libraries: Chinese"

    def test_ai_title_mentions_libraries_only_on_the_landing_page(self):
        assert category_meta_title("AI and Agents") == "Python Libraries for AI and Agents - Awesome Python"
        assert category_meta_title("Agent Skills", "AI and Agents") == "Python AI and Agents: Agent Skills - Awesome Python"

    def test_subcategory_titles_avoid_redundant_words(self):
        assert category_meta_title("TUI Frameworks", "CLI Development") == "Python TUI Frameworks - Awesome Python"
        assert category_meta_title("Frameworks", "Testing") == "Python Testing Frameworks - Awesome Python"
        assert category_meta_title("Design Patterns", "Algorithms and Design Patterns") == "Python Design Patterns - Awesome Python"
        assert category_meta_title("Class Boilerplate", "Built-in Classes Enhancement") == "Python Built-in Class Extensions: Class Boilerplate"

    def test_category_title_does_not_repeat_leading_python(self):
        assert category_meta_title("Python Language") == "Python Language Libraries - Awesome Python"

    def test_build_creates_subcategory_pages(self, tmp_path):
        readme = textwrap.dedent("""\
            # T

            ## Projects

            **Web**

            ## Web Frameworks

            - Synchronous

                - [django](https://example.com/django) - Sync framework.

            - Asynchronous

                - [fastapi](https://example.com/fastapi) - Async framework.

            # Contributing

            Done.
        """)
        site = self._build(tmp_path, readme)
        sync = (site / "categories" / "web-frameworks" / "synchronous" / "index.html").read_text(encoding="utf-8")
        async_ = (site / "categories" / "web-frameworks" / "asynchronous" / "index.html").read_text(encoding="utf-8")

        assert "django" in sync
        assert "fastapi" not in sync
        assert "fastapi" in async_
        assert "django" not in async_

    def test_subcategory_description_lists_picks_by_downloads(self, tmp_path):
        readme = textwrap.dedent("""\
            # T

            ## Projects

            **Web**

            ### Web Frameworks

            - Synchronous

                - [bottle](https://example.com/bottle) - Small.
                - [django](https://example.com/django) - Big.

            ## Contributing
        """)
        (tmp_path / "README.md").write_text(readme, encoding="utf-8")
        data = tmp_path / "website" / "data"
        data.mkdir()
        (data / "pypi_downloads.tsv").write_text("name\tpackage\tdownloads\tfetched_at\nbottle\tbottle\t10\t2026-01-01\ndjango\tdjango\t99\t2026-01-01\n", encoding="utf-8")
        build(tmp_path)

        page = (tmp_path / "website" / "output" / "categories" / "web-frameworks" / "synchronous" / "index.html").read_text(encoding="utf-8")
        parser = HeadMetadataParser()
        parser.feed(page)
        assert parser.meta_by_name["description"] == "The Synchronous picks in Awesome Python's Web Frameworks list: django and bottle."
        assert project_row_names(page) == ["bottle", "django"]

    def test_json_ld_cannot_close_its_script_tag(self, tmp_path):
        readme = textwrap.dedent("""\
            # T

            ## Projects

            **Web**

            ### Widgets

            _Tools for `</script>` tags._

            - [w1](https://example.com/w1) - A widget.

            ## Contributing
        """)
        site = self._build(tmp_path, readme)

        page = (site / "categories" / "widgets" / "index.html").read_text(encoding="utf-8")
        graph = json_ld_graph(page)
        assert graph["CollectionPage"]["description"].startswith("Tools for </script> tags.")

    def test_subcategory_page_shows_breadcrumb(self, tmp_path):
        readme = textwrap.dedent("""\
            # T

            ## Projects

            **Web**

            ## Web Frameworks

            - Synchronous

                - [django](https://example.com/django) - Sync.

            # Contributing

            Done.
        """)
        site = self._build(tmp_path, readme)
        sync = (site / "categories" / "web-frameworks" / "synchronous" / "index.html").read_text(encoding="utf-8")
        assert 'href="/categories/web-frameworks/"' in sync
        assert "Web Frameworks" in sync
        assert "<h1>Synchronous</h1>" in sync
        assert "category-breadcrumb" in sync

        parser = HeadMetadataParser()
        parser.feed(sync)
        assert parser.title.strip() == "Python Web Frameworks: Synchronous - Awesome Python"
        assert parser.meta_by_name["description"] == "The Synchronous picks in Awesome Python's Web Frameworks list: django."

        graph = json_ld_graph(sync)
        assert graph["CollectionPage"]["name"] == "Python Web Frameworks: Synchronous"
        assert graph["BreadcrumbList"]["itemListElement"] == [
            {"@type": "ListItem", "position": 1, "name": "Awesome Python", "item": "https://awesome-python.com/"},
            {
                "@type": "ListItem",
                "position": 2,
                "name": "Web Frameworks",
                "item": "https://awesome-python.com/categories/web-frameworks/",
            },
            {
                "@type": "ListItem",
                "position": 3,
                "name": "Synchronous",
                "item": "https://awesome-python.com/categories/web-frameworks/synchronous/",
            },
        ]

        parent = (site / "categories" / "web-frameworks" / "index.html").read_text(encoding="utf-8")
        assert "category-breadcrumb" not in parent

    @pytest.mark.parametrize(("stars", "proof"), [(12345, ["12k+ stars on GitHub"]), (None, [])])
    def test_sponsorship_page_shows_star_count_when_known(self, tmp_path, stars, proof):
        (tmp_path / "README.md").write_text("# T\n\n## Projects\n\n## Contributing\n", encoding="utf-8")
        if stars:
            data = tmp_path / "website" / "data"
            data.mkdir()
            (data / "github_stars.json").write_text(json.dumps({"vinta/awesome-python": {"stars": stars, "owner": "vinta"}}), encoding="utf-8")
        build(tmp_path)

        page = (tmp_path / "website" / "output" / "sponsorship" / "index.html").read_text(encoding="utf-8")
        assert re.findall(r'<span class="proof-stat">([^<]*)</span>', page) == proof

    def test_sponsorship_page_prefills_indie_inquiry(self, tmp_path):
        self._build(tmp_path, self._REDIRECT_README)

        html = (tmp_path / "website" / "output" / "sponsorship" / "index.html").read_text(encoding="utf-8")
        links = re.findall(r'href="(mailto:[^"]+)"\s+data-tier="indie"', html)
        (link,) = links
        email = urlsplit(unescape(link))
        assert email.path == "sponsorship@awesome-python.com"
        fields = parse_qs(email.query)
        assert "Indie Dev" in fields["subject"][0]
        body = fields["body"][0]
        for detail in ("$99", "$249", "Product URL", "Start date", "time zone", "one-person company"):
            assert detail in body

    def test_sponsorship_page_contains_json_ld(self, tmp_path):
        readme = textwrap.dedent("""\
            # T

            ## Projects

            **Tools**

            ## Widgets

            - [w1](https://example.com/w1) - A widget.

            # Contributing

            Done.
        """)
        site = self._build(tmp_path, readme)
        html = (site / "sponsorship" / "index.html").read_text(encoding="utf-8")
        parser = HeadMetadataParser()
        parser.feed(html)

        assert parser.title.strip() == "Sponsor Awesome Python"
        assert parser.meta_by_name["description"] == ("Sponsor Awesome Python from $99 a month. Reach Python developers in the GitHub README, on the homepage, and on every category page.")
        assert parser.links_by_rel["canonical"] == "https://awesome-python.com/sponsorship/"
        assert '<a href="/sponsorship/" class="hero-topbar-link hero-topbar-link-strong">Sponsorship</a>' in html

        graph = json_ld_graph(html)

        assert set(graph) == {"WebSite", "WebPage", "BreadcrumbList"}
        assert graph["WebPage"]["@id"] == "https://awesome-python.com/sponsorship/"
        assert graph["WebPage"]["url"] == "https://awesome-python.com/sponsorship/"
        assert graph["BreadcrumbList"]["itemListElement"] == [
            {"@type": "ListItem", "position": 1, "name": "Awesome Python", "item": "https://awesome-python.com/"},
            {"@type": "ListItem", "position": 2, "name": "Sponsorship", "item": "https://awesome-python.com/sponsorship/"},
        ]

    def test_build_writes_noindex_404_page_outside_sitemap(self, tmp_path):
        readme = textwrap.dedent("""\
            # T

            ## Projects

            **Tools**

            ## Widgets

            - [w1](https://example.com/w1) - A widget.

            # Contributing

            Done.
        """)
        site = self._build(tmp_path, readme)
        html = (site / "404.html").read_text(encoding="utf-8")
        parser = HeadMetadataParser()
        parser.feed(html)

        assert parser.title.strip() == "Page not found - Awesome Python"
        assert parser.meta_by_name["robots"] == "noindex"
        assert "<h1>Page not found</h1>" in html
        assert "404.html" not in (site / "sitemap.xml").read_text(encoding="utf-8")

    def test_build_creates_group_pages(self, tmp_path):
        readme = textwrap.dedent("""\
            # T

            ## Projects

            **AI & ML**

            ## Deep Learning

            - [dl1](https://example.com/dl1) - DL.

            ## Machine Learning

            - [ml1](https://example.com/ml1) - ML.

            **Web Development**

            ## Web Frameworks

            - [wf1](https://example.com/wf1) - WF.

            # Contributing

            Done.
        """)
        site = self._build(tmp_path, readme)
        ai_ml = (site / "categories" / "ai-ml" / "index.html").read_text(encoding="utf-8")
        web_dev = (site / "categories" / "web-development" / "index.html").read_text(encoding="utf-8")

        assert "dl1" in ai_ml
        assert "ml1" in ai_ml
        assert "wf1" not in ai_ml
        assert "wf1" in web_dev
        assert "dl1" not in web_dev

    def test_tags_link_to_pages_and_subcategory_anchors(self, tmp_path):
        readme = textwrap.dedent("""\
            # T

            ## Projects

            **AI & ML**

            ## Deep Learning

            - Vision

                - [v1](https://example.com/v1) - Vision lib.

            # Contributing

            Done.
        """)
        site = self._build(tmp_path, readme)
        index_html = (site / "index.html").read_text(encoding="utf-8")

        category_html = (site / "categories" / "deep-learning" / "index.html").read_text(encoding="utf-8")

        for html in (index_html, category_html):
            assert 'href="/categories/deep-learning/#vision"' in html
            assert 'href="/categories/ai-ml/"' in html
            assert "data-url=" not in html
        assert 'href="/categories/deep-learning/"' in index_html
        assert 'id="vision"' in category_html

    _REDIRECT_README = textwrap.dedent("""\
        # Awesome Python

        Intro.

        ## Projects

        **Tools**

        ### Widgets

        - [w1](https://example.com/w1) - A widget.

        ## Contributing

        Help!
    """)

    def _write_redirects(self, tmp_path, redirects):
        data_dir = tmp_path / "website" / "data"
        data_dir.mkdir(parents=True)
        (data_dir / "redirects.json").write_text(json.dumps(redirects), encoding="utf-8")

    def test_build_writes_redirect_stub_outside_sitemap(self, tmp_path):
        (tmp_path / "README.md").write_text(self._REDIRECT_README, encoding="utf-8")
        self._write_redirects(tmp_path, {"/categories/old-widgets/": "/categories/widgets/"})
        build(tmp_path)

        site = tmp_path / "website" / "output"
        stub = (site / "categories" / "old-widgets" / "index.html").read_text(encoding="utf-8")
        assert '<link rel="canonical" href="https://awesome-python.com/categories/widgets/">' in stub
        assert '<meta http-equiv="refresh" content="0; url=https://awesome-python.com/categories/widgets/">' in stub
        assert "noindex" not in stub
        assert "old-widgets" not in (site / "sitemap.xml").read_text(encoding="utf-8")

    def test_build_renders_category_intro_and_uses_lead_as_meta_description(self, tmp_path):
        (tmp_path / "README.md").write_text(self._REDIRECT_README, encoding="utf-8")
        intros_dir = tmp_path / "website" / "data" / "category_intros"
        intros_dir.mkdir(parents=True)
        (intros_dir / "widgets.md").write_text("Use `w1` for most apps.\n\nSee [the docs](https://example.com/docs).\n\nHow to choose:\n\n- Small apps: w1\n", encoding="utf-8")
        build(tmp_path)

        category_html = (tmp_path / "website" / "output" / "categories" / "widgets" / "index.html").read_text(encoding="utf-8")
        parser = HeadMetadataParser()
        parser.feed(category_html)
        assert parser.meta_by_name["description"] == "Use w1 for most apps."
        assert '<div class="category-intro"><p>Use <code>w1</code> for most apps.</p>' in category_html
        assert '<li>Small apps: <a href="#entry-w1">w1</a></li>' in category_html
        assert '<a href="https://example.com/docs" target="_blank" rel="noopener">the docs</a>' in category_html

    def test_build_escapes_raw_html_in_category_intros_guides_and_group_leads(self, tmp_path):
        (tmp_path / "README.md").write_text(self._REDIRECT_README, encoding="utf-8")
        intros_dir = tmp_path / "website" / "data" / "category_intros"
        intros_dir.mkdir(parents=True)
        (intros_dir / "widgets.md").write_text("Use `w1` for <mark>widgets</mark>.\n\n<div>Setup</div>\n", encoding="utf-8")
        build(tmp_path)

        categories = tmp_path / "website" / "output" / "categories"
        category_html = (categories / "widgets" / "index.html").read_text(encoding="utf-8")
        group_html = (categories / "tools" / "index.html").read_text(encoding="utf-8")
        lead = "Use <code>w1</code> for &lt;mark&gt;widgets&lt;/mark&gt;."
        assert lead in category_html
        assert lead in group_html
        assert "&lt;div&gt;Setup&lt;/div&gt;" in category_html

    def test_build_shows_readme_subtitle_only_without_intro(self, tmp_path):
        site = self._build(tmp_path, self._REDIRECT_README.replace("### Widgets\n", "### Widgets\n\n_Widget libraries._\n"))
        category_path = site / "categories" / "widgets" / "index.html"
        assert '<p class="category-subtitle">Widget libraries.</p>' in category_path.read_text(encoding="utf-8")

        intros_dir = tmp_path / "website" / "data" / "category_intros"
        intros_dir.mkdir(parents=True)
        (intros_dir / "widgets.md").write_text("Use w1.\n", encoding="utf-8")
        build(tmp_path)
        assert "category-subtitle" not in category_path.read_text(encoding="utf-8")

    def test_build_renders_category_guide_below_table(self, tmp_path):
        (tmp_path / "README.md").write_text(self._REDIRECT_README, encoding="utf-8")
        intros_dir = tmp_path / "website" / "data" / "category_intros"
        intros_dir.mkdir(parents=True)
        (intros_dir / "widgets.md").write_text("Use w1.\n\nHow to choose:\n\n- Small apps: w1\n\nSet up w1 once per process.\n", encoding="utf-8")
        build(tmp_path)

        category_html = (tmp_path / "website" / "output" / "categories" / "widgets" / "index.html").read_text(encoding="utf-8")
        intro_html = category_html.split('<div class="category-intro">', 1)[1].split("</div>", 1)[0]
        assert '<li>Small apps: <a href="#entry-w1">w1</a></li>' in intro_html
        assert "Set up w1" not in intro_html
        guide_html = category_html.split('<section class="guide-band" id="guide">', 1)[1]
        assert "<h2>Widgets guide</h2>" in guide_html
        assert "<p>Set up w1 once per process.</p>" in guide_html
        assert category_html.index('id="guide"') > category_html.index("</table>")
        assert '<a class="jump-link" href="#guide">Widgets guide</a>' in category_html

    def test_section_page_groups_rows_by_use_case_in_readme_order(self, tmp_path):
        readme = textwrap.dedent("""\
            # T

            ## Projects

            **Tools**

            ### Widgets

            - Small
              - [w2](https://example.com/w2) - Second.
              - [w1](https://example.com/w1) - First.
            - Large
              - [w3](https://example.com/w3) - Third.
              - [sqlite3](https://docs.python.org/3/library/sqlite3.html) - Stdlib.

            # Contributing

            Done.
        """)
        site = self._build(tmp_path, readme) / "categories"
        html = (site / "widgets" / "index.html").read_text(encoding="utf-8")
        assert 'data-default-sort="editorial"' in html
        positions = [html.index(marker) for marker in ('<h2 id="small">', ">w2</a", ">w1</a", '<h2 id="large">', ">w3</a")]
        assert positions == sorted(positions)
        assert '<a class="jump-link" href="#small">Small</a>' in html
        assert '<a href="/categories/widgets/small/">Small</a>' in html
        assert '<a class="tag repeats-heading" href="/categories/widgets/#small">' in html
        assert '<tr class="desc-row">' in html

        subcategory_html = (site / "widgets" / "small" / "index.html").read_text(encoding="utf-8")
        assert 'data-default-sort="editorial"' in subcategory_html
        assert "group-row" not in subcategory_html
        assert subcategory_html.index(">w2</a") < subcategory_html.index(">w1</a")

        builtin_html = (site / "built-in" / "index.html").read_text(encoding="utf-8")
        assert 'data-default-sort="name"' in builtin_html
        assert "group-row" not in builtin_html

    def test_builtin_page_renders_alphabetically_with_name_default_sort(self, tmp_path):
        readme = textwrap.dedent("""\
            # T

            ## Projects

            **Tools**

            ### Formats

            - [zlib](https://docs.python.org/3/library/zlib.html) - Compresses data.
            - [asyncio](https://docs.python.org/3/library/asyncio.html) - Async I/O.
            - [pathlib](https://docs.python.org/3/library/pathlib.html) - Paths.

            # Contributing

            Done.
        """)
        (tmp_path / "README.md").write_text(readme, encoding="utf-8")
        data_dir = tmp_path / "website" / "data"
        data_dir.mkdir(parents=True)
        (data_dir / "github_stars.json").write_text(json.dumps({"python/cpython": {"stars": 65000, "owner": "python"}}), encoding="utf-8")
        (data_dir / "pypi_downloads.tsv").write_text("name\tpackage\tdownloads\tfetched_at\nasyncio\tasyncio\t26305454\t2026-08-16\n", encoding="utf-8")
        build(tmp_path)

        site = tmp_path / "website" / "output"
        index_html = (site / "index.html").read_text(encoding="utf-8")
        builtin_html = (site / "categories" / "built-in" / "index.html").read_text(encoding="utf-8")
        assert "data-default-sort" not in index_html
        assert '<table class="table" data-default-sort="name">' in builtin_html
        assert project_row_names(builtin_html) == ["asyncio", "pathlib", "zlib"]

    def test_group_page_groups_rows_by_section_with_links(self, tmp_path):
        readme = textwrap.dedent("""\
            # T

            ## Projects

            **AI & ML**

            ## Machine Learning

            - [ml1](https://example.com/ml1) - ML.

            ## Deep Learning

            - [dl1](https://example.com/dl1) - DL.
            - [ml1](https://example.com/ml1) - ML again.

            # Contributing

            Done.
        """)
        site = self._build(tmp_path, readme)

        html = (site / "categories" / "ai-ml" / "index.html").read_text(encoding="utf-8")
        assert 'data-default-sort="editorial"' in html
        ml_heading = html.index('<a href="/categories/machine-learning/">Machine Learning</a>')
        dl_heading = html.index('<a href="/categories/deep-learning/">Deep Learning</a>')
        assert ml_heading < html.index(">ml1</a") < dl_heading < html.index(">dl1</a")
        assert html.count(">ml1</a") == 1
        assert "repeats-heading" not in html
        assert 'class="jump-links"' not in html

    def test_group_page_shows_section_intro_lead_under_section_heading(self, tmp_path):
        readme = textwrap.dedent("""\
            # T

            ## Projects

            **AI & ML**

            ## Machine Learning

            - [ml1](https://example.com/ml1) - ML.

            ## Deep Learning

            - [dl1](https://example.com/dl1) - DL.

            # Contributing

            Done.
        """)
        (tmp_path / "README.md").write_text(readme, encoding="utf-8")
        intros_dir = tmp_path / "website" / "data" / "category_intros"
        intros_dir.mkdir(parents=True)
        (intros_dir / "machine-learning.md").write_text("Start with [`ml1`](https://example.com/ml1).\n\nMore detail.\n", encoding="utf-8")
        build(tmp_path)

        html = (tmp_path / "website" / "output" / "categories" / "ai-ml" / "index.html").read_text(encoding="utf-8")
        lead = html.index('<div class="group-lead"><p>Start with <a href="https://example.com/ml1" target="_blank" rel="noopener"><code>ml1</code></a>.</p>')
        assert html.index('<a href="/categories/machine-learning/">Machine Learning</a>') < lead < html.index(">ml1</a")
        assert "More detail." not in html
        assert html.count('class="group-lead"') == 1

    def test_build_rejects_redirect_to_missing_page(self, tmp_path):
        (tmp_path / "README.md").write_text(self._REDIRECT_README, encoding="utf-8")
        self._write_redirects(tmp_path, {"/categories/old-widgets/": "/categories/gone/"})
        with pytest.raises(ValueError, match="does not exist"):
            build(tmp_path)

    def test_build_rejects_redirect_over_live_page(self, tmp_path):
        (tmp_path / "README.md").write_text(self._REDIRECT_README, encoding="utf-8")
        self._write_redirects(tmp_path, {"/categories/widgets/": "/"})
        with pytest.raises(ValueError, match="is a live page"):
            build(tmp_path)


class TestExtractGithubRepo:
    def test_github_url(self):
        assert extract_github_repo("https://github.com/psf/requests") == "psf/requests"

    def test_non_github_url(self):
        assert extract_github_repo("https://foss.heptapod.net/pypy/pypy") is None

    def test_github_io_url(self):
        assert extract_github_repo("https://user.github.io/proj") is None

    def test_trailing_slash(self):
        assert extract_github_repo("https://github.com/org/repo/") == "org/repo"

    def test_deep_path(self):
        assert extract_github_repo("https://github.com/org/repo/tree/main") is None

    def test_dot_git_suffix(self):
        assert extract_github_repo("https://github.com/org/repo.git") == "org/repo"

    def test_org_only(self):
        assert extract_github_repo("https://github.com/org") is None


class TestLoadStars:
    def test_returns_empty_when_missing(self, tmp_path):
        result = load_stars(tmp_path / "nonexistent.json")
        assert result == {}

    def test_loads_valid_json(self, tmp_path):
        data = {"psf/requests": {"stars": 52467, "owner": "psf"}}
        f = tmp_path / "stars.json"
        f.write_text(json.dumps(data), encoding="utf-8")
        result = load_stars(f)
        assert result["psf/requests"]["stars"] == 52467

    def test_returns_empty_on_corrupt_json(self, tmp_path):
        f = tmp_path / "stars.json"
        f.write_text("not json", encoding="utf-8")
        result = load_stars(f)
        assert result == {}


class TestLoadPypiBadges:
    def test_badges_reflect_curated_package_identity(self):
        badges = load_pypi_badges()
        assert badges["azure-sdk-for-python"] == "Multiple on PyPI"
        assert badges["google-cloud-python"] == "Multiple on PyPI"
        assert badges["cpython"] == "Not on PyPI"
        # A remapped package without a count is not evidence it is absent from PyPI.
        assert "pytorch" not in badges


def _template_entry(name: str, stars: int | None, source_type: str | None = None) -> TemplateEntry:
    return TemplateEntry(
        name=name,
        url="",
        description="",
        categories=[],
        groups=[],
        subcategories=[],
        stars=stars,
        downloads=None,
        owner=None,
        last_commit_at=None,
        source_type=source_type,
        badge=None,
        also_see=[],
    )


class TestSortEntries:
    def test_sorts_by_stars_descending(self):
        entries = [
            _template_entry("a", 100),
            _template_entry("b", 500),
            _template_entry("c", 200),
        ]
        result = sort_entries(entries)
        assert [e["name"] for e in result] == ["b", "c", "a"]

    def test_equal_stars_sorted_alphabetically(self):
        entries = [
            _template_entry("beta", 100),
            _template_entry("alpha", 100),
        ]
        result = sort_entries(entries)
        assert [e["name"] for e in result] == ["alpha", "beta"]

    def test_no_stars_go_to_bottom(self):
        entries = [
            _template_entry("no-stars", None),
            _template_entry("has-stars", 50),
        ]
        result = sort_entries(entries)
        assert [e["name"] for e in result] == ["has-stars", "no-stars"]

    def test_no_stars_sorted_alphabetically(self):
        entries = [
            _template_entry("zebra", None),
            _template_entry("apple", None),
        ]
        result = sort_entries(entries)
        assert [e["name"] for e in result] == ["apple", "zebra"]

    def test_builtin_between_starred_and_unstarred(self):
        entries = [
            _template_entry("builtin", None, "Stdlib"),
            _template_entry("starred", 100),
            _template_entry("unstarred", None),
        ]
        result = sort_entries(entries)
        assert [e["name"] for e in result] == ["starred", "builtin", "unstarred"]


class TestDetectSourceType:
    def test_github_repo_returns_none(self):
        assert detect_source_type("https://github.com/psf/requests") is None

    def test_stdlib_url(self):
        assert detect_source_type("https://docs.python.org/3/library/asyncio.html") == "Stdlib"

    def test_gitlab_url(self):
        assert detect_source_type("https://gitlab.com/org/repo") == "GitLab"

    def test_bitbucket_url(self):
        assert detect_source_type("https://bitbucket.org/org/repo") == "Bitbucket"

    def test_non_github_external(self):
        assert detect_source_type("https://example.com/tool") == "External"

    def test_github_non_repo_returns_none(self):
        assert detect_source_type("https://github.com/org/repo/wiki") is None


class TestExtractEntries:
    def test_basic_extraction(self):
        readme = textwrap.dedent("""\
            # T

            ## Projects

            **Tools**

            ## Widgets

            - [widget](https://example.com) - A widget.

            # Contributing

            Done.
        """)
        groups = parse_readme(readme)
        entries = extract_entries(groups)
        assert len(entries) == 1
        assert entries[0]["name"] == "widget"
        assert entries[0]["categories"] == ["Widgets"]
        assert entries[0]["groups"] == ["Tools"]

    def test_duplicate_entry_merged(self):
        readme = textwrap.dedent("""\
            # T

            ## Projects

            **Tools**

            ## Alpha

            - [shared](https://example.com/shared) - Shared lib.

            ## Beta

            - [shared](https://example.com/shared) - Shared lib.

            # Contributing

            Done.
        """)
        groups = parse_readme(readme)
        entries = extract_entries(groups)
        shared = [e for e in entries if e["name"] == "shared"]
        assert len(shared) == 1
        assert sorted(shared[0]["categories"]) == ["Alpha", "Beta"]

    def test_source_type_detected(self):
        readme = textwrap.dedent("""\
            # T

            ## Projects

            ## Stdlib

            - [asyncio](https://docs.python.org/3/library/asyncio.html) - Async I/O.

            # Contributing

            Done.
        """)
        groups = parse_readme(readme)
        entries = extract_entries(groups)
        assert entries[0]["source_type"] == "Stdlib"

    def test_subcategory_includes_slug_and_url(self):
        readme = textwrap.dedent("""\
            # T

            ## Projects

            **Tools**

            ## Web Frameworks

            - Synchronous

                - [django](https://example.com/django) - A framework.

            # Contributing

            Done.
        """)
        groups = parse_readme(readme)
        entries = extract_entries(groups)
        assert entries[0]["subcategories"] == [
            {
                "name": "Synchronous",
                "category": "Web Frameworks",
                "slug": "synchronous",
                "url": "/categories/web-frameworks/synchronous/",
            },
        ]


class TestExtractCategoriesBody:
    @pytest.mark.parametrize("end", ["## Resources", "# Contributing"])
    def test_ends_before_the_section_after_projects(self, end):
        readme = f"# T\n\nIntro.\n\n## Categories\n\n- [Web](#web)\n\n## Projects\n\n### Web\n\n{end}\n\nMore.\n"
        assert extract_categories_body(readme) == "- [Web](#web)\n\n## Projects\n\n### Web\n"

    def test_returns_empty_without_categories(self):
        assert extract_categories_body("# T\n\n## Projects\n") == ""


class TestAnnotateEntriesWithStats:
    def test_appends_star_count_to_bullet(self):
        markdown = "- [foo](https://github.com/owner/foo) - A foo.\n"
        stars = {"owner/foo": {"stars": 123, "owner": "owner"}}
        assert annotate_entries_with_stats(markdown, stars, {}) == ("- [foo](https://github.com/owner/foo) - A foo. (GitHub stars: 123)\n")

    def test_appends_downloads_by_display_name(self):
        markdown = "- [Foo.py](https://example.com) - A foo.\n"
        assert annotate_entries_with_stats(markdown, {}, {"foo-py": 777}) == ("- [Foo.py](https://example.com) - A foo. (PyPI downloads/month: 777)\n")

    def test_appends_downloads_and_stars_together(self):
        markdown = "- [foo](https://github.com/owner/foo) - A foo.\n"
        stars = {"owner/foo": {"stars": 123, "owner": "owner"}}
        assert annotate_entries_with_stats(markdown, stars, {"foo": 777}) == ("- [foo](https://github.com/owner/foo) - A foo. (PyPI downloads/month: 777, GitHub stars: 123)\n")

    def test_uses_first_github_link(self):
        markdown = "- [foo](https://github.com/owner/foo) - A foo. Also [bar](https://github.com/owner/bar).\n"
        stars = {
            "owner/foo": {"stars": 10, "owner": "owner"},
            "owner/bar": {"stars": 99, "owner": "owner"},
        }
        assert annotate_entries_with_stats(markdown, stars, {}) == ("- [foo](https://github.com/owner/foo) - A foo. Also [bar](https://github.com/owner/bar). (GitHub stars: 10)\n")

    def test_skips_entries_without_data(self):
        markdown = "- [foo](https://github.com/owner/foo) - A foo.\n"
        assert annotate_entries_with_stats(markdown, {}, {}) == markdown

    def test_dependency_stars_do_not_fill_a_missing_project_count(self):
        markdown = (
            "- [ptpython](https://github.com/prompt-toolkit/ptpython) - "
            "Built on [prompt_toolkit](https://github.com/prompt-toolkit/python-prompt-toolkit).\n"
        )
        stars = {"prompt-toolkit/python-prompt-toolkit": {"stars": 99}}
        annotated = annotate_entries_with_stats(markdown, stars, {"ptpython": 20})
        assert annotated == markdown.rstrip("\n") + " (PyPI downloads/month: 20)\n"

    def test_subcategory_line_uses_the_awesome_list_link(self):
        markdown = "- [MySQL](https://awesome-python.com/categories/database-drivers/mysql/) - [awesome-mysql](https://github.com/owner/awesome-mysql)\n"
        stars = {"owner/awesome-mysql": {"stars": 99}}
        assert annotate_entries_with_stats(markdown, stars, {}) == markdown.rstrip("\n") + " (GitHub stars: 99)\n"

    def test_skips_non_github_links_for_stars(self):
        markdown = "- [foo](https://example.com) - A foo.\n"
        stars = {"owner/foo": {"stars": 1, "owner": "owner"}}
        assert annotate_entries_with_stats(markdown, stars, {}) == markdown

    def test_skips_non_bullet_lines(self):
        markdown = "See [foo](https://github.com/owner/foo) for details.\n"
        stars = {"owner/foo": {"stars": 1, "owner": "owner"}}
        assert annotate_entries_with_stats(markdown, stars, {"foo": 5}) == markdown

    def test_handles_indented_bullets(self):
        markdown = "    - [foo](https://github.com/owner/foo)\n"
        stars = {"owner/foo": {"stars": 7, "owner": "owner"}}
        assert annotate_entries_with_stats(markdown, stars, {}) == ("    - [foo](https://github.com/owner/foo) (GitHub stars: 7)\n")

    def test_preserves_lines_without_trailing_newline(self):
        markdown = "- [foo](https://github.com/owner/foo) - A foo."
        stars = {"owner/foo": {"stars": 5, "owner": "owner"}}
        assert annotate_entries_with_stats(markdown, stars, {}) == ("- [foo](https://github.com/owner/foo) - A foo. (GitHub stars: 5)")


class TestLoadDownloads:
    def test_parses_tsv_and_skips_not_found(self, tmp_path):
        tsv = tmp_path / "pypi_downloads.tsv"
        tsv.write_text(
            "name\tpackage\tdownloads\tfetched_at\naiohttp\taiohttp\t649105404\t2026-08-16\npytorch\ttorch\t50000000\t2026-08-16\ndead-pkg\t-\tNOT_FOUND\t2026-08-16\n",
            encoding="utf-8",
        )
        assert load_downloads(tsv) == {"aiohttp": 649105404, "pytorch": 50000000}

    def test_missing_file_returns_empty(self, tmp_path):
        assert load_downloads(tmp_path / "nope.tsv") == {}


class TestLoadCategoryIntro:
    def test_splits_after_how_to_choose_list(self, tmp_path):
        path = tmp_path / "widgets.md"
        path.write_text("Use `w1` for most apps.\n\nHow to choose:\n\n- Small apps: w1\n- Big apps: w2\n\nConfigure w1 once.\n\nPin w2.\n", encoding="utf-8")
        intro_html, guide_html, lead, lead_html = load_category_intro(path)
        assert intro_html == "<p>Use <code>w1</code> for most apps.</p>\n<p>How to choose:</p>\n<ul>\n<li>Small apps: w1</li>\n<li>Big apps: w2</li>\n</ul>\n"
        assert guide_html == "<p>Configure w1 once.</p>\n<p>Pin w2.</p>\n"
        assert lead == "Use w1 for most apps."
        assert lead_html == "<p>Use <code>w1</code> for most apps.</p>\n"

    def test_splits_after_lead_without_how_to_choose_list(self, tmp_path):
        path = tmp_path / "widgets.md"
        path.write_text("Use w1.\n\n- Small apps: w1\n\nConfigure w1 once.\n", encoding="utf-8")
        intro_html, guide_html, _, _ = load_category_intro(path)
        assert intro_html == "<p>Use w1.</p>\n"
        assert guide_html == "<ul>\n<li>Small apps: w1</li>\n</ul>\n<p>Configure w1 once.</p>\n"

    def test_returns_empty_strings_without_intro_file(self, tmp_path):
        assert load_category_intro(tmp_path / "missing.md") == ("", "", "", "")

    def test_links_picks_to_entry_rows(self, tmp_path):
        path = tmp_path / "widgets.md"
        path.write_text(
            "Use w1.\n\nHow to choose:\n\n- Small apps: Django Ninja, or `uv tool` on uv\n- Big apps: Django\n- Old apps: Django - LTS releases\n\nSee [w1](https://w1.example).\n", encoding="utf-8"
        )
        intro_html, guide_html, _, _ = load_category_intro(path, ["django-ninja", "Django", "uv"])
        assert '<li>Small apps: <a href="#entry-django-ninja">Django Ninja</a>, or <code>uv tool</code> on <a href="#entry-uv">uv</a></li>' in intro_html
        assert '<li>Big apps: <a href="#entry-django">Django</a></li>' in intro_html
        assert '<li>Old apps: <a href="#entry-django">Django</a> - LTS releases</li>' in intro_html
        assert '<a href="https://w1.example" target="_blank" rel="noopener">w1</a>' in guide_html

    def test_links_pick_aliases_to_entry_rows(self, tmp_path):
        path = tmp_path / "widgets.md"
        path.write_text("Use w1.\n\nHow to choose:\n\n- Vision: OpenCV\n", encoding="utf-8")
        intro_html, _, _, _ = load_category_intro(path, ["opencv-python"])
        assert '<li>Vision: <a href="#entry-opencv-python">OpenCV</a></li>' in intro_html

    def test_links_every_pick_on_a_line_pairing_several_situations(self, tmp_path):
        path = tmp_path / "widgets.md"
        path.write_text("Use w1.\n\nHow to choose:\n\n- Physical units: Pint; astronomy: Astropy; seismology: ObsPy\n- Colour science: Colour; math animations: Manim\n", encoding="utf-8")
        intro_html, _, _, _ = load_category_intro(path, ["pint", "astropy", "obspy", "colour-science", "manim"])
        assert '<li>Physical units: <a href="#entry-pint">Pint</a>; astronomy: <a href="#entry-astropy">Astropy</a>; seismology: <a href="#entry-obspy">ObsPy</a></li>' in intro_html
        assert '<li>Colour science: <a href="#entry-colour-science">Colour</a>; math animations: <a href="#entry-manim">Manim</a></li>' in intro_html

    def test_leaves_a_pick_line_without_a_situation_unchanged(self, tmp_path):
        path = tmp_path / "widgets.md"
        path.write_text("Use w1.\n\nHow to choose:\n\n- Django for everything\n", encoding="utf-8")
        intro_html, _, _, _ = load_category_intro(path, ["Django"])
        assert "<li>Django for everything</li>" in intro_html

    def test_links_a_possessive_pick(self, tmp_path):
        path = tmp_path / "widgets.md"
        path.write_text("Use w1.\n\nHow to choose:\n\n- Templates your users write: Jinja's sandbox\n", encoding="utf-8")
        intro_html, _, _, _ = load_category_intro(path, ["jinja"])
        assert '<li>Templates your users write: <a href="#entry-jinja">Jinja</a>\'s sandbox</li>' in intro_html

    def test_links_a_pick_continued_after_a_semicolon(self, tmp_path):
        path = tmp_path / "widgets.md"
        path.write_text("Use w1.\n\nHow to choose:\n\n- Django: Channels; Daphne serves it\n", encoding="utf-8")
        intro_html, _, _, _ = load_category_intro(path, ["channels", "daphne"])
        assert '<li>Django: <a href="#entry-channels">Channels</a>; <a href="#entry-daphne">Daphne</a> serves it</li>' in intro_html
