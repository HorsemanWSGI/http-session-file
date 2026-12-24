http-session-file
*****************

Implementation of HTTP sessions using files as a backend::

    from pathlib import Path
    from http_session_file import FileStore

    store = FileStore(Path("/var/sessions"), 300)

The second argument is the lifespan of the sessions, in seconds. With ``0``,
the sessions never expire in the store: they stay usable until they are
deleted, and the abandoned ones accumulate. The store logs a warning when it
is created that way.
