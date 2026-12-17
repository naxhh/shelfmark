"""Telegram release source for Shelfmark, as an external source.

Searches the file names of document messages in the Telegram chats a dedicated account
belongs to, and downloads the file you pick. All Telegram knowledge lives in the separate
``telegram-bridge`` service; this package is a thin client of its JSON API
(``telegram_bridge/openapi.yaml`` in that project).

Load it by putting this folder in the directory ``EXTERNAL_SOURCES_DIR`` points at. See
``README.md`` next to it.
"""

# Importing the submodules registers the source, the handler and the settings tab.
from . import handler as handler
from . import settings as settings
from . import source as source
