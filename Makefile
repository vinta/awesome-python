-include .env
export

install:
	uv sync --locked
	uv run playwright install --only-shell chromium

.PHONY: fetch fetch_github_stars fetch_pypi_downloads
fetch:
	$(MAKE) -j2 fetch_github_stars fetch_pypi_downloads

fetch_github_stars:
	uv run python website/fetch_github_stars.py

fetch_pypi_downloads:
	uv run python website/fetch_pypi_downloads_via_clickpy.py

test: test-python test-browser

test-python:
	uv run pytest -v

test-browser:
	uv run pytest -m browser -v

lint:
	uv run ruff check .

format:
	uv run ruff format .

typecheck:
	uv run ty check website tests

build:
	uv run --no-sync python website/build.py

preview: build
	uv run watchfiles \
		'uv run --no-sync python website/build.py' \
		README.md website/templates website/static website/data & \
	trap "kill $$!; wait" EXIT; trap exit INT; \
	uv run python -m http.server -b 127.0.0.1 -d website/output/ 8000
