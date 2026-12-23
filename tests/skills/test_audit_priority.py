import subprocess

import audit_priority as module
import pytest

README = """\
# Awesome Python

## Projects

**Storage**

### Database

- [tinydb](https://github.com/msiemens/tinydb) - A document database.

### Database Drivers

- [psycopg](https://github.com/psycopg/psycopg) - A PostgreSQL driver.

**Developer Tools**

### Testing

- [pytest](https://github.com/pytest-dev/pytest) - A testing framework.

## Contributing
"""
REGISTER = "# Audit Log\n\n## Last Audited\n\n"


class Repo:
    """A throwaway git repo with the two files the script reads. Each commit lands one day after the last."""

    def __init__(self, root, monkeypatch, capsys):
        self.root = root
        self.monkeypatch = monkeypatch
        self.capsys = capsys
        self.day = 0
        self.register = root / "docs/audit-logs.md"
        self.register.parent.mkdir()
        self.register.write_text(REGISTER)
        self.git("init", "-q", "-b", "master")
        self.commit("docs: start the shortlist", README)

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.root), *args], capture_output=True, text=True, check=True).stdout.strip()

    def next_day(self):
        self.day += 1
        for role in ("AUTHOR", "COMMITTER"):
            self.monkeypatch.setenv(f"GIT_{role}_DATE", f"2026-01-{self.day:02d}T12:00:00+0000")

    def commit(self, subject, readme=None):
        self.next_day()
        if readme:
            (self.root / "README.md").write_text(readme)
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", subject)

    def merge(self, branch):
        self.next_day()
        self.git("merge", "-q", "--no-ff", "-m", f"Merge branch '{branch}'", branch)

    def rank(self):
        """Return the changed sections, the unchanged ones, and the orphaned subjects, as printed."""
        module.entries_at.cache_clear()
        module.main()
        blocks = self.capsys.readouterr().out.strip().split("\n\n")
        changed, unchanged, orphaned = [[" ".join(line.split()) for line in block.splitlines()[1:]] for block in [*blocks, ""][:3]]
        return changed, unchanged, orphaned


@pytest.fixture
def repo(tmp_path, monkeypatch, capsys):
    # Ignore the developer's git config, such as commit signing, and work without one, as in CI.
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for role in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{role}_NAME", "Test")
        monkeypatch.setenv(f"GIT_{role}_EMAIL", "test@example.com")
    repo = Repo(tmp_path, monkeypatch, capsys)
    monkeypatch.setattr(module, "ROOT", tmp_path)
    monkeypatch.setattr(module, "REFORM", repo.git("rev-parse", "HEAD"))
    return repo


def sections(rows):
    return [row.split(" [")[0] for row in rows]


def test_never_audited_sections_come_before_the_oldest_audits(repo):
    repo.commit("audit: sweep Testing")
    repo.commit("audit: sweep Database Drivers, drop nothing")
    changed, unchanged, _ = repo.rank()
    assert changed == []
    assert sections(unchanged) == ["Database", "Testing", "Database Drivers"]
    assert unchanged[0] == "Database [Storage] last never"
    assert unchanged[1].startswith("Testing [Developer Tools] last 2026-01-02")


@pytest.mark.parametrize("subject", ["audit: sweep Testing", "prune: sweep Testing to the shortlist cap", "style: audit Testing"])
def test_audit_subjects_date_a_section(repo, subject):
    repo.commit(subject)
    assert "2026-01-02" in repo.rank()[1][-1]


def test_other_commits_do_not_date_a_section(repo):
    repo.commit("docs: describe audit: sweep Testing")
    assert all(row.endswith("last never") for row in repo.rank()[1])


def test_group_subject_dates_every_section_in_the_group(repo):
    repo.commit("audit: sweep Storage")
    unchanged = repo.rank()[1]
    assert [row for row in unchanged if "2026-01-02" in row] == [row for row in unchanged if "[Storage]" in row]


def test_sections_with_the_most_entry_changes_come_first(repo):
    repo.commit("audit: sweep Storage")
    repo.commit("audit: sweep Testing")
    readme = README.replace("- [pytest]", "- [tox](https://github.com/tox-dev/tox) - A test runner.\n- [pytest]")
    readme = readme.replace("- [psycopg](https://github.com/psycopg/psycopg) - A PostgreSQL driver.", "- [asyncpg](https://github.com/MagicStack/asyncpg) - An async PostgreSQL driver.")
    repo.commit("feat: swap drivers and add tox", readme)
    changed, unchanged, _ = repo.rank()
    assert sections(changed) == ["Database Drivers", "Testing"]
    assert changed[0].endswith("+asyncpg -psycopg")
    assert changed[1].endswith("+tox")
    assert sections(unchanged) == ["Database"]


@pytest.mark.parametrize(("old", "new"), [("[tinydb]", "[TinyDB-next]"), ("msiemens/tinydb", "tinydb-org/tinydb")])
def test_rename_or_link_fix_is_not_an_entry_change(repo, old, new):
    repo.commit("audit: sweep Database")
    repo.commit("fix: update the tinydb entry", README.replace(old, new))
    assert repo.rank()[0] == []


def test_later_commits_on_a_merged_audit_branch_count_as_audited(repo):
    repo.git("checkout", "-q", "-b", "audit/testing")
    repo.commit("audit: sweep Testing")
    repo.commit("feat: add tox to Testing", README.replace("- [pytest]", "- [tox](https://github.com/tox-dev/tox) - A test runner.\n- [pytest]"))
    repo.git("checkout", "-q", "master")
    repo.merge("audit/testing")
    assert repo.rank()[0] == []


@pytest.mark.parametrize("committed", [True, False])
def test_register_line_dates_a_section_audited_without_changes(repo, committed):
    repo.commit("audit: sweep Testing")
    repo.register.write_text(REGISTER + "- Testing -- 2026-01-03, no changes.\n")
    if committed:
        repo.commit("docs: record the Testing audit")
    assert "Testing [Developer Tools] last 2026-01-03" in repo.rank()[1][-1]


def test_audit_newer_than_the_register_line_wins(repo):
    repo.register.write_text(REGISTER + "- Testing -- 2026-01-02, no changes.\n")
    repo.commit("docs: record the Testing audit")
    repo.commit("audit: sweep Testing")
    assert "last 2026-01-03" in repo.rank()[1][-1]


def test_audit_of_a_renamed_section_is_reported(repo):
    repo.commit("audit: sweep Build Tools")
    assert repo.rank()[2] == ["audit: sweep Build Tools"]
