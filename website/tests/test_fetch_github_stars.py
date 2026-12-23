"""Tests for fetch_github_stars module."""

import json
from datetime import UTC, datetime

import httpx2

from fetch_github_stars import (
    build_graphql_query,
    extract_github_repos,
    parse_graphql_response,
)


class TestExtractGithubRepos:
    def test_extracts_owner_repo_from_github_url(self):
        readme = "* [requests](https://github.com/psf/requests) - HTTP lib."
        result = extract_github_repos(readme)
        assert result == {"psf/requests"}

    def test_multiple_repos(self):
        readme = "* [requests](https://github.com/psf/requests) - HTTP.\n* [flask](https://github.com/pallets/flask) - Micro."
        result = extract_github_repos(readme)
        assert result == {"psf/requests", "pallets/flask"}

    def test_deduplicates(self):
        readme = "* [a](https://github.com/org/repo) - A.\n* [b](https://github.com/org/repo) - B."
        result = extract_github_repos(readme)
        assert result == {"org/repo"}

    def test_strips_fragment(self):
        readme = "* [lib](https://github.com/org/repo#section) - Lib."
        result = extract_github_repos(readme)
        assert result == {"org/repo"}


class TestBuildGraphqlQuery:
    def test_single_repo(self):
        query = build_graphql_query(["psf/requests"])
        assert "repository" in query
        assert 'owner: "psf"' in query
        assert 'name: "requests"' in query
        assert "stargazerCount" in query

    def test_multiple_repos_use_aliases(self):
        query = build_graphql_query(["psf/requests", "pallets/flask"])
        assert "repo_0:" in query
        assert "repo_1:" in query

    def test_empty_list(self):
        query = build_graphql_query([])
        assert query == ""

    def test_skips_repos_with_quotes_in_name(self):
        query = build_graphql_query(['org/"bad"'])
        assert query == ""

    def test_skips_only_bad_repos(self):
        query = build_graphql_query(["good/repo", 'bad/"repo"'])
        assert "good" in query
        assert "bad" not in query

    def test_skips_graphql_injection_in_owner(self):
        query = build_graphql_query(['org"){evil}/repo'])
        assert query == ""

    def test_skips_graphql_injection_in_name(self):
        query = build_graphql_query(['org/repo"){evil}'])
        assert query == ""

    def test_skips_owner_starting_with_hyphen(self):
        query = build_graphql_query(["-bad/repo"])
        assert query == ""

    def test_skips_owner_starting_with_dot(self):
        query = build_graphql_query([".bad/repo"])
        assert query == ""

    def test_skips_repo_starting_with_dot(self):
        query = build_graphql_query(["org/.hidden"])
        assert query == ""

    def test_allows_repo_with_dots_and_underscores(self):
        query = build_graphql_query(["org/my_repo.py"])
        assert 'name: "my_repo.py"' in query

    def test_allows_hyphenated_owner(self):
        query = build_graphql_query(["my-org/repo"])
        assert 'owner: "my-org"' in query

    def test_skips_owner_with_underscore(self):
        query = build_graphql_query(["bad_owner/repo"])
        assert query == ""


