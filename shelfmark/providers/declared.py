"""Read ``providers.json``: the providers an admin asked to have fetched."""

import json
import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit

from shelfmark.core.logger import setup_logger
from shelfmark.providers.manifest import ID_PATTERN

logger = setup_logger(__name__)

DECLARED_FILE = "providers.json"
HOSTS = ("github.com", "gitlab.com")

_NAME = re.compile(r"^[A-Za-z0-9_.-]+$")
_REF = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,199}$")


class DeclaredError(ValueError):
    """An entry of ``providers.json`` that cannot be used. The message is shown to the admin."""


@dataclass(frozen=True)
class DeclaredProvider:
    """One entry of ``providers.json``, validated."""

    id: str
    host: str
    owner: str
    repo: str
    path: str = ""
    ref: str = "HEAD"

    @property
    def url(self) -> str:
        return f"https://{self.host}/{self.owner}/{self.repo}"


def _parse_repo(value: object) -> tuple[str, str, str]:
    if not isinstance(value, str):
        msg = "'repo' must be a URL"
        raise DeclaredError(msg)
    parts = urlsplit(value.strip())
    segments = [s for s in parts.path.split("/") if s]
    if segments and segments[-1].endswith(".git"):
        segments[-1] = segments[-1].removesuffix(".git")
    valid = (
        parts.scheme == "https"
        and parts.hostname in HOSTS
        and parts.netloc == parts.hostname
        and not parts.query
        and not parts.fragment
        and len(segments) == 2
        and all(_NAME.match(s) and s not in {".", ".."} for s in segments)
    )
    if not valid:
        msg = f"'repo' must look like https://{HOSTS[0]}/<owner>/<repo> (hosts: {', '.join(HOSTS)})"
        raise DeclaredError(msg)
    return parts.hostname or "", segments[0], segments[1]


def _parse_path(value: object) -> str:
    if value in (None, ""):
        return ""
    if not isinstance(value, str):
        msg = "'path' must be a folder inside the repository"
        raise DeclaredError(msg)
    segments = PurePosixPath(value.strip().strip("/")).parts
    if not all(_NAME.match(s) and s not in {".", ".."} for s in segments):
        msg = "'path' must be a relative folder inside the repository"
        raise DeclaredError(msg)
    return "/".join(segments)


def _parse_ref(value: object) -> str:
    if value in (None, ""):
        return "HEAD"
    if not isinstance(value, str) or not _REF.match(value) or ".." in value or "//" in value:
        msg = "'ref' must be a branch, tag or commit"
        raise DeclaredError(msg)
    return value


def parse_entry(raw: dict) -> DeclaredProvider:
    """Validate one entry; the id has already been checked."""
    host, owner, repo = _parse_repo(raw.get("repo"))
    return DeclaredProvider(
        id=raw["id"],
        host=host,
        owner=owner,
        repo=repo,
        path=_parse_path(raw.get("path")),
        ref=_parse_ref(raw.get("ref")),
    )


def read_declared(directory: Path) -> tuple[list[DeclaredProvider], dict[str, str]]:
    """The valid entries of ``<directory>/providers.json``, and ``{id: why}`` for the others.

    An entry without a usable id cannot be named, so it is only logged.
    """
    path = directory / DECLARED_FILE
    try:
        with path.open(encoding="utf-8") as handle:
            data = json.load(handle)
    except FileNotFoundError:
        return [], {}
    except OSError, UnicodeDecodeError, json.JSONDecodeError:
        logger.exception("Cannot read %s; fetching nothing", path)
        return [], {}

    entries = data.get("providers") if isinstance(data, dict) else None
    if not isinstance(entries, list):
        logger.warning("%s has no 'providers' list; fetching nothing", path)
        return [], {}

    declared: list[DeclaredProvider] = []
    invalid: dict[str, str] = {}
    seen: set[str] = set()
    for raw in entries:
        provider_id = raw.get("id") if isinstance(raw, dict) else None
        if not isinstance(provider_id, str) or not ID_PATTERN.match(provider_id):
            logger.warning("Ignoring an entry of %s without a valid 'id'", path)
            continue
        if provider_id in seen:
            logger.warning("Ignoring a second entry for %s in %s", provider_id, path)
            continue
        seen.add(provider_id)
        try:
            declared.append(parse_entry(raw))
        except DeclaredError as exc:
            logger.warning("Entry %s of %s is invalid: %s", provider_id, path, exc)
            invalid[provider_id] = str(exc)
    return declared, invalid
