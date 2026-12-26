import json
from datetime import UTC, datetime, timedelta

import pytest
import scan_github_stars as module


@pytest.fixture
def scan(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(module, "LEDGER", tmp_path / "starred-scan.tsv")
    monkeypatch.setattr(module, "listed_repos", lambda: {"example/listed"})
    module.LEDGER.write_text("repo\tdate\treason\n")
    now = datetime.now(UTC)
    star = {
        "full_name": "Example/Project",
        "owner": {"login": "Example"},
        "archived": False,
        "last_commit": now.isoformat(),
        "created_at": (now - timedelta(days=100)).isoformat(),
        "language": "Python",
        "stargazers_count": 100,
        "topics": [],
        "description": "A candidate",
    }

    def run(*args, stars=None):
        monkeypatch.setattr(module.sys, "argv", ["scan_github_stars.py", *args])
        monkeypatch.setattr(module, "gh", lambda *args: "maintainer" if args[1] == "user" else "\n".join(json.dumps(s) for s in (stars or [star])))
        monkeypatch.setattr(module, "last_commits", lambda repos: {s["full_name"]: s["last_commit"] for s in (stars or [star])})
        module.main()
        return capsys.readouterr()

    return module, star, run


def test_full_review_can_park_a_previous_verdict(scan):
    module, _, run = scan
    history = "repo\tdate\treason\nExample/Project\t2026-10-16\trejected: no matching use case\n"
    module.LEDGER.write_text(history)

    assert "Example/Project" not in run().out
    assert "2026-10-16: rejected: no matching use case" in run("--full").out

    parked_history = history + "example/project\t2026-10-16\tparked\n"
    module.LEDGER.write_text(parked_history)

    assert "Example/Project" in run().out
    assert module.LEDGER.read_text() == parked_history


def test_later_decision_on_same_day_excludes_parked_repo(scan):
    module, _, run = scan
    history = "repo\tdate\treason\nexample/project\t2026-10-16\tparked\n"
    module.LEDGER.write_text(history)
    assert "Example/Project" in run().out

    module.LEDGER.write_text(history + "EXAMPLE/PROJECT\t2026-10-16\tstill no use case\n")

    assert "Example/Project" not in run().out
    assert "still no use case" in run("--full").out


def test_unstarred_repos_are_pruned_from_ledger(scan):
    module, _, run = scan
    kept = "repo\tdate\treason\nexample/project\t2026-10-16\tno use case\n"
    module.LEDGER.write_text(kept + "gone/repo\t2026-10-16\tno use case\ngone/repo\t2026-10-17\tparked\n")

    assert "pruned 2" in run().err
    assert module.LEDGER.read_text() == kept


def test_ledger_rows_keyed_by_github_url(scan):
    module, _, run = scan
    kept = "url\tdate\treason\nhttps://github.com/Example/Project\t2026-10-16\tno use case\n"
    module.LEDGER.write_text(kept + "https://github.com/gone/repo\t2026-10-16\tno use case\n")

    result = run()
    assert "Example/Project" not in result.out
    assert "pruned 1" in result.err
    assert module.LEDGER.read_text() == kept


def test_parking_keeps_other_exclusions(scan):
    module, star, run = scan
    now = datetime.now(UTC)
    changes = [
        {"full_name": "example/listed"},
        {"owner": {"login": "maintainer"}},
        {"archived": True},
        {"last_commit": (now - timedelta(days=400)).isoformat()},
        {"created_at": now.isoformat()},
    ]
    for change in changes:
        candidate = star | change
        module.LEDGER.write_text(f"repo\tdate\treason\n{candidate['full_name']}\t2026-10-16\tparked\n")
        assert candidate["full_name"] not in run(stars=[candidate]).out


def test_a_missing_repo_keeps_the_other_commit_dates(monkeypatch):
    data = {"repo_0": {"defaultBranchRef": {"target": {"committedDate": "2026-10-16T00:00:00Z"}}}, "repo_1": None}
    # As gh does when one repo of a query is gone: exit 1, with the others on stdout.
    result = module.subprocess.CompletedProcess([], 1, stdout=json.dumps({"data": data, "errors": [{"type": "NOT_FOUND"}]}))

    def run(*args, check=False, **kwargs):
        if check:
            result.check_returncode()
        return result

    monkeypatch.setattr(module.subprocess, "run", run)

    assert module.last_commits(["example/project", "example/gone"]) == {"example/project": "2026-10-16T00:00:00Z"}
