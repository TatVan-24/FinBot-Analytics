
from unittest.mock import Mock

import pytest

from core.exceptions import AppException
from services.documents.service import DocumentService


@pytest.fixture
def repository():
    return Mock()


@pytest.fixture
def storage():
    return Mock()


@pytest.fixture
def service(repository, storage):
    return DocumentService(
        repository=repository,
        storage=storage,
    )


def test_list_documents_passes_filters(service, repository):
    repository.list.return_value = []

    result = service.list_documents(
        owner_id="user-1",
        search="financial",
        file_extension=".PDF",
        status="ready",
    )

    assert result == []
    repository.list.assert_called_once_with(
        owner_id="user-1",
        search="financial",
        file_extension="pdf",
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


def test_delete_document_requires_confirmation(service, repository, storage):
    repository.get_by_id.return_value = {
        "id": "doc-1",
        "owner_id": "user-1",
        "storage_key": "abc123.pdf",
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


def test_delete_document_not_found(service, repository):
    repository.delete.return_value = False

    with pytest.raises(AppException) as exc:
        service.delete_document("doc-1", "user-1")

    assert exc.value.status_code == 404



def test_delete_document_not_found(service, repository, storage):
    repository.get_by_id.return_value = None

    with pytest.raises(AppException) as exc:
        service.delete_document("doc-1", "user-1")

    assert exc.value.status_code == 404
    repository.delete.assert_not_called()
    storage.delete.assert_not_called()