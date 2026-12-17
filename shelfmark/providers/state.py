"""Which providers an admin has turned on."""

import json
import tempfile
from pathlib import Path

from shelfmark.core.logger import setup_logger

logger = setup_logger(__name__)

STATE_FILE = ".state.json"


def read_enabled(directory: Path) -> set[str]:
    """Ids of the providers turned on in ``<directory>/.state.json``.

    A provider is off until it is listed, so a missing, unreadable or malformed file means
    none are on.
    """
    path = directory / STATE_FILE
    try:
        with path.open(encoding="utf-8") as handle:
            data = json.load(handle)
    except FileNotFoundError:
        return set()
    except OSError, UnicodeDecodeError, json.JSONDecodeError:
        logger.exception("Cannot read %s; treating every provider as off", path)
        return set()

    enabled = data.get("enabled") if isinstance(data, dict) else None
    if not isinstance(enabled, list):
        logger.warning("%s has no 'enabled' list; treating every provider as off", path)
        return set()
    return {item for item in enabled if isinstance(item, str)}


def write_enabled(directory: Path, enabled: set[str]) -> None:
    """Save the ids turned on to ``<directory>/.state.json``, replacing the file in one step."""
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / STATE_FILE
    handle = tempfile.NamedTemporaryFile(  # noqa: SIM115
        "w", encoding="utf-8", dir=directory, prefix=f"{STATE_FILE}.", delete=False
    )
    try:
        with handle:
            json.dump({"enabled": sorted(enabled)}, handle, indent=2)
        Path(handle.name).replace(path)
    except BaseException:
        Path(handle.name).unlink(missing_ok=True)
        raise
