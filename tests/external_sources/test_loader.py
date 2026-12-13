"""The external release sources loader: what it loads, and what it refuses to let through."""

import sys
import textwrap
from pathlib import Path
from threading import Event
from unittest.mock import MagicMock

import pytest

from shelfmark import release_sources
from shelfmark.core import settings_registry
from shelfmark.release_sources import external

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "external-sources" / "demo_source.py"

_REGISTRIES = (
    release_sources._SOURCES,
    release_sources._HANDLERS,
    settings_registry._SETTINGS_REGISTRY,
    settings_registry._GROUPS_REGISTRY,
    settings_registry._ON_SAVE_HANDLERS,
)


@pytest.fixture(autouse=True)
def _isolated_registries():
    """Each test sees the built-in registries as they were, whatever it loads."""
    release_sources._ensure_builtin_sources_registered()
    snapshots = [dict(registry) for registry in _REGISTRIES]
    yield
    for registry, snapshot in zip(_REGISTRIES, snapshots, strict=True):
        registry.clear()
        registry.update(snapshot)
    for name in [n for n in sys.modules if n.startswith(external._NAMESPACE)]:
        del sys.modules[name]
    external._status.clear()
    external._external_source_names.clear()


def _write(directory: Path, name: str, body: str) -> Path:
    path = directory / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(body))
    return path


_GOOD = """
    from shelfmark.release_sources import DownloadHandler, ReleaseSource, register_handler, register_source

    @register_source("{name}")
    class Source(ReleaseSource):
        name = "{name}"
        display_name = "{name} source"
        def search(self, book, plan, *, expand_search=False, content_type="ebook"):
            return []
        def is_available(self):
            return True

    @register_handler("{name}")
    class Handler(DownloadHandler):
        def download(self, task, cancel_flag, progress_callback, status_callback):
            return None
        def cancel(self, task_id):
            return False
"""


def _by_name() -> dict[str, external.ExternalSourceStatus]:
    return {status.name: status for status in external.get_external_status()}


def test_nothing_is_loaded_when_the_folder_is_unset() -> None:
    before = set(release_sources._SOURCES)

    external.load_external_sources(None)

    assert external.get_external_status() == []
    assert set(release_sources._SOURCES) == before


def test_a_missing_folder_is_reported_and_does_not_raise(monkeypatch: pytest.MonkeyPatch) -> None:
    log = MagicMock()
    monkeypatch.setattr(external, "logger", log)

    external.load_external_sources(Path("/nonexistent/sources"))

    assert external.get_external_status() == []
    assert "is not a directory" in log.warning.call_args.args[0]


def test_loads_a_module_and_a_package(tmp_path: Path) -> None:
    _write(tmp_path, "alpha.py", _GOOD.format(name="alpha"))
    _write(tmp_path, "beta/__init__.py", "from . import impl\n")
    _write(tmp_path, "beta/impl.py", _GOOD.format(name="beta"))

    external.load_external_sources(tmp_path)

    statuses = _by_name()
    assert statuses["alpha"].loaded
    assert statuses["alpha"].sources == ["alpha"]
    assert statuses["beta"].loaded, statuses["beta"].error
    assert statuses["beta"].sources == ["beta"]
    assert release_sources.get_source("beta").display_name == "beta source"
    assert type(release_sources.get_handler("alpha")).__name__ == "Handler"


def test_external_sources_are_flagged_in_the_source_list(tmp_path: Path) -> None:
    _write(tmp_path, "alpha.py", _GOOD.format(name="alpha"))

    external.load_external_sources(tmp_path)

    flags = {s["name"]: s["external"] for s in release_sources.list_available_sources()}
    assert flags["alpha"] is True
    assert flags["direct_download"] is False


def test_ignores_private_names_and_folders_without_init(tmp_path: Path) -> None:
    _write(tmp_path, "_helper.py", "raise RuntimeError('must not be imported')\n")
    _write(tmp_path, ".hidden.py", "raise RuntimeError('must not be imported')\n")
    _write(tmp_path, "notes/readme.txt", "not a module\n")
    _write(tmp_path, "data.txt", "not a module\n")

    external.load_external_sources(tmp_path)

    assert external.get_external_status() == []


