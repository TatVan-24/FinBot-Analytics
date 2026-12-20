import sqlite3

import pytest

from core.transaction import (
    NestedTransactionError,
    TransactionConnectionCloseError,
    TransactionCoordinator,
    TransactionError,
    TransactionOutcomeUnknownError,
)

@pytest.fixture
def database(tmp_path):
    path = tmp_path / "transaction-test.db"

    def factory():
        connection = sqlite3.connect(path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 10000")
        return connection

    connection = factory()
    connection.execute(
        "CREATE TABLE records (id INTEGER PRIMARY KEY, value TEXT NOT NULL)"
    )
    connection.commit()
    connection.close()

    return path, factory


def read_records(path):
    connection = sqlite3.connect(path)
    try:
        return connection.execute(
            "SELECT id, value FROM records ORDER BY id"
        ).fetchall()
    finally:
        connection.close()

class FaultInjectingConnection:
    def __init__(
        self,
        connection,
        *,
        commit_error=None,
        rollback_error=None,
        close_error=None,
    ):
        self._connection = connection
        self._commit_error = commit_error
        self._rollback_error = rollback_error
        self._close_error = close_error

    @property
    def in_transaction(self):
        return self._connection.in_transaction

    def execute(self, *args, **kwargs):
        return self._connection.execute(*args, **kwargs)

    def commit(self):
        if self._commit_error is not None:
            raise self._commit_error
        self._connection.commit()

    def rollback(self):
        if self._rollback_error is not None:
            raise self._rollback_error
        self._connection.rollback()

    def close(self):
        self._connection.close()
        if self._close_error is not None:
            raise self._close_error

def test_transaction_commits_on_success(database):
    path, factory = database
    coordinator = TransactionCoordinator(factory)

    with coordinator.transaction() as connection:
        connection.execute(
            "INSERT INTO records (value) VALUES (?)",
            ("committed",),
        )

    assert read_records(path) == [(1, "committed")]


def test_transaction_rolls_back_on_operation_error(database):
    path, factory = database
    coordinator = TransactionCoordinator(factory)

    with pytest.raises(ValueError, match="operation failed"):
        with coordinator.transaction() as connection:
            connection.execute(
                "INSERT INTO records (value) VALUES (?)",
                ("not-committed",),
            )
            raise ValueError("operation failed")

    assert read_records(path) == []


def test_transaction_uses_begin_immediate(database):
    _, factory = database
    coordinator = TransactionCoordinator(factory)

    with coordinator.transaction() as connection:
        assert connection.in_transaction is True


def test_nested_coordinator_transaction_is_rejected(database):
    _, factory = database
    coordinator = TransactionCoordinator(factory)

    with coordinator.transaction():
        with pytest.raises(NestedTransactionError):
            with coordinator.transaction():
                pass


def test_coordinator_rejects_connection_already_in_transaction(database):
    _, factory = database

    def transactional_factory():
        connection = factory()
        connection.execute("BEGIN")
        return connection

    coordinator = TransactionCoordinator(transactional_factory)

    with pytest.raises(TransactionError, match="already inside"):
        with coordinator.transaction():
            pass


def test_connection_is_closed_after_success(database):
    _, factory = database
    coordinator = TransactionCoordinator(factory)
    captured = []

    def tracking_factory():
        connection = factory()
        captured.append(connection)
        return connection

    coordinator = TransactionCoordinator(tracking_factory)

    with coordinator.transaction():
        pass

    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        captured[0].execute("SELECT 1")


def test_connection_is_closed_after_operation_error(database):
    _, factory = database
    captured = []

    def tracking_factory():
        connection = factory()
        captured.append(connection)
        return connection

    coordinator = TransactionCoordinator(tracking_factory)

    with pytest.raises(ValueError):
        with coordinator.transaction():
            raise ValueError("operation failed")

    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        captured[0].execute("SELECT 1")


def test_nested_guard_resets_after_transaction_finishes(database):
    _, factory = database
    coordinator = TransactionCoordinator(factory)

    with pytest.raises(ValueError):
        with coordinator.transaction():
            raise ValueError("operation failed")

    with coordinator.transaction():
        pass


def test_different_coordinator_instances_still_reject_nesting(database):
    _, factory = database
    first = TransactionCoordinator(factory)
    second = TransactionCoordinator(factory)

    with first.transaction():
        with pytest.raises(NestedTransactionError):
            with second.transaction():
                pass

def test_rollback_failure_preserves_operation_and_rollback_errors(database):
    _, factory = database
    operation_error = ValueError("operation failed")
    rollback_error = RuntimeError("rollback failed")

    def fault_factory():
        return FaultInjectingConnection(
            factory(),
            rollback_error=rollback_error,
        )

    coordinator = TransactionCoordinator(fault_factory)

    with pytest.raises(TransactionOutcomeUnknownError) as exc_info:
        with coordinator.transaction():
            raise operation_error

    assert exc_info.value.primary_error is operation_error
    assert exc_info.value.rollback_error is rollback_error


def test_commit_failure_rolls_back_and_preserves_commit_error(database):
    path, factory = database
    commit_error = RuntimeError("commit failed")

    def fault_factory():
        return FaultInjectingConnection(
            factory(),
            commit_error=commit_error,
        )

    coordinator = TransactionCoordinator(fault_factory)

    with pytest.raises(TransactionError, match="commit failed") as exc_info:
        with coordinator.transaction() as connection:
            connection.execute(
                "INSERT INTO records (value) VALUES (?)",
                ("not-committed",),
            )

    assert exc_info.value.__cause__ is commit_error
    assert read_records(path) == []


def test_commit_and_rollback_failure_produce_unknown_outcome(database):
    _, factory = database
    commit_error = RuntimeError("commit failed")
    rollback_error = RuntimeError("rollback failed")

    def fault_factory():
        return FaultInjectingConnection(
            factory(),
            commit_error=commit_error,
            rollback_error=rollback_error,
        )

    coordinator = TransactionCoordinator(fault_factory)

    with pytest.raises(TransactionOutcomeUnknownError) as exc_info:
        with coordinator.transaction():
            pass

    assert exc_info.value.primary_error is commit_error
    assert exc_info.value.rollback_error is rollback_error


def test_close_failure_after_commit_has_distinct_error(database):
    path, factory = database
    close_error = RuntimeError("close failed")

    def fault_factory():
        return FaultInjectingConnection(
            factory(),
            close_error=close_error,
        )

    coordinator = TransactionCoordinator(fault_factory)

    with pytest.raises(TransactionConnectionCloseError) as exc_info:
        with coordinator.transaction() as connection:
            connection.execute(
                "INSERT INTO records (value) VALUES (?)",
                ("committed",),
            )

    assert exc_info.value.__cause__ is close_error
    assert read_records(path) == [(1, "committed")]