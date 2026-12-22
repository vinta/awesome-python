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
