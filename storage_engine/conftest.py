import pytest


@pytest.fixture
def opened():
    """`opened(Engine, *args)` opens a store that is closed at teardown, crash tests leaving it open."""
    stores = []

    def open_store(engine, *args, **kwargs):
        stores.append(store := engine(*args, **kwargs))
        return store

    yield open_store
    for store in stores:
        store.close()