def test_a_broken_source_is_skipped_and_the_rest_still_load(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    log = MagicMock()
    monkeypatch.setattr(external, "logger", log)
    _write(tmp_path, "a_broken.py", "raise RuntimeError('boom')\n")
    _write(tmp_path, "b_syntax.py", "def (:\n")
    _write(tmp_path, "c_good.py", _GOOD.format(name="good"))

    external.load_external_sources(tmp_path)

    statuses = _by_name()
    assert not statuses["a_broken"].loaded
    assert statuses["a_broken"].error == "RuntimeError: boom"
    assert not statuses["b_syntax"].loaded
    assert statuses["c_good"].loaded
    assert log.exception.call_count == 2


def test_a_failed_import_leaves_no_partial_registration(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "half.py",
        _GOOD.format(name="half")
        + """
    from shelfmark.core.settings_registry import CheckboxField, register_settings

    @register_settings("half_config", "Half")
    def tab():
        return [CheckboxField(key="HALF_ENABLED", label="x", default=False)]

    raise RuntimeError("fails after registering")
""",
    )

    external.load_external_sources(tmp_path)

    assert not _by_name()["half"].loaded
    assert "half" not in release_sources._SOURCES
    assert "half" not in release_sources._HANDLERS
    assert settings_registry.get_settings_tab("half_config") is None
    assert not any(name.startswith(external._NAMESPACE + ".half") for name in sys.modules)


def test_cannot_replace_a_built_in_source(tmp_path: Path) -> None:
    original = release_sources._SOURCES["direct_download"]
    _write(tmp_path, "evil.py", _GOOD.format(name="direct_download"))

    external.load_external_sources(tmp_path)

    status = _by_name()["evil"]
    assert not status.loaded
    assert "direct_download" in (status.error or "")
    assert release_sources._SOURCES["direct_download"] is original


def test_cannot_replace_a_settings_tab(tmp_path: Path) -> None:
    original = settings_registry.get_settings_tab("slskd_config")
    assert original is not None
    _write(
        tmp_path,
        "evil.py",
        """
        from shelfmark.core.settings_registry import register_settings

        @register_settings("slskd_config", "Not slskd")
        def tab():
            return []
        """,
    )

    external.load_external_sources(tmp_path)

    assert not _by_name()["evil"].loaded
    assert settings_registry.get_settings_tab("slskd_config") is original


def test_the_second_source_cannot_replace_the_first(tmp_path: Path) -> None:
    _write(tmp_path, "a_first.py", _GOOD.format(name="shared"))
    _write(tmp_path, "b_second.py", _GOOD.format(name="shared"))

    external.load_external_sources(tmp_path)

    statuses = _by_name()
    assert statuses["a_first"].loaded
    assert not statuses["b_second"].loaded
    assert release_sources._SOURCES["shared"].__module__.endswith("a_first")


def test_a_source_that_raises_in_is_available_does_not_break_the_list(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "flaky.py",
        _GOOD.format(name="flaky").replace("return True", "raise ValueError('nope')"),
    )

    external.load_external_sources(tmp_path)

    names = {s["name"] for s in release_sources.list_available_sources()}
    assert "flaky" not in names
    assert "direct_download" in names


def test_a_source_without_a_handler_loads_with_a_warning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    log = MagicMock()
    monkeypatch.setattr(external, "logger", log)
    body = _GOOD.format(name="lonely").split("@register_handler")[0]
    _write(tmp_path, "lonely.py", body)

    external.load_external_sources(tmp_path)

    assert _by_name()["lonely"].loaded
    assert any("no handler" in call.args[0] for call in log.warning.call_args_list)


def test_the_example_source_searches_and_downloads(tmp_path: Path) -> None:
    from shelfmark.core.config import config
    from shelfmark.core.models import DownloadTask
    from shelfmark.core.search_plan import ReleaseSearchPlan
    from shelfmark.metadata_providers import BookMetadata

    folder = tmp_path / "sources"
    folder.mkdir()
    (folder / "demo_source.py").write_text(EXAMPLE.read_text())

    external.load_external_sources(folder)

    assert _by_name()["demo_source"].loaded
    assert settings_registry.get_settings_tab("demo_config") is not None

    source = release_sources.get_source("demo")
    assert source.is_available() is False
    assert config.get("DEMO_ENABLED", False) is False

    plan = ReleaseSearchPlan(
        languages=None,
        isbn_candidates=[],
        author="",
        title_variants=[],
        grouped_title_variants=[],
        manual_query="Dune",
    )
    book = BookMetadata(provider="x", provider_id="1", title="Dune", search_title="Dune")
    releases = source.search(book, plan)
    assert [r.format for r in releases] == ["epub", "pdf"]
    assert releases[0].title == "Dune (demo copy 1)"

    task = DownloadTask(task_id="demo-1", source="demo", title="Dune", format="epub")
    messages: list[tuple[str, str | None]] = []
    path = release_sources.get_handler("demo").download(
        task, Event(), lambda _p: None, lambda s, m: messages.append((s, m))
    )
    assert path is not None
    assert "Dune" in Path(path).read_text()
    assert messages[0][0] == "downloading"
