"""Exercise main.js on a built page in a real browser. Run with `make test-browser`."""

import functools
import shutil
import textwrap
import threading
from collections.abc import Iterator
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from playwright.sync_api import Locator, Page, expect

from build import build

pytestmark = pytest.mark.browser

WEBSITE = Path(__file__).parents[1]
DEBOUNCE_MS = 150

# Enough widgets that the last one starts below the fold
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

    **Tools**

    ### CLI Development

    - [click](https://example.com/click) - Composes commands.

    ### Services

    - [redis](https://example.com/redis) - Python client for Redis.
    - [jumpstarter](https://example.com/jumpstarter) - Python client library.

    ### Widgets

    {widgets}

    ## Contributing

    Help!
""").format(widgets="\n".join(f"- [widget{n}](https://example.com/widget{n}) - A widget." for n in range(10, 40)))


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        pass


@pytest.fixture(scope="session")
def base_url(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    root = tmp_path_factory.mktemp("site")
    (root / "README.md").write_text(README, encoding="utf-8")
    for name in ("templates", "static"):
        shutil.copytree(WEBSITE / name, root / "website" / name)
    build(root)

    handler = functools.partial(QuietHandler, directory=root / "website" / "output")
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        yield f"http://127.0.0.1:{server.server_port}"
        server.shutdown()


@pytest.fixture(scope="session")
def browser_context_args(browser_context_args: dict) -> dict:
    # Smooth scrolling would still be moving when a test reads the position
    return {**browser_context_args, "reduced_motion": "reduce"}


@pytest.fixture
def page(page: Page, base_url: str) -> Page:
    """A page that loads nothing external and whose search debounce fires only on `clock.run_for`."""
    page.route(lambda url: not url.startswith(base_url), lambda route: route.abort())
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
        ("python web scraping library?", ["scrapy"]),
    ],
)
def test_project_search(page: Page, query: str, names: list[str]) -> None:
    page.goto("/")
    page.locator(".search").fill(query)
    page.clock.run_for(DEBOUNCE_MS)
    assert sorted(page.locator("tr.row:visible .col-name a").all_inner_texts()) == names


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
        page.evaluate("scrollTo(0, 0)")
        page.evaluate("dispatchEvent(new HashChangeEvent('hashchange'))")
        # A search left pending would hide the entry again
        page.clock.run_for(DEBOUNCE_MS)
        expect(entry).to_have_attribute("aria-expanded", "true")

    def test_pending_search_would_hide_entry(self, page: Page, entry: Locator) -> None:
        page.locator(".search").fill("widget10")
        expect(entry).to_be_visible()
        self.change_hash(page, entry)
        expect(entry).to_be_in_viewport()
        expect(page.locator(".search")).to_have_value("")

    def test_visible_entry_keeps_restored_position(self, page: Page, entry: Locator) -> None:
        self.change_hash(page, entry)
        expect(entry).not_to_be_in_viewport()
        assert page.evaluate("scrollY") == 0
