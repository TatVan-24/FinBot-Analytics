from contextlib import contextmanager
from contextvars import ContextVar
import sqlite3
from typing import Callable, Iterator

from core.database import create_connection


_active_transaction: ContextVar[bool] = ContextVar(
    "active_transaction_coordinator",
    default=False,
)


class TransactionError(RuntimeError):
    """A transaction could not complete successfully."""

class TransactionConnectionCloseError(TransactionError):
    """The transaction committed, but connection cleanup failed."""

class NestedTransactionError(TransactionError):
    """A nested Coordinator transaction is not allowed."""


class TransactionOutcomeUnknownError(TransactionError):
    """The transaction failed and rollback also failed."""

    def __init__(
        self,
        primary_error: BaseException,
        rollback_error: BaseException,
    ) -> None:
        super().__init__(
            "Transaction outcome is unknown: the operation and rollback both failed."
        )
        self.primary_error = primary_error
        self.rollback_error = rollback_error


class TransactionCoordinator:
    """Owns the lifecycle of an explicit SQLite transaction."""

    def __init__(
        self,
        connection_factory: Callable[[], sqlite3.Connection] = create_connection,
    ) -> None:
        self._connection_factory = connection_factory

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        if _active_transaction.get():
            raise NestedTransactionError(
                "Nested TransactionCoordinator transactions are not allowed."
            )

        token = _active_transaction.set(True)
        connection: sqlite3.Connection | None = None
        primary_error: BaseException | None = None

        try:
            connection = self._connection_factory()

            if connection.in_transaction:
                raise TransactionError(
                    "Connection is already inside a transaction."
                )

            connection.execute("BEGIN IMMEDIATE")

            try:
                yield connection
            except BaseException as operation_error:
                try:
                    connection.rollback()
                except BaseException as rollback_error:
                    raise TransactionOutcomeUnknownError(
                        operation_error,
                        rollback_error,
                    ) from operation_error
                raise
            else:
                try:
                    connection.commit()
                except BaseException as commit_error:
                    try:
                        connection.rollback()
                    except BaseException as rollback_error:
                        raise TransactionOutcomeUnknownError(
                            commit_error,
                            rollback_error,
                        ) from commit_error

                    raise TransactionError(
                        "SQLite commit failed."
                    ) from commit_error

        except BaseException as error:
            primary_error = error
            raise

        finally:
            try:
                if connection is not None:
                    try:
                        connection.close()
                    except BaseException as close_error:
                        if primary_error is None:
                            raise TransactionConnectionCloseError(
                                "SQLite transaction committed, "
                                "but database connection close failed."
                            ) from close_error

                        primary_error.add_note(
                            f"Connection close also failed: {close_error!r}"
                        )
            finally:
                _active_transaction.reset(token)