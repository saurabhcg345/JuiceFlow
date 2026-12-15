"""Isolated test database fixtures."""

import pytest

from juiceflow.database.connection import connect
from juiceflow.database.migrations import run_migrations


@pytest.fixture
def database_path(tmp_path):
    path = tmp_path / "test-juiceflow.sqlite3"
    run_migrations(path)
    return path


@pytest.fixture
def db_connection(database_path):
    connection = connect(database_path)
    try:
        yield connection
    finally:
        connection.close()
