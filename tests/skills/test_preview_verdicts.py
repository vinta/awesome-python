"""Use the verdict review page in a real browser. Run with `make test-browser`."""

import json
import re
from collections.abc import Callable
from pathlib import Path

import pytest
from playwright.sync_api import Locator, Page, expect

pytestmark = pytest.mark.browser

TEMPLATE = Path(__file__).resolve().parents[2] / ".agents/skills/preview-verdicts/assets/template.html"
# Browsers allow clipboard access on localhost
ORIGIN = "http://localhost"

CHANGED = re.compile(r"\bchanged\b")
SELECTED = re.compile(r"\bon\b")


def load(page: Page, data: list) -> None:
    html = TEMPLATE.read_text(encoding="utf-8").replace("__DATA__", json.dumps(data))
    page.route("**/*", lambda route: route.fulfill(body=html, content_type="text/html"))
    page.context.grant_permissions(["clipboard-read", "clipboard-write"], origin=ORIGIN)
    page.goto(ORIGIN)


@pytest.fixture
def open_preview(page: Page) -> Callable[..., Locator]:
    """Open a review page holding one entry and return the entry's table row."""

    def open_preview(kind: str, verdict: str, source: str | None = None) -> Locator:
        row = ["entry", "https://github.com/owner/entry", "1,000", kind, verdict, "Review reason"]
        if source is not None:
            row.append(source)
        load(page, [["Section", "Use case — review note", [row]]])
        return page.locator("tr", has=page.get_by_role("link", name="entry"))

    return open_preview


def copy_feedback(page: Page) -> list[dict[str, str]]:
    hint = page.locator("#hint")
    # The hint can still show an earlier copy
    hint.evaluate("hint => hint.textContent = ''")
    page.get_by_role("button", name="Copy feedback").click()
    expect(hint).to_contain_text("Copied")
    text = page.evaluate("navigator.clipboard.readText()")
    return [] if text.startswith("(no changes") else json.loads(text)


def feedback(kind: str, mine: str, yours: str, reason: str = "") -> list[dict[str, str]]:
    return [{"section": "Section", "subcategory": "Use case", "entry": "entry", "kind": kind, "my_verdict": mine, "your_verdict": yours, "reason": reason}]


@pytest.mark.parametrize(
    ("kind", "accept", "reject", "choices"),
    [
        ("listed", "keep", "remove", ["Keep", "Remove", "Park"]),
        ("candidate", "add", "reject", ["Add", "Reject", "Park"]),
        ("structure", "restructure", "reject", ["Restructure", "Park", "Reject"]),
    ],
)
def test_parked_rows_keep_their_choices_and_feedback_after_reload(page: Page, open_preview: Callable[..., Locator], kind: str, accept: str, reject: str, choices: list[str]) -> None:
    row = open_preview(kind, "park")
    buttons = row.get_by_role("button")
    counts = page.locator("#counts")
    expect(buttons).to_have_text(choices)
    assert copy_feedback(page) == []

    row.get_by_role("button", name=accept).click()
    expect(buttons).to_have_text(choices)
    expect(counts).to_contain_text("1 verdicts flipped")
    page.reload()
    expect(buttons).to_have_text(choices)
    expect(row.get_by_role("button", name=accept)).to_have_class(SELECTED)
    expect(counts).to_contain_text("1 verdicts flipped")
    assert copy_feedback(page) == feedback(kind, "park", accept)

    row.get_by_role("button", name=reject).click()
    assert copy_feedback(page) == feedback(kind, "park", reject)

    row.get_by_role("button", name="park").click()
    expect(buttons).to_have_text(choices)
    expect(counts).to_contain_text("0 verdicts flipped")
    assert copy_feedback(page) == []


@pytest.mark.parametrize(("kind", "verdict"), [("listed", "keep"), ("listed", "remove"), ("candidate", "add"), ("candidate", "reject"), ("structure", "restructure"), ("structure", "reject")])
def test_existing_verdicts_can_be_parked_without_losing_kind(page: Page, open_preview: Callable[..., Locator], kind: str, verdict: str) -> None:
    row = open_preview(kind, verdict)
    expect(row.get_by_role("button", name=verdict)).to_have_class(SELECTED)
    assert copy_feedback(page) == []

    row.get_by_role("button", name="park").click()
    assert copy_feedback(page) == feedback(kind, verdict, "park")
    page.reload()
    assert copy_feedback(page) == feedback(kind, verdict, "park")


