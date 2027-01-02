"""Exercise built pages in a real browser. Run with `make test-browser`."""

import functools
import json
import shutil
import textwrap
import threading
from collections.abc import Iterator
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from playwright.sync_api import Browser, Locator, Page, expect

from build import SITE_URL, build

pytestmark = pytest.mark.browser

WEBSITE = Path(__file__).parents[1]
DEBOUNCE_MS = 150

# Enough widgets and runners that whatever follows them starts below the fold
README = textwrap.dedent("""\
    # Awesome Python

    Intro.

    ## Projects

    **Web**

    ### Web Scraping

    - [scrapy](https://example.com/scrapy) - Crawls pages.

    ### HTTP Clients

    - [httpx](https://example.com/httpx) - Sends requests.

    ### Web Frameworks

    - [django](https://example.com/django) - Batteries included.

    **Machine Learning and Agents**

    ### Agent Orchestration Frameworks

    - Stateful Workflows
        - [langgraph](https://example.com/langgraph) - Runs graphs.

    **Tools**

    ### CLI Development

    - [click](https://example.com/click) - Composes commands.

    ### Services

    - [redis](https://example.com/redis) - Python client for Redis.
    - [jumpstarter](https://example.com/jumpstarter) - Python client library.

    ### Widgets

    {widgets}

    ### Testing

    - Runners
    {runners}
    - Mocks
        - [mocker](https://example.com/mocker) - Fakes objects.

    ### Repositories

    - [stale](https://github.com/example/stale) - Has a 364-day-old commit.
    - [undated](https://github.com/example/undated) - Has no commit date.
    - [fresh](https://github.com/example/fresh) - Has a day-old commit.
    - [ancient](https://github.com/example/ancient) - Has a two-year-old commit.

    ### Formats

    - [zlib](https://docs.python.org/3/library/zlib.html) - Compresses data.
    - [csv](https://docs.python.org/3/library/csv.html) - Reads tables.

    ## Contributing

    Help!
""").format(
    widgets="\n".join(f"- [widget{n}](https://example.com/widget{n}) - A widget." for n in range(10, 40)),
    runners="\n".join(f"    - [runner{n}](https://example.com/runner{n}) - Runs checks." for n in range(10, 40)),
)

STARS = {
    "example/stale": {"stars": 2000, "owner": "example", "last_commit_at": "2025-01-11T00:00:00Z"},
    "example/undated": {"stars": 10000, "owner": "example", "last_commit_at": ""},
    "example/fresh": {"stars": 900, "owner": "example", "last_commit_at": "2026-01-09T00:00:00Z"},
    "example/ancient": {"stars": 100, "owner": "example", "last_commit_at": "2024-01-10T00:00:00Z"},
}


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        pass


