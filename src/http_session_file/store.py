import logging
import os
import time
import uuid
import typing as t
from itertools import chain
from pathlib import Path
from http_session.meta import Store, SessionData
from cromlech.marshallers import (  # type: ignore[import-untyped]
    Marshaller, PickleMarshaller)


logger = logging.getLogger(__name__)

# Sessions being written.
TEMPORARY = '.*.tmp'


class FileStore(Store):
    """File-based HTTP sessions store.
    """
    def __init__(self,
                 root: Path,
                 TTL: int,
                 marshaller: t.Type[Marshaller] = PickleMarshaller) -> None:
        if not TTL:
            logger.warning(
                '%s created with TTL=%r: the sessions will never expire in '
                'the store. They stay usable until they are deleted, and '
                'the abandoned ones accumulate.', type(self).__name__, TTL)
        root.mkdir(parents=True, exist_ok=True)
        self.root = root
        self.TTL: int = TTL  # timedelta in seconds. 0 : no expiration.
        self.marshaller = marshaller

    def get_session_path(self, sid: str) -> Path:
        """Override to add a prefix or a namespace, if needed.
        """
        return self.root / sid

    def __iter__(self) -> t.Iterator[Path]:
        """Override to add a prefix or a namespace, if needed.
        """
        for child in self.root.iterdir():
            if child.is_file() and not child.match(TEMPORARY):
                yield child

    def get_session_file(
            self, sid: str,
            epoch: t.Optional[float] = None) -> t.Optional[Path]:
        """Override to customize the behavior, add events or other
        kind of decorum.
        """
        path = self.get_session_path(sid)
        try:
            fmod = path.stat().st_mtime
        except FileNotFoundError:
            return None
        if epoch is None:
            epoch = time.time()
        if self.TTL and (fmod + self.TTL) < epoch:
            path.unlink(missing_ok=True)  # File expired, we remove
            return None
        return path

    def get(self, sid: str) -> SessionData:
        session_path = self.get_session_file(sid)
        if session_path is None:
            return {}
        try:
            session: SessionData = self.marshaller.load_from(session_path)
        except FileNotFoundError:
            return {}  # Deleted in the meantime.
        return session

    def set(self, sid: str, session: SessionData) -> None:
        session_path = self.get_session_path(sid)  # it might not exist
        # The file is replaced only once it is complete : a failure keeps the
        # previous version, and it can't be read half-written.
        temporary = session_path.with_name(f'.{uuid.uuid4().hex}.tmp')
        try:
            self.marshaller.dump_to(session, temporary)
            temporary.replace(session_path)
        finally:
            temporary.unlink(missing_ok=True)

    def touch(self, sid: str) -> None:
        session_path = self.get_session_file(sid)
        if session_path is not None:
            try:
                os.utime(session_path)
            except FileNotFoundError:
                pass  # Deleted in the meantime. It must not be recreated.

    def clear(self, sid: str) -> None:
        session = self.get_session_path(sid)
        session.unlink(missing_ok=True)

    delete = clear

    def flush_expired_sessions(self) -> None:
        """This method should be used in an asynchroneous task.
        Running this during an HTTP request/response cycle, synchroneously
        can result in low performances.
        """
        if not self.TTL:
            return  # The sessions never expire.
        now = time.time()
        # A process killed while writing leaves its temporary file behind.
        for path in chain(self, self.root.glob(TEMPORARY)):
            try:
                fmod = path.stat().st_mtime
            except FileNotFoundError:
                continue  # Removed or written in the meantime.
            if (fmod + self.TTL) < now:
                path.unlink(missing_ok=True)  # File expired, we remove
