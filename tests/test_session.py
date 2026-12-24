import os
import json
import time
import pytest
from datetime import datetime
from http_session import Session
from http_session_file import FileStore
from cromlech.marshallers import JSONMarshaller, PickleMarshaller
from freezegun import freeze_time


def alter_file_mtime(path):
    now = datetime.now()
    os.utime(str(path), times=(now.timestamp(), now.timestamp()))


def make_older(store, sid, seconds):
    """Simulates the time passed since the last write.
    """
    mtime = time.time() - seconds
    os.utime(store.get_session_path(sid), times=(mtime, mtime))


def test_store_defaults(tmp_path):
    path = tmp_path / 'sessions'
    store = FileStore(path, 300)
    assert path.exists()
    assert store.TTL == 300
    assert store.marshaller is PickleMarshaller


def test_store_paths(tmp_path):
    path = tmp_path / 'sessions'
    store = FileStore(path, 300)
    path = store.get_session_path('test')
    assert path == tmp_path / 'sessions' / 'test'
    assert path.exists() is False

    fsess = store.get_session_file('test')
    assert fsess is None


def test_store_getter_setter(tmp_path):
    path = tmp_path / 'sessions'
    store = FileStore(path, 300)
    assert store.get('test') == {}

    store.set('test', {"key": "value"})
    assert store.get_session_file('test').exists()
    assert store.get('test') == {"key": "value"}


def test_timeout(tmp_path):
    path = tmp_path / 'sessions'
    store = FileStore(path, 300)

    with freeze_time("2021-10-20 12:00:00"):
        # We alter the file modification time for test purposes
        store.set('test', {"key": "value"})
        alter_file_mtime(store.get_session_file('test'))

    with freeze_time("2021-10-20 12:02:00"):
        assert store.get_session_file('test').exists()

    with freeze_time("2021-10-20 12:07:01"):
        assert store.get_session_file('test') is None


def test_touch(tmp_path):
    path = tmp_path / 'sessions'
    store = FileStore(path, 300)

    with freeze_time("2021-10-20 12:00:00"):
        # We alter the file modification time for test purposes
        store.set('test', {"key": "value"})
        alter_file_mtime(store.get_session_file('test'))

    with freeze_time("2021-10-20 12:02:01"):
        store.touch('test')

    with freeze_time("2021-10-20 12:05:01"):
        assert store.get_session_file('test').exists()


def test_flush(tmp_path):
    path = tmp_path / 'sessions'
    store = FileStore(path, 300)

    with freeze_time("2021-10-20 12:00:00"):
        # We alter the file modification time for test purposes
        store.set('test', {"key": "value"})
        alter_file_mtime(store.get_session_file('test'))

    with freeze_time("2021-10-20 12:05:00"):
        # We alter the file modification time for test purposes
        store.set('another_test', {"key": "value"})
        alter_file_mtime(store.get_session_file('another_test'))

    with freeze_time("2021-10-20 12:06:00"):
        files = list(store)
        assert len(files) == 2
        assert tmp_path / 'sessions' / 'test' in files
        assert tmp_path / 'sessions' / 'another_test' in files

        store.flush_expired_sessions()
        assert list(store) == [
            tmp_path / 'sessions' / 'another_test',
        ]

    with freeze_time("2021-10-20 12:10:01"):
        store.flush_expired_sessions()
        assert list(store) == []


def test_delete_missing(tmp_path):
    store = FileStore(tmp_path / 'sessions', 300)
    store.delete('nothing')
    store.clear('nothing')

    store.set('test', {"key": "value"})
    store.delete('test')
    assert store.get('test') == {}


def test_no_TTL(tmp_path):
    store = FileStore(tmp_path / 'sessions', 0)

    with freeze_time("2021-10-20 12:00:00"):
        store.set('test', {"key": "value"})
        alter_file_mtime(store.get_session_file('test'))

    with freeze_time("2031-10-20 12:00:00"):
        store.flush_expired_sessions()
        assert store.get('test') == {"key": "value"}


def test_TTL_warning(tmp_path, caplog):
    FileStore(tmp_path / 'sessions', 300)
    assert caplog.records == []

    FileStore(tmp_path / 'sessions', 0)
    record, = caplog.records
    assert record.name == 'http_session_file.store'
    assert record.levelname == 'WARNING'
    assert 'FileStore created with TTL=0' in record.getMessage()
    assert 'never expire' in record.getMessage()


def test_existing_root(tmp_path):
    root = tmp_path / 'some' / 'nested' / 'folder'
    FileStore(root, 300).set('test', {'key': 'value'})
    assert FileStore(root, 300).get('test') == {'key': 'value'}


def test_get_session_file_epoch(tmp_path):
    store = FileStore(tmp_path / 'sessions', 300)
    store.set('test', {'key': 'value'})
    path = store.get_session_path('test')
    os.utime(path, times=(1000, 1000))

    assert store.get_session_file('test', epoch=1300) == path
    assert store.get_session_file('test', epoch=1301) is None
    assert not path.exists()


def test_get_expired(tmp_path):
    store = FileStore(tmp_path / 'sessions', 300)
    store.set('test', {'key': 'value'})
    make_older(store, 'test', 290)
    assert store.get('test') == {'key': 'value'}

    # Reading did not renew the session.
    make_older(store, 'test', 310)
    assert store.get('test') == {}
    assert list(store) == []


def test_set_overrides(tmp_path):
    store = FileStore(tmp_path / 'sessions', 300)
    store.set('test', {'key': 'a rather long value'})
    make_older(store, 'test', 310)

    # Writing the session renews its lifespan.
    store.set('test', {'foo': 'bar'})
    assert store.get('test') == {'foo': 'bar'}


