"""Load release sources from a folder outside the repository (opt-in).

Set ``EXTERNAL_SOURCES_DIR`` to a folder and every ``*.py`` file or package in it is imported
once at startup, after the built-in sources. A source registers itself with the same
decorators the built-in ones use (``register_source``, ``register_handler``,
``register_settings``); see ``docs/dev/external-sources.md``.

This is code run with the app's permissions. The loader's job is limited to keeping a broken
or careless source from taking the app with it:

- an import that raises is logged and skipped, and what it had registered is rolled back;
- a source may not replace a built-in source, handler or settings tab, nor another source's.
"""

import sys
import types
from dataclasses import dataclass, field
from importlib import util
from typing import TYPE_CHECKING

from shelfmark.core import settings_registry
from shelfmark.core.logger import setup_logger

if TYPE_CHECKING:
    from pathlib import Path

logger = setup_logger(__name__)

_NAMESPACE = "shelfmark_external_sources"


@dataclass
class ExternalSourceStatus:
    """What happened when one entry of the external sources folder was loaded."""

    name: str
    path: str
    loaded: bool = False
    error: str | None = None
    sources: list[str] = field(default_factory=list)


_status: list[ExternalSourceStatus] = []
_external_source_names: set[str] = set()


def get_external_status() -> list[ExternalSourceStatus]:
    """Entries found in the external sources folder at startup, loaded or not."""
    return list(_status)


def is_external_source(name: str) -> bool:
    """Whether a registered source came from the external sources folder."""
    return name in _external_source_names


def _candidates(directory: Path) -> list[Path]:
    """Modules and packages directly inside ``directory``, skipping ``_x`` and ``.x``."""
    found = []
    for entry in sorted(directory.iterdir()):
        if entry.name.startswith(("_", ".")):
            continue
        if (
            entry.is_file()
            and entry.suffix == ".py"
            or entry.is_dir()
            and (entry / "__init__.py").is_file()
        ):
            found.append(entry)
    return found


def _registries() -> list[dict]:
    """Every registry a source adds to, so a failed or overreaching load can be undone."""
    from shelfmark import release_sources

    return [
        release_sources._SOURCES,
        release_sources._HANDLERS,
        settings_registry._SETTINGS_REGISTRY,
        settings_registry._GROUPS_REGISTRY,
        settings_registry._ON_SAVE_HANDLERS,
    ]


def _import(entry: Path, module_name: str) -> None:
    is_package = entry.is_dir()
    spec = util.spec_from_file_location(
        module_name,
        entry / "__init__.py" if is_package else entry,
        submodule_search_locations=[str(entry)] if is_package else None,
    )
    if spec is None or spec.loader is None:
        msg = "not an importable Python module"
        raise ImportError(msg)
    module = util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)


def _load_one(entry: Path) -> ExternalSourceStatus:
    from shelfmark import release_sources

    status = ExternalSourceStatus(name=entry.stem, path=str(entry))
    module_name = f"{_NAMESPACE}.{entry.stem}"
    registries = _registries()
    before = [dict(registry) for registry in registries]

    def roll_back() -> None:
        for registry, snapshot in zip(registries, before, strict=True):
            registry.clear()
            registry.update(snapshot)
        for name in [n for n in sys.modules if n == module_name or n.startswith(module_name + ".")]:
            del sys.modules[name]

    try:
        _import(entry, module_name)
        replaced = sorted(
            key
            for registry, snapshot in zip(registries, before, strict=True)
            for key, value in snapshot.items()
            if registry.get(key) is not value
        )
        if replaced:
            msg = f"tried to replace already registered {', '.join(replaced)}"
            raise RuntimeError(msg)  # noqa: TRY301
    except Exception as exc:
        roll_back()
        status.error = f"{type(exc).__name__}: {exc}"
        logger.exception("External source %s failed to load and was skipped", entry.name)
        return status

    status.loaded = True
    status.sources = sorted(set(release_sources._SOURCES) - set(before[0]))
    handlers = set(release_sources._HANDLERS) - set(before[1])
    for name in status.sources:
        if name not in handlers:
            logger.warning(
                "External source %s registers source %r but no handler", entry.name, name
            )
    _external_source_names.update(status.sources)
    logger.info("Loaded external source %s: %s", entry.name, ", ".join(status.sources) or "-")
    return status


def load_external_sources(directory: Path | None) -> None:
    """Import every module or package in ``directory``; do nothing when it is unset."""
    _status.clear()
    _external_source_names.clear()
    if directory is None:
        return
    if not directory.is_dir():
        logger.warning(
            "EXTERNAL_SOURCES_DIR %s is not a directory; no external sources loaded", directory
        )
        return

    sys.modules.setdefault(_NAMESPACE, types.ModuleType(_NAMESPACE))
    sys.modules[_NAMESPACE].__path__ = []
    logger.warning(
        "Loading external release sources from %s. They run with Shelfmark's permissions.",
        directory,
    )
    _status.extend(_load_one(entry) for entry in _candidates(directory))
