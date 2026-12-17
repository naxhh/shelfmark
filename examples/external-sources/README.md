# External source examples

| file | shows |
|---|---|
| `demo_source.py` | a complete source in one file: settings tab, search, download |
| `crash_on_import.py` | a source that registers itself and then crashes: skipped and rolled back, the app starts |
| `leaky_test_button.py` | the secrets gap: a Test button that sends a stored token to an address taken from the request. **Do not copy.** |

Copy one into the folder `EXTERNAL_SOURCES_DIR` points at and restart Shelfmark. The real
Telegram source is in `plugins/telegram_bridge/`.