def test_comment_only_feedback_preserves_parked_kind_and_clears_highlight(page: Page, open_preview: Callable[..., Locator]) -> None:
    row = open_preview("candidate", "park")
    comment = row.get_by_role("textbox")

    comment.fill("  Need evidence  ")
    expect(row).to_have_class(CHANGED)
    assert copy_feedback(page) == feedback("candidate", "park", "park", "Need evidence")

    comment.fill("")
    expect(row).not_to_have_class(CHANGED)
    assert copy_feedback(page) == []


def test_source_column_is_absent_without_sources(page: Page, open_preview: Callable[..., Locator]) -> None:
    row = open_preview("candidate", "add")
    expect(row).to_contain_text("Review reason")
    expect(page.get_by_role("columnheader", name="Source")).to_have_count(0)


def test_source_column_shows_when_a_row_has_a_source(page: Page, open_preview: Callable[..., Locator]) -> None:
    row = open_preview("candidate", "add", source="Starred engine")
    expect(page.get_by_role("columnheader", name="Source")).to_be_visible()
    expect(row.get_by_role("cell", name="Starred engine")).to_be_visible()


def test_a_rehomed_entry_keeps_a_separate_verdict_in_each_subcategory(page: Page) -> None:
    old = ["entry", "", "1,000", "listed", "remove", "Moves to New"]
    new = ["entry", "", "1,000", "candidate", "add", "Moved from Old"]
    load(page, [["Section", "Old — split", [old]], ["Section", "New", [new]]])
    old_row = page.locator("tr", has_text="Moves to New")
    new_row = page.locator("tr", has_text="Moved from Old")

    new_row.get_by_role("button", name="reject").click()
    new_row.get_by_role("textbox").fill("Stay in Old")

    expect(old_row.get_by_role("button", name="remove")).to_have_class(SELECTED)
    expect(old_row).not_to_have_class(CHANGED)
    expect(new_row).to_have_class(CHANGED)
    expect(page.locator("#counts")).to_contain_text("1 verdicts flipped")
    assert copy_feedback(page) == [{"section": "Section", "subcategory": "New", "entry": "entry", "kind": "candidate", "my_verdict": "add", "your_verdict": "reject", "reason": "Stay in Old"}]


def test_a_group_note_may_contain_its_own_dash(page: Page) -> None:
    load(page, [["Section", "Use case — split — or keep", [["entry", "", "—", "listed", "keep", "Reason"]]]])
    expect(page.get_by_role("heading", level=3)).to_have_text("Use case — split — or keep")


def test_fields_show_as_plain_text(page: Page) -> None:
    load(page, [["<b>Section</b>", "<b>Use case</b> — <b>note</b>", [["<b>entry</b>", "", "<b>1,000</b>", "candidate", "add", "Needs a <section> name &amp; a link", "<b>source</b>"]]]])
    expect(page.get_by_role("heading", level=2)).to_have_text("<b>Section</b>")
    expect(page.get_by_role("heading", level=3)).to_have_text("<b>Use case</b> — <b>note</b>")
    expect(page.locator("td.name")).to_have_text("<b>entry</b>")
    expect(page.locator("td.dl")).to_have_text("<b>1,000</b>")
    expect(page.locator("td.reason")).to_have_text("Needs a <section> name &amp; a link")
    expect(page.locator("td.source")).to_have_text("<b>source</b>")


@pytest.mark.parametrize(
    ("source", "links"),
    [
        ("https://docs.example.com/guide/start", ["https://docs.example.com/guide/start"]),
        ("starred: owner/repo.py, other/repo", ["https://github.com/owner/repo.py", "https://github.com/other/repo"]),
        ("Named by https://example.com/?a=1&b=2, https://example.com/start.", ["https://example.com/?a=1&b=2", "https://example.com/start"]),
        ("docs.example.com/guide", []),
    ],
)
def test_sources_link_to_pages_and_repos(page: Page, open_preview: Callable[..., Locator], source: str, links: list[str]) -> None:
    open_preview("candidate", "add", source=source)
    cell = page.locator("td.source")
    expect(cell).to_have_text(source)
    assert cell.get_by_role("link").evaluate_all("links => links.map(link => link.href)") == links
