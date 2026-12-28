"""Admin endpoints — institution approval queue."""

import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import require_roles
from app.db.models import Department, Institution, Office, Service, User
from app.db.session import get_db
from app.schemas import InstitutionResponse, OfficeAddressUpdate, OfficerResponse, ServiceRejectRequest, ServiceReviewResponse

router = APIRouter()


@router.put("/admin/institutions/{institution_id}/address", response_model=InstitutionResponse)
async def update_institution_address(
    institution_id: str,
    request: OfficeAddressUpdate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_roles("admin")),
):
    try:
        institution_uuid = uuid.UUID(institution_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid institution ID")
    result = await db.execute(select(Institution).where(Institution.id == institution_uuid))
    institution = result.scalar_one_or_none()
    if not institution:
        raise HTTPException(status_code=404, detail="Institution not found")
    address = request.address.strip()
    if not address:
        raise HTTPException(status_code=400, detail="Address is required")
    result = await db.execute(
        select(Office).where(Office.institution_id == institution_uuid).order_by(Office.id).limit(1)
    )
    office = result.scalar_one_or_none()
    if office:
        office.address = address
    else:
        office = Office(institution_id=institution_uuid, address=address)
        db.add(office)
        await db.flush()
        result = await db.execute(
            select(Service)
            .join(Department, Service.department_id == Department.id)
            .where(Department.institution_id == institution_uuid, Service.office_id.is_(None))
        )
        for service in result.scalars().all():
            service.office_id = office.id
    await db.commit()
    return InstitutionResponse(
        id=str(institution.id), name=institution.name, type=institution.type,
        description=institution.description, is_approved=institution.is_approved,
        created_at=institution.created_at.isoformat(), office_address=office.address,
    )


def _review_response(service: Service, department: Department, institution: Institution) -> ServiceReviewResponse:
    return ServiceReviewResponse(
        id=str(service.id),
        department_id=str(service.department_id),
        office_id=str(service.office_id) if service.office_id else None,
        name=service.name,
        description=service.description,
        example_phrasings=service.example_phrasings or [],
        required_documents=service.required_documents or [],
        typical_duration=service.typical_duration,
        fees=service.fees,
        has_embedding=service.embedding is not None,
        review_status=service.review_status,
        review_note=service.review_note,
        department_name=department.name,
        institution_name=institution.name,
    )


@router.get("/admin/pending-services", response_model=list[ServiceReviewResponse])
async def list_pending_services(
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_roles("admin")),
):
    result = await db.execute(
        select(Service, Department, Institution)
        .join(Department, Service.department_id == Department.id)
        .join(Institution, Department.institution_id == Institution.id)
        .where(Service.review_status == "pending")
        .order_by(Service.created_at)
    )
    return [_review_response(service, department, institution) for service, department, institution in result.all()]


async def _service_for_review(service_id: str, db: AsyncSession):
    try:
        service_uuid = uuid.UUID(service_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid service ID")
    result = await db.execute(
        select(Service, Department, Institution)
        .join(Department, Service.department_id == Department.id)
        .join(Institution, Department.institution_id == Institution.id)
        .where(Service.id == service_uuid)
    )
    row = result.one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="Service not found")
    return row


@router.post("/admin/services/{service_id}/approve", response_model=ServiceReviewResponse)
async def approve_service(
    service_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_roles("admin")),
):
    from app.agent.embeddings import get_embedding

    service, department, institution = await _service_for_review(service_id, db)
    if service.review_status != "pending":
        raise HTTPException(status_code=409, detail="Service is not pending review")
    text_parts = [f"Service: {service.name}", f"Description: {service.description}"]
    if service.example_phrasings:
        text_parts.append("Example requests: " + " | ".join(service.example_phrasings))
    service.embedding = await get_embedding("\n".join(text_parts))
    service.review_status = "approved"
    service.review_note = None
    await db.commit()
    return _review_response(service, department, institution)


@router.post("/admin/services/{service_id}/reject", response_model=ServiceReviewResponse)
async def reject_service(
    service_id: str,
    request: ServiceRejectRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_roles("admin")),
):
    service, department, institution = await _service_for_review(service_id, db)
    if service.review_status != "pending":
        raise HTTPException(status_code=409, detail="Service is not pending review")
    reason = request.reason.strip()
    if len(reason) < 5:
        raise HTTPException(status_code=400, detail="A review reason is required")
    service.review_status = "rejected"
    service.review_note = reason
    service.embedding = None
    await db.commit()
    return _review_response(service, department, institution)


@router.get("/admin/officers", response_model=list[OfficerResponse])
async def list_officers(
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_roles("admin")),
):
    result = await db.execute(
        select(User, Institution.name)
        .join(Institution, User.institution_id == Institution.id)
        .where(User.role == "officer")
        .order_by(User.email)
    )
    return [
        OfficerResponse(
            id=str(officer.id),
            email=officer.email,
            role=officer.role,
            institution_id=str(officer.institution_id),
            institution_name=institution_name,
        )
        for officer, institution_name in result.all()
    ]


@router.get("/admin/pending-institutions", response_model=list[InstitutionResponse])
async def list_pending_institutions(
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_roles("admin")),
):
    result = await db.execute(
        select(Institution)
        .where(Institution.is_approved.is_(False))
        .order_by(Institution.created_at.desc())
    )
    return [
        InstitutionResponse(
            id=str(i.id),
            name=i.name,
            type=i.type,
            description=i.description,
            is_approved=i.is_approved,
            created_at=i.created_at.isoformat(),
        )
        for i in result.scalars().all()
    ]


@router.post("/admin/institutions/{institution_id}/approve", response_model=InstitutionResponse)
async def approve_institution(
    institution_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_roles("admin")),
):
    import uuid

    result = await db.execute(
        select(Institution).where(Institution.id == uuid.UUID(institution_id))
    )
    institution = result.scalar_one_or_none()
    if not institution:
        raise HTTPException(status_code=404, detail="Institution not found")

    institution.is_approved = True
    await db.commit()
    await db.refresh(institution)
    return InstitutionResponse(
        id=str(institution.id),
        name=institution.name,
        type=institution.type,
        description=institution.description,
        is_approved=institution.is_approved,
        created_at=institution.created_at.isoformat(),
    )


@router.post("/admin/institutions/{institution_id}/reject", status_code=204)
async def reject_institution(
    institution_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_roles("admin")),
):
    import uuid

    result = await db.execute(
        select(Institution).where(Institution.id == uuid.UUID(institution_id))
    )
    institution = result.scalar_one_or_none()
    if not institution:
        raise HTTPException(status_code=404, detail="Institution not found")

    await db.delete(institution)
    await db.commit()