@pytest.fixture(scope="session")
def base_url(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    root = tmp_path_factory.mktemp("site")
    (root / "README.md").write_text(README, encoding="utf-8")
    for name in ("templates", "static"):
        shutil.copytree(WEBSITE / name, root / "website" / name)
    data = root / "website" / "data"
    data.mkdir()
    (data / "redirects.json").write_text(json.dumps({"/categories/old-widgets/": "/categories/widgets/"}), encoding="utf-8")
    (data / "github_stars.json").write_text(json.dumps(STARS), encoding="utf-8")
    (data / "pypi_downloads.tsv").write_text(
        "name\tpackage\tdownloads\tfetched_at\nfresh\tfresh\t10000\t2026-01-10\nundated\tundated\t900\t2026-01-10\n",
        encoding="utf-8",
    )
    build(root)

    handler = functools.partial(QuietHandler, directory=root / "website" / "output")
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        yield f"http://127.0.0.1:{server.server_port}"
        server.shutdown()


@pytest.fixture(scope="session")
def browser_context_args(browser_context_args: dict, base_url: str) -> dict:
    # The plugin's args are cached for the session, without this module's base_url if another module ran first
    # Smooth scrolling would still be moving when a test reads the position
    return {**browser_context_args, "base_url": base_url, "reduced_motion": "reduce"}


@pytest.fixture
def page(page: Page, base_url: str) -> Page:
    """A page that loads nothing external and whose clock runs until a test calls `clock.pause_at`."""
    page.context.route(lambda url: not url.startswith(base_url), lambda route: route.abort())
    page.clock.install(time=0)
    return page


@pytest.mark.parametrize(
    ("query", "names"),
    [
        ("python web scraping library", ["scrapy"]),
        ("web scraping libraries", ["scrapy"]),
        ("Python HTTP Client Lib", ["httpx"]),
        ("python web frameworks", ["django"]),
        ("python client", ["jumpstarter", "redis"]),
        ("python client library", ["jumpstarter"]),
        ("python cli library", ["click"]),
        ("python-scrapy", []),
        # Words in any order, with others between them
        ("requests httpx", ["httpx"]),
        ("python redis client library", ["redis"]),
        ("requests httpx python", ["httpx"]),
        # Every word has to match the same project
        ("scrapy requests", []),
        # "stale" has the same words apart, but a phrase match comes first
        ("has a day", ["fresh"]),
        ("python web scraping library?", ["scrapy"]),
        # Every project's URL has "example"
        ("example", []),
        # Inside "requests" in a description, then inside a project name
        ("quests", []),
        ("starter", ["jumpstarter"]),
        # Inside "django", but too short to match mid-name
        ("ng", []),
    ],
)
def test_project_search(page: Page, query: str, names: list[str]) -> None:
    page.goto("/")
    page.locator(".search").fill(query)
    page.clock.run_for(DEBOUNCE_MS)
    assert sorted(page.locator("tr.row:visible .col-name a").all_inner_texts()) == names
    expect(page.get_by_text("No projects match your search.")).to_be_visible(visible=not names)


def test_search_url_preserves_default_order_and_supports_explicit_sort(page: Page) -> None:
    page.goto("/")
    rows = page.locator("tr.row:visible .col-name a")
    expected = [name for name in rows.all_inner_texts() if name.startswith("widget")]
    assert len(expected) > 1
    page.goto("/?q=widget")
    assert rows.all_inner_texts() == expected
    page.goto("/?q=widget&sort=name&order=desc")
    assert rows.all_inner_texts() == sorted(expected, reverse=True)


@pytest.mark.only_browser("chromium")
def test_search_waits_for_composition_to_end(page: Page, base_url: str) -> None:
    page.goto("/")
    page.clock.pause_at(60_000)
    # Start composing while the previous keystroke still has a pending search
    page.locator(".search").press("d")
    rows = page.locator("tr.row:visible")
    total = rows.count()
    # Playwright has no input method API, and only Chromium speaks CDP
    cdp = page.context.new_cdp_session(page)
    cdp.send("Input.imeSetComposition", {"text": "jango", "selectionStart": 5, "selectionEnd": 5})
    expect(page.locator(".search")).to_have_value("django")
    page.clock.run_for(DEBOUNCE_MS)
    assert rows.count() == total
    assert page.url == f"{base_url}/"
    cdp.send("Input.insertText", {"text": "jango"})
    page.clock.run_for(DEBOUNCE_MS)
    assert page.url == f"{base_url}/?q=django"
    assert rows.locator(".col-name a").all_inner_texts() == ["django"]


def test_topbar_brand_resets_the_homepage(page: Page, base_url: str) -> None:
    page.goto("/?q=widget")
    page.get_by_role("navigation", name="Site").get_by_role("link", name="Awesome Python").click()
    expect(page).to_have_url(f"{base_url}/")
    expect(page.locator(".search")).to_have_value("")


def test_sorted_rows_are_numbered_from_one(page: Page) -> None:
    page.goto("/categories/testing/")
    page.get_by_role("button", name="Project Name").click()
    rows = page.locator("tr.row")
    # Last in README order
    expect(rows.first).to_contain_text("mocker")
    assert rows.locator(".col-num").all_inner_texts() == [str(n) for n in range(1, 32)]

    page.get_by_role("button", name="Project Name").click()
    page.locator(".search").fill("runner1")
    page.clock.run_for(DEBOUNCE_MS)
    visible = page.locator("tr.row:visible")
    expect(visible.first).to_contain_text("runner19")
    assert visible.locator(".col-num").all_inner_texts() == [str(n) for n in range(1, 11)]


def test_commit_dates_are_relative(page: Page) -> None:
    page.clock.set_fixed_time("2026-01-10T00:00:00Z")
    page.goto("/categories/repositories/")
    # 364 days is 12 months but 0 whole years
    expect(page.locator("td.col-commit:visible")).to_have_text(["12 months ago", "\u2014", "yesterday", "2 years ago"])


def test_mobile_homepage_row_reveals_stars_and_commit_date(page: Page) -> None:
    page.set_viewport_size({"width": 390, "height": 844})
    page.clock.set_fixed_time("2026-01-10T00:00:00Z")
    page.goto("/")
    row = page.locator("tr.row", has=page.get_by_role("link", name="fresh", exact=True))
    details = page.locator(f"#{row.get_attribute('aria-controls')}")
    expect(details).to_be_hidden()

    row.click()
    expect(details.get_by_text("900 stars")).to_be_visible()
    expect(details.get_by_text("yesterday")).to_be_visible()
    row.click()
    expect(details).to_be_hidden()


@pytest.mark.parametrize("path", ["/", "/categories/repositories/"])
def test_opening_a_row_keeps_column_widths(page: Page, path: str) -> None:
    # Two columns are hidden at this width
    page.set_viewport_size({"width": 768, "height": 800})
    page.goto(path)
    widths = "cells => cells.map(cell => cell.offsetWidth)"
    before = page.locator("thead th").evaluate_all(widths)
    row = page.locator("tr.row", has_text="fresh")
    row.locator(".col-num").click()
    expect(page.locator(f"#{row.get_attribute('aria-controls')}")).to_be_visible()
    assert page.locator("thead th").evaluate_all(widths) == before


@pytest.mark.parametrize(
    ("column", "names"),
    [
        ("Last Commit", ["fresh", "stale", "ancient", "undated"]),
        ("GitHub Stars", ["undated", "stale", "fresh", "ancient"]),
        ("PyPI Downloads", ["fresh", "undated", "stale", "ancient"]),
    ],
)
def test_sort_by_number_or_date(page: Page, column: str, names: list[str]) -> None:
    page.goto("/categories/repositories/")
    page.get_by_role("button", name=column).click()
    assert page.locator("tr.row .col-name a").all_inner_texts() == names


def test_homepage_is_built_in_downloads_order(page: Page) -> None:
    page.goto("/")
    names = page.locator("tr.row .col-name a")
    built = names.all_inner_texts()
    # main.js skips sorting in the default order, but an explicit sort in the URL always runs
    page.goto("/?sort=downloads&order=desc")
    assert names.all_inner_texts() == built


def test_enter_on_link_in_row_follows_link(page: Page, base_url: str) -> None:
    page.goto("/")
    page.locator("tr.row", has_text="scrapy").get_by_role("link", name="Web Scraping").press("Enter")
    expect(page).to_have_url(f"{base_url}/categories/web-scraping/")


def test_back_to_top_shows_while_the_table_header_is_stuck(page: Page) -> None:
    page.set_viewport_size({"width": 1280, "height": 400})
    page.goto("/categories/widgets/")
    button = page.locator(".back-to-top")
    search = page.locator(".search")
    expect(button).to_be_hidden()
    page.locator("tr.row").nth(20).scroll_into_view_if_needed()
    expect(button).to_be_visible()
    button.click()
    expect(search).to_be_focused()
    expect(search).to_be_in_viewport()
    expect(button).to_be_hidden()
    # Past the end of the table
    page.locator(".footer").scroll_into_view_if_needed()
    expect(button).to_be_hidden()


@pytest.mark.parametrize("width", [690, 1000, 1280, 1440])
def test_homepage_tags_stay_on_one_line(page: Page, width: int) -> None:
    page.set_viewport_size({"width": width, "height": 800})
    page.goto("/")
    assert page.locator("tr.row").evaluate_all("rows => new Set(rows.map(row => row.offsetHeight)).size") == 1
    row = page.locator("tr.row", has_text="langgraph")
    row.scroll_into_view_if_needed()
    tags = row.locator(".tag")
    expect(tags).to_have_count(3)
    for tag in tags.all():
        expect(tag).to_be_in_viewport(ratio=1)
    assert tags.evaluate_all("tags => new Set(tags.map(tag => tag.offsetTop)).size") == 1
    # A cell taken out of the row shifts the arrows away from their header
    left = "cell => cell.getBoundingClientRect().left"
    assert row.locator(".col-arrow").evaluate(left) == page.locator("thead .col-arrow").evaluate(left)


def test_long_tags_wrap_without_covering_each_other(page: Page) -> None:
    page.set_viewport_size({"width": 1440, "height": 800})
    page.goto("/")
    row = page.locator("tr.row", has_text="langgraph")
    row.scroll_into_view_if_needed()
    expect(row.locator(".arrow")).to_be_in_viewport(ratio=1)
    tags = row.locator(".tag:visible")
    tags.first.evaluate("tag => tag.textContent = tag.textContent.repeat(3)")
    assert tags.evaluate_all("tags => new Set(tags.map(tag => tag.offsetTop)).size") > 1
    for tag in tags.all():
        height = tag.evaluate("tag => tag.offsetHeight")
        for y in (2, height - 2):
            # A trial click fails if another tag's tap target is on top
            tag.click(trial=True, position={"x": 10, "y": y}, timeout=1000)


@pytest.mark.parametrize("width", [700, 768, 1000])
def test_project_names_do_not_break_mid_word(page: Page, width: int) -> None:
    page.set_viewport_size({"width": width, "height": 800})
    page.goto("/")
    name = page.locator(".col-name a", has_text="jumpstarter")
    # An inline link has one box per line
    assert name.evaluate("name => name.getClientRects().length") == 1


@pytest.mark.only_browser("chromium")
def test_tags_on_a_large_touchscreen_have_44px_tap_targets(browser: Browser, base_url: str) -> None:
    # Only Chromium can emulate a coarse pointer
    context = browser.new_context(base_url=base_url, viewport={"width": 1180, "height": 820}, is_mobile=True, has_touch=True)
    context.route(lambda url: not url.startswith(base_url), lambda route: route.abort())
    page = context.new_page()
    page.goto("/")
    height = page.locator(".tag").first.evaluate("tag => parseFloat(getComputedStyle(tag, '::after').height)")
    assert height == pytest.approx(44, abs=0.1)
    context.close()


def test_sponsor_email_click_reports_its_tier(page: Page) -> None:
    page.goto("/sponsorship/")
    # Keeps the click from opening a mail app
    page.evaluate("addEventListener('click', event => event.preventDefault())")
    page.locator("[data-tier=headline]").click()
    events = page.evaluate("dataLayer.map(args => [...args]).filter(([command]) => command === 'event')")
    assert events == [["event", "sponsor_contact", {"tier": "headline"}]]


def test_redirect_stub_keeps_query_and_fragment(page: Page) -> None:
    # Stubs point at the production site
    page.route(f"{SITE_URL}**", lambda route: route.fulfill(body="", content_type="text/html"))
    page.goto("/categories/old-widgets/?sort=name&order=asc#entry-widget10")
    expect(page).to_have_url(f"{SITE_URL}categories/widgets/?sort=name&order=asc#entry-widget10")


def test_entry_link_opens_after_url_sort_is_restored(page: Page) -> None:
    page.goto("/categories/widgets/?sort=name&order=desc#entry-widget10")
    expect(page.locator("tr.row .col-name a").first).to_have_text("widget39")
    entry = page.locator("#entry-widget10")
    expect(entry).to_have_attribute("aria-expanded", "true")
    expect(entry).to_be_in_viewport()


@pytest.mark.parametrize(("query", "search"), [("", ""), ("?q=widget39", "widget39"), ("?q=widget10", "")])
def test_entry_link_opens_after_url_search_is_restored(page: Page, query: str, search: str) -> None:
    page.goto(f"/categories/widgets/{query}#entry-widget39")
    entry = page.locator("#entry-widget39")
    expect(entry).to_have_attribute("aria-expanded", "true")
    expect(entry).to_be_in_viewport()
    expect(page.locator(".search")).to_have_value(search)


class TestBackToEntry:
    """Press Back to an entry's hash after the reader scrolled to the top and searched."""

    @pytest.fixture
    def entry(self, page: Page) -> Locator:
        page.goto("/categories/widgets/#entry-widget39")
        page.clock.pause_at(60_000)
        entry = page.locator("#entry-widget39")
        # Close the entry, so only Back can open it again
        entry.press("Enter")
        expect(entry).to_have_attribute("aria-expanded", "false")
        page.evaluate("scrollTo(0, 0)")
        page.evaluate("location.hash = '#entry-widget10'")
        expect(page.locator("#entry-widget10")).to_have_attribute("aria-expanded", "true")
        return entry

    def search(self, page: Page, query: str, *, settle: bool) -> None:
        page.locator(".search").fill(query)
        if settle:
            page.clock.run_for(DEBOUNCE_MS)

    def go_back(self, page: Page, entry: Locator) -> None:
        page.go_back()
        expect(entry).to_have_attribute("aria-expanded", "true")
        # A search left pending would hide the entry again
        page.clock.run_for(DEBOUNCE_MS)

    def test_settled_search_hid_entry(self, page: Page, entry: Locator) -> None:
        self.search(page, "widget10", settle=True)
        expect(entry).to_be_hidden()
        self.go_back(page, entry)
        expect(entry).to_be_in_viewport()
        expect(page.locator(".search")).to_have_value("")

    def test_search_was_just_cleared(self, page: Page, entry: Locator) -> None:
        self.search(page, "widget10", settle=True)
        self.search(page, "", settle=False)
        expect(entry).to_be_hidden()
        self.go_back(page, entry)
        expect(entry).to_be_in_viewport()

    def test_pending_search_matching_entry_is_kept(self, page: Page, entry: Locator) -> None:
        self.search(page, "widget39", settle=False)
        self.go_back(page, entry)
        expect(entry).to_be_in_viewport()
        expect(page.locator(".search")).to_have_value("widget39")
        expect(page.locator("#entry-widget10")).to_be_hidden()


class TestHashChangeWithoutBrowserScroll:
    """Send `hashchange` alone: Playwright's Chromium jumps to the hash on Back, which hides whether main.js scrolled."""

    @pytest.fixture
    def entry(self, page: Page) -> Locator:
        page.goto("/categories/widgets/")
        page.clock.pause_at(60_000)
        page.evaluate("history.replaceState(null, '', '#entry-widget39')")
        return page.locator("#entry-widget39")

    def change_hash(self, page: Page, entry: Locator) -> None:
        page.evaluate("dispatchEvent(new HashChangeEvent('hashchange'))")
        # A search left pending would hide the entry again
        page.clock.run_for(DEBOUNCE_MS)
        expect(entry).to_have_attribute("aria-expanded", "true")

    def test_pending_search_would_hide_entry(self, page: Page, entry: Locator) -> None:
        page.locator(".search").fill("widget10")
        expect(entry).to_be_visible()
        page.evaluate("scrollTo(0, 0)")
        self.change_hash(page, entry)
        expect(entry).to_be_in_viewport()
        expect(page.locator(".search")).to_have_value("")

    def test_visible_entry_keeps_restored_position(self, page: Page, entry: Locator) -> None:
        page.evaluate("scrollTo(0, innerHeight)")
        position = page.evaluate("scrollY")
        assert position > 0
        expect(entry).not_to_be_in_viewport()
        self.change_hash(page, entry)
        assert page.evaluate("scrollY") == position


class TestGroupHeading:
    """Go to a use-case heading that sorting or searching hides."""

    @pytest.fixture
    def heading(self, page: Page) -> Locator:
        page.goto("/categories/testing/#mocks")
        page.clock.pause_at(60_000)
        page.evaluate("location.hash = '#runners'")
        page.evaluate("scrollTo(0, 0)")
        return page.locator("#mocks")

    @pytest.fixture
    def jump_link(self, page: Page) -> Locator:
        # The URL already has the link's hash, so clicking it sends no `hashchange`
        page.goto("/categories/testing/#mocks")
        return page.get_by_role("navigation", name="On this page").get_by_role("link", name="Mocks")

    def sort_by_name(self, page: Page) -> Locator:
        page.get_by_role("button", name="Project Name").click()
        header = page.locator("th.col-name")
        expect(header).to_have_attribute("aria-sort", "ascending")
        return header

    @pytest.mark.parametrize("query", ["?sort=name&order=asc", "?q=runner10"])
    def test_loaded_with_url_state(self, page: Page, query: str) -> None:
        page.goto(f"/categories/testing/{query}#mocks")
        expect(page.locator("#mocks")).to_be_in_viewport()

    def test_jump_link_after_sort(self, page: Page, jump_link: Locator) -> None:
        heading = page.locator("#mocks")
        header = self.sort_by_name(page)
        expect(heading).to_be_hidden()
        jump_link.click()
        expect(heading).to_be_in_viewport()
        expect(header).not_to_have_attribute("aria-sort", "ascending")
        mocker = page.locator("tr.group-row:has(#mocks) + tr.row")
        expect(mocker).to_contain_text("mocker")
        mocker.click()
        expect(mocker).to_have_attribute("aria-expanded", "true")

    def test_jump_link_in_new_tab_keeps_sort(self, page: Page, jump_link: Locator) -> None:
        header = self.sort_by_name(page)
        with page.context.expect_page():
            jump_link.click(modifiers=["ControlOrMeta"])
        expect(header).to_have_attribute("aria-sort", "ascending")

    def test_back_after_search_hid_heading(self, page: Page, heading: Locator) -> None:
        page.locator(".search").fill("runner10")
        page.clock.run_for(DEBOUNCE_MS)
        expect(heading).to_be_hidden()
        page.go_back()
        expect(heading).to_be_in_viewport()
        expect(page.locator(".search")).to_have_value("")

    def test_hashchange_alone_scrolls_to_hidden_heading(self, page: Page, heading: Locator) -> None:
        # Playwright's Chromium scrolls on Back even when main.js does not
        self.sort_by_name(page)
        expect(heading).to_be_hidden()
        page.evaluate("history.replaceState(null, '', '#mocks')")
        page.evaluate("dispatchEvent(new HashChangeEvent('hashchange'))")
        expect(heading).to_be_in_viewport()

    def test_back_before_search_hides_heading(self, page: Page, heading: Locator) -> None:
        page.locator(".search").fill("runner10")
        page.go_back()
        expect(page.locator(".search")).to_have_value("")
        page.clock.run_for(DEBOUNCE_MS)
        expect(heading).to_be_in_viewport()

    def test_back_keeps_pending_search_matching_heading(self, page: Page, heading: Locator) -> None:
        page.locator(".search").fill("runner10")
        page.clock.run_for(DEBOUNCE_MS)
        page.locator(".search").fill("mocker")
        expect(heading).to_be_hidden()
        page.go_back()
        expect(heading).to_be_in_viewport()
        expect(page.locator(".search")).to_have_value("mocker")


def test_builtin_page_defaults_to_name_sort_and_reverses_on_first_click(page: Page) -> None:
    page.goto("/categories/built-in/")
    names = page.locator("tr.row .col-name a")
    name_header = page.locator("th.col-name")
    downloads_header = page.locator("th.col-downloads")

    assert names.all_inner_texts() == ["csv", "zlib"]
    expect(name_header).to_have_attribute("aria-sort", "ascending")
    assert downloads_header.get_attribute("aria-sort") is None

    # First click reverses A-Z to Z-A rather than re-sorting ascending.
    page.get_by_role("button", name="Project Name").click()
    assert names.all_inner_texts() == ["zlib", "csv"]
    expect(name_header).to_have_attribute("aria-sort", "descending")

    # Second click returns to the default ascending order.
    page.get_by_role("button", name="Project Name").click()
    assert names.all_inner_texts() == ["csv", "zlib"]
    expect(name_header).to_have_attribute("aria-sort", "ascending")

    # Cycling another column restores the default name sort.
    stars_button = page.get_by_role("button", name="GitHub Stars")
    stars_button.click()
    expect(page.locator("th.col-stars")).to_have_attribute("aria-sort", "descending")
    stars_button.click()
    expect(page.locator("th.col-stars")).to_have_attribute("aria-sort", "ascending")
    stars_button.click()
    expect(name_header).to_have_attribute("aria-sort", "ascending")
    assert page.locator("th.col-stars").get_attribute("aria-sort") is None
    assert names.all_inner_texts() == ["csv", "zlib"]
