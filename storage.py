"""SQLite transaction scope shared by price sampling and alert delivery."""

import sqlite3
from contextlib import closing, contextmanager


@contextmanager
def transaction(path):
    # A SQLite connection context commits or rolls back but leaves the file open.
    with closing(sqlite3.connect(path, timeout=10)) as db, db:
        yield db