class TestParseGraphqlResponse:
    def test_parses_star_count_and_owner(self):
        data = {
            "repo_0": {
                "stargazerCount": 52467,
                "owner": {"login": "psf"},
            }
        }
        repos = ["psf/requests"]
        result = parse_graphql_response(data, repos)
        assert result["psf/requests"]["stars"] == 52467
        assert result["psf/requests"]["owner"] == "psf"

    def test_skips_null_repos(self):
        data = {"repo_0": None}
        repos = ["deleted/repo"]
        result = parse_graphql_response(data, repos)
        assert result == {}

    def test_handles_missing_owner(self):
        data = {"repo_0": {"stargazerCount": 100}}
        repos = ["org/repo"]
        result = parse_graphql_response(data, repos)
        assert result["org/repo"]["owner"] == ""

    def test_multiple_repos(self):
        data = {
            "repo_0": {"stargazerCount": 100, "owner": {"login": "a"}},
            "repo_1": {"stargazerCount": 200, "owner": {"login": "b"}},
        }
        repos = ["a/x", "b/y"]
        result = parse_graphql_response(data, repos)
        assert len(result) == 2
        assert result["a/x"]["stars"] == 100
        assert result["b/y"]["stars"] == 200

    def test_extracts_last_commit_at(self):
        data = {
            "repo_0": {
                "stargazerCount": 100,
                "owner": {"login": "org"},
                "defaultBranchRef": {"target": {"committedDate": "2025-06-01T00:00:00Z"}},
            }
        }
        repos = ["org/repo"]
        result = parse_graphql_response(data, repos)
        assert result["org/repo"]["last_commit_at"] == "2025-06-01T00:00:00Z"

    def test_missing_default_branch_ref(self):
        data = {"repo_0": {"stargazerCount": 50, "owner": {"login": "org"}}}
        repos = ["org/repo"]
        result = parse_graphql_response(data, repos)
        assert result["org/repo"]["last_commit_at"] == ""


