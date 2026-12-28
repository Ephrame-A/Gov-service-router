"""The review gate keeps officer submissions out of citizen search."""

import uuid
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.agent.retrieval import retrieve_candidates
from app.routers.admin import approve_service, reject_service
from app.db.models import Institution, Office
from app.routers.institutions import create_institution, create_service
from app.schemas import InstitutionCreate, ServiceCreate, ServiceRejectRequest


def review_record():
    service = SimpleNamespace(
        id=uuid.uuid4(), department_id=uuid.uuid4(), office_id=None,
        name="Passport replacement", description="Replace a lost passport",
        example_phrasings=["I lost my passport"], required_documents=["ID"],
        typical_duration=None, fees=None, embedding=None,
        review_status="pending", review_note=None,
    )
    return service, SimpleNamespace(name="Passport desk"), SimpleNamespace(name="Immigration")


@pytest.mark.asyncio
async def test_admin_created_institution_saves_office_address():
    db = AsyncMock()
    db.add = MagicMock()

    async def assign_id():
        db.add.call_args_list[0].args[0].id = uuid.uuid4()

    async def set_created_at(institution):
        institution.created_at = datetime.now(timezone.utc)

    db.flush.side_effect = assign_id
    db.refresh.side_effect = set_created_at
    response = await create_institution(
        InstitutionCreate(name="Verified Agency", type="federal", office_address="Churchill Avenue, Addis Ababa"),
        db=db,
        user=SimpleNamespace(role="admin"),
    )

    assert response.office_address == "Churchill Avenue, Addis Ababa"
    assert isinstance(db.add.call_args_list[0].args[0], Institution)
    assert isinstance(db.add.call_args_list[1].args[0], Office)
    assert db.add.call_args_list[1].args[0].address == response.office_address


@pytest.mark.asyncio
async def test_officer_submission_starts_pending():
    department = SimpleNamespace(id=uuid.uuid4(), institution_id=uuid.uuid4())
    result = MagicMock()
    result.scalar_one_or_none.return_value = department
    db = AsyncMock()
    db.execute.return_value = result
    db.add = MagicMock()

    async def assign_id(service):
        service.id = uuid.uuid4()

    db.refresh.side_effect = assign_id
    with patch("app.routers.institutions._check_institution_access", new=AsyncMock()), patch(
        "app.routers.institutions._first_office", new=AsyncMock(return_value=SimpleNamespace(id=uuid.uuid4()))
    ):
        response = await create_service(
            ServiceCreate(department_id=str(department.id), name="Passport replacement", description="Replace a lost passport"),
            db=db,
            user=SimpleNamespace(role="officer", institution_id=department.institution_id),
        )

    assert response.review_status == "pending"
    assert response.has_embedding is False
    db.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_admin_approval_indexes_service():
    service, department, institution = review_record()
    db = AsyncMock()
    with patch("app.routers.admin._service_for_review", new=AsyncMock(return_value=(service, department, institution))), patch(
        "app.agent.embeddings.get_embedding", new=AsyncMock(return_value=[0.1] * 384)
    ):
        response = await approve_service(str(service.id), db=db, user=SimpleNamespace(role="admin"))

    assert response.review_status == "approved"
    assert response.has_embedding is True
    db.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_admin_rejection_records_reason_and_removes_embedding():
    service, department, institution = review_record()
    service.embedding = [0.1] * 384
    db = AsyncMock()
    with patch("app.routers.admin._service_for_review", new=AsyncMock(return_value=(service, department, institution))):
        response = await reject_service(
            str(service.id), ServiceRejectRequest(reason="Please confirm the required ID."),
            db=db, user=SimpleNamespace(role="admin"),
        )

    assert response.review_status == "rejected"
    assert response.review_note == "Please confirm the required ID."
    assert response.has_embedding is False


@pytest.mark.asyncio
async def test_citizen_retrieval_filters_unapproved_services():
    db = AsyncMock()
    result = MagicMock()
    result.fetchall.return_value = []
    db.execute.return_value = result
    with patch("app.agent.retrieval.get_embedding", new=AsyncMock(return_value=[0.1] * 384)):
        assert await retrieve_candidates("I lost my passport", db) == []
    query = str(db.execute.call_args.args[0])
    assert "s.review_status = 'approved'" in query
    assert "i.is_approved = TRUE" in query