def test_get_does_not_renew(tmp_path):
    store = FileStore(tmp_path / 'sessions', 300)
    store.set('test', {'key': 'value'})
    make_older(store, 'test', 200)
    path = store.get_session_path('test')
    mtime = path.stat().st_mtime
    store.get('test')
    assert path.stat().st_mtime == mtime


def test_touch_missing(tmp_path):
    store = FileStore(tmp_path / 'sessions', 300)
    store.touch('nothing')
    assert list(store) == []


def test_touch_expired(tmp_path):
    store = FileStore(tmp_path / 'sessions', 300)
    store.set('test', {'key': 'value'})
    make_older(store, 'test', 310)
    store.touch('test')
    assert store.get('test') == {}


@pytest.mark.parametrize('method', ['clear', 'delete'])
def test_delete(tmp_path, method):
    store = FileStore(tmp_path / 'sessions', 300)
    store.set('test', {'key': 'value'})
    store.set('foo', {'bar': 'qux'})

    getattr(store, method)('test')
    assert store.get('test') == {}
    assert list(store) == [tmp_path / 'sessions' / 'foo']
    assert store.get('foo') == {'bar': 'qux'}


def test_marshaller(tmp_path):
    store = FileStore(tmp_path / 'sessions', 300, marshaller=JSONMarshaller)
    store.set('test', {'key': 'value'})
    content = store.get_session_path('test').read_text()
    assert json.loads(content) == {'key': 'value'}
    assert store.get('test') == {'key': 'value'}


def test_custom_path(tmp_path):
    """`get_session_path` is meant to be overridden.
    """
    class PrefixedStore(FileStore):

        def get_session_path(self, sid):
            return self.root / f'session-{sid}'

    store = PrefixedStore(tmp_path / 'sessions', 300)
    store.set('test', {'key': 'value'})
    assert list(store) == [tmp_path / 'sessions' / 'session-test']
    assert store.get('test') == {'key': 'value'}

    store.touch('test')
    store.delete('test')
    assert list(store) == []


def test_session(tmp_path):
    """The store, used through the `Session` of `http_session`.
    """
    store = FileStore(tmp_path / 'sessions', 300)
    session = Session('test', store, new=True)
    session['count'] = 1
    session.persist()

    make_older(store, 'test', 290)
    session = Session('test', store)
    assert session['count'] == 1
    session.persist()  # Unmodified : the session is touched.
    age = time.time() - store.get_session_path('test').stat().st_mtime
    assert age < 60

    make_older(store, 'test', 310)
    assert dict(Session('test', store)) == {}


def test_failed_set_keeps_the_session(tmp_path):
    store = FileStore(tmp_path / 'sessions', 300)
    store.set('test', {'key': 'value'})

    # A function can't be pickled.
    with pytest.raises(Exception):
        store.set('test', {'key': lambda: None})
    assert store.get('test') == {'key': 'value'}

    with pytest.raises(Exception):
        store.set('new', {'key': lambda: None})
    assert store.get('new') == {}

    # Nothing is left behind.
    assert os.listdir(store.root) == ['test']


def test_read_while_writing(tmp_path):
    """A session being written is either absent or complete.
    """
    seen = []

    class SpyMarshaller(PickleMarshaller):

        @staticmethod
        def dump(data, fd):
            seen.append((store.get('test'), list(store)))
            PickleMarshaller.dump(data, fd)
            seen.append((store.get('test'), list(store)))

    store = FileStore(tmp_path / 'sessions', 300, marshaller=SpyMarshaller)
    path = store.get_session_path('test')

    store.set('test', {'id': 1})
    assert seen == [({}, []), ({}, [])]

    seen.clear()
    store.set('test', {'id': 2})
    assert seen == [({'id': 1}, [path]), ({'id': 1}, [path])]
    assert store.get('test') == {'id': 2}


def test_flush_ignores_folders(tmp_path):
    store = FileStore(tmp_path / 'sessions', 300)
    for sid in ('a', 'b', 'c'):
        store.set(sid, {'key': 'value'})
        make_older(store, sid, 310)
    folder = store.root / 'folder'
    folder.mkdir()
    os.utime(folder, times=(1000, 1000))

    store.flush_expired_sessions()
    assert os.listdir(store.root) == ['folder']
    assert list(store) == []


def test_flush_temporary_files(tmp_path):
    """A killed process may leave a temporary file. The recent ones may
    still be in use.
    """
    store = FileStore(tmp_path / 'sessions', 300)
    recent = store.root / '.recent.tmp'
    recent.touch()
    old = store.root / '.old.tmp'
    old.touch()
    os.utime(old, times=(1000, 1000))

    store.flush_expired_sessions()
    assert os.listdir(store.root) == ['.recent.tmp']


@pytest.mark.parametrize('method', ['get', 'touch'])
def test_deleted_in_the_meantime(tmp_path, method):
    class RacyStore(FileStore):

        def get_session_file(self, sid, epoch=None):
            path = super().get_session_file(sid, epoch)
            self.delete(sid)
            return path

    store = RacyStore(tmp_path / 'sessions', 300)
    store.set('test', {'key': 'value'})
    assert not getattr(store, method)('test')
    assert os.listdir(store.root) == []


def test_flush_deleted_in_the_meantime(tmp_path):
    class RacyStore(FileStore):

        def __iter__(self):
            yield self.root / 'gone'
            yield from super().__iter__()

    store = RacyStore(tmp_path / 'sessions', 300)
    store.set('test', {'key': 'value'})
    make_older(store, 'test', 310)
    store.flush_expired_sessions()
    assert os.listdir(store.root) == []
