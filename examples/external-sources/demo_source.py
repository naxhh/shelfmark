"""Demo external release source: canned search results and a handler that writes a tiny file.

Copy this file into the folder ``EXTERNAL_SOURCES_DIR`` points at to try the loader, then
enable "Demo source" under Settings. It shows the whole contract in one file:

- ``register_settings``: a settings tab, which appears in the web UI by itself;
- ``ReleaseSource``: ``search`` returns ``Release`` objects, ``is_available`` gates the source;
- ``DownloadHandler``: ``download`` writes into ``TMP_DIR`` and returns the file's path.

See docs/dev/external-sources.md.
"""

from threading import Event
from typing import Callable

from shelfmark.config.env import TMP_DIR
from shelfmark.core.config import config
from shelfmark.core.models import DownloadTask, build_filename
from shelfmark.core.search_plan import ReleaseSearchPlan
from shelfmark.core.settings_registry import (
    CheckboxField,
    SettingsField,
    TextField,
    register_settings,
)
from shelfmark.metadata_providers import BookMetadata
from shelfmark.release_sources import (
    DownloadHandler,
    HandoffResult,
    Release,
    ReleaseProtocol,
    ReleaseSource,
    register_handler,
    register_source,
)


@register_settings("demo_config", "Demo source", icon="download", order=48)
def demo_settings() -> list[SettingsField]:
    return [
        CheckboxField(
            key="DEMO_ENABLED",
            label="Enable the demo source",
            description="A source that ships with the external sources example.",
            default=False,
        ),
        TextField(
            key="DEMO_GREETING",
            label="Text written into downloaded files",
            default="Hello from an external source",
            show_when={"field": "DEMO_ENABLED", "value": True},
        ),
    ]


@register_source("demo")
class DemoSource(ReleaseSource):
    name = "demo"
    display_name = "Demo source"

    def is_available(self) -> bool:
        return bool(config.get("DEMO_ENABLED", False))

    def search(
        self,
        book: BookMetadata,
        plan: ReleaseSearchPlan,
        *,
        expand_search: bool = False,
        content_type: str = "ebook",
    ) -> list[Release]:
        query = plan.manual_query or plan.primary_query or book.title
        return [
            Release(
                source=self.name,
                source_id=f"demo-{index}",
                title=f"{query} (demo copy {index})",
                format=fmt,
                size=f"{index * 100} KB",
                size_bytes=index * 100 * 1024,
                protocol=ReleaseProtocol.HTTP,
                indexer="Demo",
                content_type=content_type,
            )
            for index, fmt in ((1, "epub"), (2, "pdf"))
        ]


@register_handler("demo")
class DemoHandler(DownloadHandler):
    def download(
        self,
        task: DownloadTask,
        cancel_flag: Event,
        progress_callback: Callable[[float], None],
        status_callback: Callable[[str, str | None], None],
    ) -> str | HandoffResult | None:
        if cancel_flag.is_set():
            status_callback("cancelled", "Cancelled")
            return None
        status_callback("downloading", "")
        TMP_DIR.mkdir(parents=True, exist_ok=True)
        path = TMP_DIR / build_filename(task.title, task.author, task.year, task.format)
        path.write_text(f"{config.get('DEMO_GREETING', 'Hello')}\n{task.title}\n")
        progress_callback(100.0)
        return str(path)

    def cancel(self, task_id: str) -> bool:
        return False
