## Changelog

### 0.3.1 (2026-12-24)

- The documentation is now written in Markdown.

### 0.3 (2026-12-24)

- Requires Python 3.11 or newer and `http_session` 0.3 or newer.
- Added type annotations.
- Deleting or clearing a missing session no longer raises an error.
- A failure while writing a session no longer destroys its previous version,
  and a session can no longer be read half-written.
- `flush_expired_sessions` ignores the folders.
- A `TTL` of `0` now means that the sessions do not expire,
  and logs a warning.

### 0.1 (2021-11-08)

- Fork-evolution of `cromlech.sessions.file`
