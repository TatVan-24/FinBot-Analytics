
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from core.exceptions import AppException
from repositories.document_write_contracts import DocumentWriteStatus
from services.documents.service import DocumentService
from core.transaction import (
    TransactionConnectionCloseError,
    TransactionOutcomeUnknownError,
)

@pytest.fixture
def repository():
    return Mock()


@pytest.fixture
def storage():
    return Mock()


@pytest.fixture
def ingestion_repository():
    return Mock()


@pytest.fixture
def service(repository, storage, ingestion_repository):
    return DocumentService(
        repository=repository,
        storage=storage,
        ingestion_repository=ingestion_repository,
    )


def test_list_documents_passes_filters(service, repository):
    repository.list.return_value = []

    result = service.list_documents(
        owner_id="user-1",
        search="financial",
        file_extension=".MD",
        status="ready",
    )

    assert result == []
    repository.list.assert_called_once_with(
        owner_id="user-1",
        search="financial",
        file_extension="md",
        status="ready",
    )


def test_list_documents_rejects_unsupported_extension(service, repository):
    with pytest.raises(AppException) as exc:
        service.list_documents(
            owner_id="user-1",
            file_extension="exe",
        )

    assert exc.value.status_code == 422
    repository.list.assert_not_called()


def test_list_documents_rejects_invalid_status(service, repository):
    with pytest.raises(AppException) as exc:
        service.list_documents(
            owner_id="user-1",
            status="unknown",
        )

    assert exc.value.status_code == 422
    repository.list.assert_not_called()


def test_get_document_success(service, repository):
    expected = {"id": "doc-1", "owner_id": "user-1"}
    repository.get_by_id.return_value = expected

    result = service.get_document("doc-1", "user-1")

    assert result == expected
    repository.get_by_id.assert_called_once_with(
        document_id="doc-1",
        owner_id="user-1",
    )


def test_get_document_not_found(service, repository):
    repository.get_by_id.return_value = None

    with pytest.raises(AppException) as exc:
        service.get_document("doc-1", "user-1")

    assert exc.value.status_code == 404


def test_upload_document_creates_document_and_job(
    service,
    storage,
    ingestion_repository,
):
    storage.save.return_value = "storage-key-1"

    expected_document = {
        "id": "doc-1",
        "owner_id": "user-1",
        "filename": "report.txt",
    }

    ingestion_repository.create_document_and_job.return_value = (
        SimpleNamespace(
            status=DocumentWriteStatus.CREATED,
            data=expected_document,
        )
    )

    result = service.upload_document(
        owner_id="user-1",
        filename="report.txt",
        content=b"Financial report",
        content_type="text/plain",
    )

    assert result == expected_document

    storage.save.assert_called_once_with(
        b"Financial report",
        "txt",
    )

    ingestion_repository.create_document_and_job.assert_called_once()

    kwargs = (
        ingestion_repository.create_document_and_job.call_args.kwargs
    )

    assert kwargs["document"]["owner_id"] == "user-1"
    assert kwargs["document"]["filename"] == "report.txt"
    assert kwargs["document"]["storage_key"] == "storage-key-1"
    assert kwargs["document"]["status"] == "uploaded"

    assert kwargs["job"]["owner_id"] == "user-1"
    assert kwargs["job"]["document_id"] == kwargs["document"]["id"]
    assert kwargs["job"]["status"] == "queued"
    assert kwargs["job"]["job_type"] == "KNOWLEDGE_INDEXING"

    assert kwargs["now"] == kwargs["document"]["created_at"]
    assert kwargs["now"] == kwargs["job"]["created_at"]

    storage.delete.assert_not_called()


def test_upload_document_cleans_storage_when_repository_rejects(
    service,
    storage,
    ingestion_repository,
):
    storage.save.return_value = "storage-key-1"

    ingestion_repository.create_document_and_job.return_value = (
        SimpleNamespace(
            status=DocumentWriteStatus.USER_DOCUMENTS_LOCKED,
            data=None,
        )
    )

    with pytest.raises(AppException) as exc:
        service.upload_document(
            owner_id="user-1",
            filename="report.txt",
            content=b"Financial report",
        )

    assert exc.value.status_code == 409
    assert exc.value.code == "USER_DOCUMENTS_LOCKED"

    storage.delete.assert_called_once_with("storage-key-1")


def test_upload_document_cleans_storage_when_repository_raises(
    service,
    storage,
    ingestion_repository,
):
    storage.save.return_value = "storage-key-1"

    ingestion_repository.create_document_and_job.side_effect = (
        RuntimeError("database failure")
    )

    with pytest.raises(RuntimeError, match="database failure"):
        service.upload_document(
            owner_id="user-1",
            filename="report.txt",
            content=b"Financial report",
        )

    storage.delete.assert_called_once_with("storage-key-1")


def test_upload_document_uses_configured_size_limit(
    service,
    storage,
    ingestion_repository,
    monkeypatch,
):
    monkeypatch.setattr(
        "services.documents.service.get_settings",
        lambda: SimpleNamespace(max_upload_size_bytes=4),
    )

    with pytest.raises(AppException) as exc:
        service.upload_document(
            owner_id="user-1",
            filename="report.txt",
            content=b"12345",
        )

    assert exc.value.status_code == 413
    assert exc.value.code == "FILE_TOO_LARGE"

    storage.save.assert_not_called()
    ingestion_repository.create_document_and_job.assert_not_called()


def test_delete_document_requires_confirmation(service, repository, storage):
    repository.get_by_id.return_value = {
        "id": "doc-1",
        "owner_id": "user-1",
        "storage_key": "abc123.txt",
    }

    with pytest.raises(AppException) as exc:
        service.delete_document("doc-1", "user-1")

    assert exc.value.status_code == 409
    assert exc.value.code == "DELETION_CONFIRMATION_REQUIRED"

    repository.get_by_id.assert_called_once_with(
        document_id="doc-1",
        owner_id="user-1",
    )
    repository.delete.assert_not_called()
    storage.delete.assert_not_called()


def test_delete_document_not_found(service, repository, storage):
    repository.get_by_id.return_value = None

    with pytest.raises(AppException) as exc:
        service.delete_document("doc-1", "user-1")

    assert exc.value.status_code == 404
    repository.delete.assert_not_called()
    storage.delete.assert_not_called()

@pytest.mark.parametrize(
    "transaction_error",
    [
        TransactionOutcomeUnknownError(
            primary_error=RuntimeError("operation failed"),
            rollback_error=RuntimeError("rollback failed"),
        ),
        TransactionConnectionCloseError(
            "commit succeeded but close failed"
        ),
    ],
)
def test_upload_preserves_file_when_transaction_outcome_is_uncertain(
    transaction_error,
):
    storage = Mock()
    storage.save.return_value = "uploads/test.txt"

    ingestion_repository = Mock()
    ingestion_repository.create_document_and_job.side_effect = (
        transaction_error
    )

    service = DocumentService(
        storage=storage,
        ingestion_repository=ingestion_repository,
    )

    with pytest.raises(type(transaction_error)):
        service.upload_document(
            owner_id="user-1",
            filename="test.txt",
            content=b"test content",
        )

    storage.delete.assert_not_called()