import urllib.error
import zlib
from email.message import Message

import import_counts as module
import pytest

SHARDS = 4096


@pytest.fixture
def run(monkeypatch, capsys):
    """Run the script against a fake index and fake PyPI metadata, and return its output lines."""

    def run(*args, importers, requires, big=None):
        pages = {f"{module.API}/manifest.json": {"built": "2026-12-21", "idx_shards": SHARDS, "big": big or {}}}
        for name, rows in importers.items():
            index = {name: {"total": len(rows), "rows": [[project, "1.0", downloads, 1, []] for project, downloads in rows]}}
            crc = zlib.crc32(name.encode())
            if big and name in big:
                pages[f"{module.API}/big/{name}/{crc % big[name]}.json"] = index
            else:
                pages[f"{module.API}/idx/{crc % SHARDS:03x}.json"] = {name: index}
        for project, specs in requires.items():
            pages[f"https://pypi.org/pypi/{project}/json"] = specs if isinstance(specs, int) else {"info": {"requires_dist": specs}}

        def fetch(url):
            page = pages.get(url, {})
            if isinstance(page, int):  # an HTTP error status
                raise urllib.error.HTTPError(url, page, "", Message(), None)
            return page

        monkeypatch.setattr(module, "fetch", fetch)
        monkeypatch.setattr(module.sys, "argv", ["import_counts.py", *args])
        module.main()
        return capsys.readouterr().out.splitlines()[1:]

    return run


def test_importers_are_grouped_by_how_they_depend_on_the_package(run):
    out = run(
        "socketio=Python-SocketIO",
        importers={"socketio": [("daytona", 3000), ("locust", 2000), ("pympler", 1500), ("nicegui", 900)]},
        requires={
            "daytona": ['python-socketio[client]>=5; extra == "v0-sdk"'],
            "locust": ["python-socketio-extras>=1", "Python_SocketIO[client]>=5.13.0"],
            "pympler": None,
            "nicegui": ['python-socketio>=5; extra == "all"', 'python-socketio>=5; python_version >= "3.10"'],
        },
    )
    assert out == ["socketio\t4", "  optional: daytona 3,000", "  required: locust 2,000, nicegui 900", "  undeclared: pympler 1,500"]


def test_package_defaults_to_the_module_name(run):
    assert run("typer", importers={"typer": [("ray", 10)]}, requires={"ray": ["typer"]}) == ["typer\t1", "  required: ray 10"]


def test_package_with_a_longer_name_does_not_count_as_a_dependency(run):
    assert run("typer", importers={"typer": [("ray", 10)]}, requires={"ray": ["typer-slim"]}) == ["typer\t1", "  undeclared: ray 10"]


def test_module_with_its_own_index_folder(run):
    out = run("typer", importers={"typer": [("ray", 10)]}, requires={"ray": ["typer"]}, big={"typer": 16})
    assert out == ["typer\t1", "  required: ray 10"]


def test_only_the_most_downloaded_importers_are_checked(run):
    rows = [(f"project-{i}", 1000 - i) for i in range(module.TOP + 1)]
    out = run("typer", importers={"typer": rows}, requires={project: ["typer"] for project, _ in rows})
    assert out[0] == f"typer\t{module.TOP + 1}"
    assert f"project-{module.TOP - 1} " in out[1]
    assert f"project-{module.TOP} " not in out[1]


def test_module_nobody_imports(run):
    assert run("nosuchmodule", importers={}, requires={}) == ["nosuchmodule\t0"]


def test_importer_removed_from_pypi(run):
    assert run("typer", importers={"typer": [("gone", 10)]}, requires={"gone": 404}) == ["typer\t1", "  not on PyPI: gone 10"]


def test_pypi_outage_is_not_read_as_a_removed_project(run):
    with pytest.raises(urllib.error.HTTPError):
        run("typer", importers={"typer": [("ray", 10)]}, requires={"ray": 503})