class TestMain:
    """Verify the star data available to the deploy after a fetch."""

    def _run(self, tmp_path, monkeypatch, *responses, cache=None):
        from unittest.mock import MagicMock

        from fetch_github_stars import main

        readme = tmp_path / "README.md"
        readme.write_text("* [req](https://github.com/psf/requests) - HTTP.\n")
        monkeypatch.setattr("fetch_github_stars.README_PATH", readme)
        data_dir = tmp_path / "data"
        cache_file = data_dir / "github_stars.json"
        data_dir.mkdir()
        if cache is not None:
            cache_file.write_text(json.dumps(cache), encoding="utf-8")
        monkeypatch.setattr("fetch_github_stars.CACHE_FILE", cache_file)
        monkeypatch.setenv("GITHUB_TOKEN", "fake-token")

        mock_client = MagicMock()
        mock_client.__enter__ = MagicMock(return_value=mock_client)
        mock_client.__exit__ = MagicMock(return_value=False)
        mock_client.post.side_effect = responses
        monkeypatch.setattr("fetch_github_stars.httpx2.Client", lambda **kwargs: mock_client)

        try:
            main()
        except SystemExit as exc:
            return cache_file, str(exc.code)
        return cache_file, ""

    def _http_502(self):
        from unittest.mock import MagicMock

        request = httpx2.Request("POST", "https://api.github.com/graphql")
        response = MagicMock()
        response.raise_for_status.side_effect = httpx2.HTTPStatusError("Bad Gateway", request=request, response=httpx2.Response(502, request=request))
        return response

    def test_writes_no_cache_file_when_nothing_was_fetched(self, tmp_path, monkeypatch):
        # An empty {} would pass the deploy workflow's "star data exists" check and ship a site with no stars
        cache_file, error = self._run(tmp_path, monkeypatch, self._http_502())
        assert "Bad Gateway" in error
        assert not cache_file.exists()

    def test_writes_no_cache_file_when_response_has_no_data(self, tmp_path, monkeypatch):
        from unittest.mock import MagicMock

        # GraphQL reports some failures, such as a primary rate limit, as a 200 with only an errors array
        response = MagicMock()
        response.json.return_value = {"errors": [{"type": "RATE_LIMITED", "message": "API rate limit exceeded"}]}
        cache_file, _ = self._run(tmp_path, monkeypatch, response)
        assert not cache_file.exists()

    def test_keeps_a_restored_cache(self, tmp_path, monkeypatch):
        restored = {"psf/requests": {"stars": 52000, "owner": "psf", "last_commit_at": "2025-01-01T00:00:00+00:00"}}
        cache_file, error = self._run(tmp_path, monkeypatch, self._http_502(), cache=restored)
        assert "Bad Gateway" in error
        assert json.loads(cache_file.read_text(encoding="utf-8")) == restored

    def _graphql_200(self, body):
        from unittest.mock import MagicMock

        response = MagicMock()
        response.json.return_value = body
        return response

    def test_rate_limited_200_fails_and_keeps_a_restored_cache(self, tmp_path, monkeypatch, capsys):
        restored = {"psf/requests": {"stars": 52000, "owner": "psf", "last_commit_at": "2025-01-01T00:00:00+00:00"}}
        response = self._graphql_200({"errors": [{"type": "RATE_LIMITED", "message": "API rate limit exceeded"}]})
        cache_file, error = self._run(tmp_path, monkeypatch, response, cache=restored)
        assert "rate limit exceeded" in error
        assert json.loads(cache_file.read_text(encoding="utf-8")) == restored
        assert "deleted/private/renamed" not in capsys.readouterr().out

    def test_bad_token_exits_with_a_clear_message(self, tmp_path, monkeypatch):
        response = httpx2.Response(401, request=httpx2.Request("POST", "https://api.github.com/graphql"))
        _, error = self._run(tmp_path, monkeypatch, response)
        assert "Invalid GITHUB_TOKEN" in error

    def test_null_data_fails_cleanly(self, tmp_path, monkeypatch):
        # A GraphQL execution error returns "data": null rather than leaving the key out
        response = self._graphql_200({"data": None, "errors": [{"message": "Something went wrong while executing your query."}]})
        cache_file, error = self._run(tmp_path, monkeypatch, response)
        assert "Something went wrong" in error
        assert not cache_file.exists()

    def test_keeps_completed_batch_when_next_batch_fails(self, tmp_path, monkeypatch):
        monkeypatch.setattr("fetch_github_stars.BATCH_SIZE", 1)
        first = self._graphql_200({"data": {"repo_0": {"stargazerCount": 10, "owner": {"login": "psf"}}}})
        cache_file, error = self._run(tmp_path, monkeypatch, first, self._http_502())
        assert "Bad Gateway" in error
        assert json.loads(cache_file.read_text(encoding="utf-8"))["psf/requests"]["stars"] == 10

    def test_all_null_repos_fail_without_creating_an_empty_cache(self, tmp_path, monkeypatch):
        response = self._graphql_200({"data": {"repo_0": None, "repo_1": None}})
        cache_file, error = self._run(tmp_path, monkeypatch, response)
        assert "no usable data" in error
        assert not cache_file.exists()

    def test_all_null_repos_fail_and_leave_restored_cache_intact(self, tmp_path, monkeypatch):
        restored = {"psf/requests": {"stars": 1}, "left/readme": {"stars": 3}}
        response = self._graphql_200({"data": {"repo_0": None, "repo_1": None}})
        cache_file, error = self._run(tmp_path, monkeypatch, response, cache=restored)
        assert "no usable data" in error
        assert json.loads(cache_file.read_text(encoding="utf-8")) == restored

    def test_empty_first_batch_does_not_prevent_later_fetches(self, tmp_path, monkeypatch):
        monkeypatch.setattr("fetch_github_stars.BATCH_SIZE", 1)
        first = self._graphql_200({"data": {"repo_0": None}})
        second = self._graphql_200({"data": {"repo_0": {"stargazerCount": 42, "owner": {"login": "vinta"}}}})
        cache_file, error = self._run(tmp_path, monkeypatch, first, second)
        assert not error
        assert json.loads(cache_file.read_text(encoding="utf-8"))["vinta/awesome-python"]["stars"] == 42

    def test_refreshes_stars_and_keeps_a_repo_missing_from_the_response(self, tmp_path, monkeypatch):
        cached = {"psf/requests": {"stars": 1, "fetched_at": datetime.now(UTC).isoformat()}, "vinta/awesome-python": {"stars": 2}, "left/readme": {"stars": 3}}
        response = self._graphql_200({"data": {"repo_0": {"stargazerCount": 10, "owner": {"login": "psf"}}, "repo_1": None}})
        cache_file, error = self._run(tmp_path, monkeypatch, response, cache=cached)
        assert not error
        assert {repo: entry["stars"] for repo, entry in json.loads(cache_file.read_text(encoding="utf-8")).items()} == {"psf/requests": 10, "vinta/awesome-python": 2}
