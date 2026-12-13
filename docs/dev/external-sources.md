# External Release Sources

A release source can live outside the Shelfmark repository: in a folder you mount into the
container, loaded at startup, with no fork. It is written exactly like a built-in source (see the
[Release Sources Plugin Guide](release-sources-plugin-guide.md) and the
[Plugin Settings Guide](plugin-settings.md)); only the loading differs.

> **An external source is code that runs inside Shelfmark, with its permissions.** It can read
> the settings, the API keys and the users database. Nothing reviews it. Only load code you
> trust, and mount the folder read-only.

## Enabling

Set `EXTERNAL_SOURCES_DIR` to a folder. Unset (the default), nothing is loaded.

```yaml
services:
  shelfmark:
    environment:
      EXTERNAL_SOURCES_DIR: /sources
    volumes:
      - ./sources:/sources:ro
```

Do not use `/config/plugins`: that folder holds the settings files (`<tab>.json`).

Every entry directly in the folder is imported once at startup, after the built-in sources:

- `name.py`: a module;
- `name/`: a package with an `__init__.py` (relative imports work inside it).

Names starting with `_` or `.` are skipped. There is no hot reload: restart to pick up a change.
`examples/external-sources/demo_source.py` is a complete source in one file.

## What a source can do

Register with the same decorators as a built-in source:

| Decorator | For |
|-----------|-----|
| `register_source(name)` on a `ReleaseSource` | search, `is_available`, column layout |
| `register_handler(name)` on a `DownloadHandler` | the download itself |
| `register_settings(name, display_name, order=...)` | a settings tab, shown in the web UI |

The UI needs nothing else: the source tabs come from `GET /api/release-sources`, the release
columns from `get_column_config()`, and the settings page from the settings registry. Give the
settings tab an `order` between 41 and 50 to list it under "Release Sources".

A source and its handler share a name, which is what `Release.source` carries from the search to
the download. Use a name that will not collide with a built-in one (a prefix helps).

## What the loader guarantees

- A module that raises while importing is logged with its traceback and skipped. What it had
  already registered is removed, and the other modules still load.
- A source may not replace something already registered: not a built-in source, handler or
  settings tab, nor one from an earlier external module. The module is rejected.
- A source whose `__init__` or `is_available()` raises is left out of the source list instead of
  failing the whole list.
- Each loaded or failed module is logged at startup. `GET /api/release-sources` marks external
  sources with `"external": true`.

It does **not** sandbox the code, limit what it imports, or check that it behaves: an
`is_available()` that hangs hangs the page that asks. Raise `SourceUnavailableError` from
`search()` for expected failures so the user sees a message and not a generic error.

## Compatibility

There is no versioned plugin interface yet. Sources use the same Python modules as the built-in
ones, and those change between releases. Keep imports to what the guides describe:
`shelfmark.release_sources` (`ReleaseSource`, `DownloadHandler`, `Release`, `ReleaseProtocol`,
`ColumnSchema` and the other column types, `HandoffResult`, `SourceUnavailableError`, the
`register_*` decorators), `shelfmark.metadata_providers.BookMetadata`,
`shelfmark.core.search_plan.ReleaseSearchPlan`, `shelfmark.core.models.DownloadTask`,
`shelfmark.core.settings_registry` (fields and `register_settings`), `shelfmark.core.config.config`
and `shelfmark.config.env.TMP_DIR`. Importing other internals ties the source to this release.

A source cannot bring dependencies the image does not have.

## Settings that send a secret

A `Test` button that receives the form's values may send a stored password to an address the user
just edited. The built-in sources are protected by `ACTION_SECRET_DESTINATIONS` in
`shelfmark/core/action_secrets.py`, which an external source cannot extend yet. Until it can, make
the callback take no `current_values` argument, so it reads only saved settings.

What building a real source (Telegram) and two failure examples showed is missing from the core
is in [external-sources-gaps.md](external-sources-gaps.md).
