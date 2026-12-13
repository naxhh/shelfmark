"""Demo: a source that registers itself and then crashes while importing.

Drop it into the external sources folder to see what the loader does with a broken source:
the startup log has the traceback, the app starts anyway, and the ``crashy`` source and its
settings tab are *not* there, because what the module registered before crashing is rolled
back. Other sources in the folder still load.
"""

from shelfmark.core.settings_registry import CheckboxField, register_settings
from shelfmark.release_sources import (
    DownloadHandler,
    ReleaseSource,
    register_handler,
    register_source,
)


@register_settings("crashy_config", "Crashy", order=47)
def crashy_settings():
    return [CheckboxField(key="CRASHY_ENABLED", label="Enable crashy", default=False)]


@register_source("crashy")
class CrashySource(ReleaseSource):
    name = "crashy"
    display_name = "Crashy"

    def search(self, book, plan, *, expand_search=False, content_type="ebook"):
        return []

    def is_available(self):
        return True


@register_handler("crashy")
class CrashyHandler(DownloadHandler):
    def download(self, task, cancel_flag, progress_callback, status_callback):
        return None

    def cancel(self, task_id):
        return False


# The registrations above have already happened when this runs.
raise ZeroDivisionError("crashy: a bug in the plugin, after it registered its source")
