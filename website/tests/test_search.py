"""Exercise the project search input with a small table in Node."""

import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.skipif(shutil.which("node") is None, reason="node is required to run the project search script")
def test_project_search():
    script = Path(__file__).parents[1] / "static" / "main.js"
    runner = """
const assert = require("node:assert/strict");
const vm = require("node:vm");
const input = new EventTarget();
function project(name, tag) {
  return {
    name, cells: [{}],
    querySelector: () => ({ textContent: name }),
    querySelectorAll: () => [{ textContent: tag }],
    nextElementSibling: {
      classList: { contains: () => false },
      querySelectorAll: () => [],
    },
  };
}
const projects = [
  project("scrapy", "Web Scraping"),
  project("httpx", "HTTP Clients"),
  project("django", "Web Frameworks"),
  project("click", "CLI Development"),
  project("redis", "Python client for Redis"),
  project("jumpstarter", "Python client library"),
];
const document = {
  querySelector: selector => selector === ".search" ? input : null,
  querySelectorAll: selector => selector === ".table tbody tr.row" ? projects : [],
  addEventListener() {},
};
const location = new URL("https://example.com/categories/web/");
vm.runInNewContext(require("node:fs").readFileSync(0, "utf8"), {
  document, location, URLSearchParams,
  window: { location, matchMedia: () => ({}), addEventListener() {} },
  setTimeout: callback => callback(), clearTimeout() {},
});
function search(query) {
  input.value = query;
  input.dispatchEvent(new Event("input"));
  return projects.filter(row => !row.hidden).map(row => row.name);
}
assert.deepEqual(search("python web scraping library"), ["scrapy"]);
assert.deepEqual(search("web scraping libraries"), ["scrapy"]);
assert.deepEqual(search("Python HTTP Client Lib"), ["httpx"]);
assert.deepEqual(search("python web frameworks"), ["django"]);
assert.deepEqual(search("python client"), ["redis", "jumpstarter"]);
assert.deepEqual(search("python client library"), ["jumpstarter"]);
assert.deepEqual(search("python cli library"), ["click"]);
assert.deepEqual(search("python-scrapy"), []);
assert.deepEqual(search("python web scraping library?"), ["scrapy"]);
"""
    subprocess.run(["node", "-e", runner], input=script.read_text(encoding="utf-8"), text=True, check=True)


@pytest.mark.skipif(shutil.which("node") is None, reason="node is required to run the project search script")
def test_entry_anchor_reveals_filtered_row():
    script = Path(__file__).parents[1] / "static" / "main.js"
    runner = """
const assert = require("node:assert/strict");
const vm = require("node:vm");
const input = new EventTarget();
input.value = "requests";
let scrolled = 0;
const row = {
  hidden: true, cells: [{}], attrs: {},
  matches: selector => selector === "tr.row",
  querySelector: () => ({ textContent: "httpx" }),
  querySelectorAll: () => [{ textContent: "HTTP Clients" }],
  nextElementSibling: {
    textContent: "HTTP client",
    classList: { contains: name => name === "desc-row" },
    querySelectorAll: () => [],
    nextElementSibling: { querySelectorAll: () => [] },
  },
  classList: {
    contains: () => false,
    toggle(name, force) { this.open = force; },
  },
  setAttribute(name, value) { this.attrs[name] = value; },
  scrollIntoView() { scrolled++; },
};
const handlers = {};
const location = new URL("https://example.com/categories/http-clients/");
const document = {
  querySelector: selector => selector === ".search" ? input : null,
  querySelectorAll: selector => selector === ".table tbody tr.row" ? [row] : [],
  getElementById: id => id === "entry-httpx" ? row : null,
  addEventListener() {},
};
let timerCallback;
vm.runInNewContext(require("node:fs").readFileSync(0, "utf8"), {
  document, location, URLSearchParams, history: { replaceState() {} },
  window: {
    location, matchMedia: () => ({}),
    addEventListener: (name, fn) => { handlers[name] = fn; },
  },
  setTimeout: callback => { timerCallback = callback; return 1; },
  clearTimeout() { timerCallback = undefined; },
});
// A search is still debouncing when Back lands on the entry hash.
input.dispatchEvent(new Event("input"));
location.hash = "#entry-httpx";
handlers.hashchange();
assert.equal(input.value, "");
assert.equal(row.hidden, false);
assert.equal(row.attrs["aria-expanded"], "true");
assert.equal(scrolled, 1);
// The pending debounce must not re-hide the revealed entry.
assert.equal(timerCallback, undefined);
// Filter the entry out, clear the search, then go to its hash before the
// debounce fires: flushing the search unhides the row, but the browser
// already tried to scroll while it was hidden, so it still needs a scroll.
input.value = "requests";
input.dispatchEvent(new Event("input"));
timerCallback();
assert.equal(row.hidden, true);
input.value = "";
input.dispatchEvent(new Event("input"));
handlers.hashchange();
assert.equal(row.hidden, false);
assert.equal(row.attrs["aria-expanded"], "true");
assert.equal(scrolled, 2);
assert.equal(timerCallback, undefined);
// A settled search has hidden the entry, with no debounce pending.
input.value = "requests";
input.dispatchEvent(new Event("input"));
timerCallback();
assert.equal(row.hidden, true);
handlers.hashchange();
assert.equal(row.hidden, false);
assert.equal(scrolled, 3);
// A pending search would hide the still visible entry.
input.value = "requests";
input.dispatchEvent(new Event("input"));
handlers.hashchange();
assert.equal(row.hidden, false);
assert.equal(timerCallback, undefined);
assert.equal(scrolled, 4);
// Scrolling to an already visible entry would override the position Back restores.
handlers.hashchange();
assert.equal(scrolled, 4);
"""
    subprocess.run(["node", "-e", runner], input=script.read_text(encoding="utf-8"), text=True, check=True)
