"""Authorized employee context around the canonical customer application services."""

import secrets
from types import SimpleNamespace
from typing import Annotated, Any

from bson import ObjectId
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from pymongo.errors import DuplicateKeyError, OperationFailure

from app.core.exceptions import ConflictError, ForbiddenError, ValidationError
from app.core.response import ApiResponse
from app.features.access_control.permission_engine import PermissionEngine
from app.features.auth.models import User
from app.features.customer.dependencies import CurrentUserDep, get_customer_service
from app.features.customer.schemas import SubmitApplicationRequest, UpdateApplicationRequest
from app.features.customer.service import CustomerService
from app.features.referral_partner_management.session_db import PartnerSessionDB

router = APIRouter()
Service = Annotated[CustomerService, Depends(get_customer_service)]


async def authorize(service, actor, action):
    if actor.role not in {"owner", "employee"}:
        raise ForbiddenError("Employee access is required.")
    engine = PermissionEngine(service._db)
    for module, resource, verb in [
        ("customer", "customers", action),
        ("customer", "customers", "view"),
        ("leads", "leads", "create" if action == "create" else "view"),
    ]:
        if not await engine.has_permission(actor, module=module, resource=resource, action=verb):
            raise ForbiddenError(f"{resource} {verb} permission is required.")


class IntakeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mobile: str = Field(pattern=r"^[6-9][0-9]{9}$")
    product_id: str = Field(pattern=r"^[a-fA-F0-9]{24}$")
    request_key: str = Field(pattern=r"^[a-f0-9-]{36}$")
    employee_id: str | None = Field(default=None, pattern=r"^[a-fA-F0-9]{24}$")
    assign_to_self: bool = False
    form_data: dict[str, Any]
    profile: dict[str, Any] = Field(default_factory=dict)


async def create(service, payload, actor):
    await authorize(service, actor, "create")
    from app.features.customer.application_onboarding import profile, save_pending
    from app.features.customer.field_validation import validate_form_data
    from app.security.password import hash_password
    from app.shared.customer_identity import normalized_name

    products = await service.list_active_products("loan")
    if payload.product_id not in {p.require_id() for p in products}:
        raise ValidationError("Choose an available loan product.")
    schema = await service.get_form_definition("loan", payload.product_id)
    from app.features.customer.application_edit import validate_fields

    field_errors = {}
    validate_fields(schema.fields, payload.form_data, field_errors)
    if field_errors:
        raise ValidationError(" ".join(field_errors.values()))
    errors = validate_form_data(schema.fields, payload.form_data)
    for group in schema.repeatable_groups:
        blocks = payload.form_data.get(group.key) or []
        if not isinstance(blocks, list) or not all(isinstance(block, dict) for block in blocks):
            raise ValidationError(f"Check {group.label} entries.")
        if len(blocks) < group.min_count or (
            group.max_count is not None and len(blocks) > group.max_count
        ):
            errors.append(f"Check {group.label} entries.")
        for block in blocks:
            validate_fields(group.fields, block, field_errors)
            errors.extend(validate_form_data(group.fields, block))
    if field_errors:
        errors.extend(field_errors.values())
    if errors:
        raise ValidationError(" ".join(errors))
    details = profile(
        SimpleNamespace(
            form_data=payload.form_data, pending_profile=save_pending(None, payload.profile)
        ),
        schema,
        None,
    )
    from app.features.customer.assisted_pin import birth_date

    birth_date(details.date_of_birth)
    employee = await service._db.employees.find_one(
        {"user_id": actor.require_id(), "is_deleted": False, "status": "active"}
    )
    own_id = str(employee["_id"]) if employee else None
    assigned = payload.employee_id or (own_id if payload.assign_to_self else None)
    if payload.assign_to_self and not own_id:
        raise ValidationError("An active employee profile is required to assign to yourself.")
    if actor.role != "owner" and assigned and assigned != own_id:
        raise ForbiddenError("Explicit assignment must use your own employee account.")
    if assigned:
        assignee = await service._db.employees.find_one(
            {"_id": ObjectId(assigned), "is_deleted": False, "status": "active"}
        )
        if not assignee or not await service._db.users.find_one(
            {
                "_id": ObjectId(assignee["user_id"]),
                "role": "employee",
                "status": "active",
                "is_deleted": False,
            }
        ):
            raise ValidationError("Choose an active employee account.")

    # A transaction covers identity, encrypted profile, draft, ownership and audit.
    async def persist(session):
        bound = CustomerService(PartnerSessionDB(service._db, session), service._redis)
        # Existing creation_key uniqueness is the transport retry boundary.
        import hashlib

        identity = f"staff:{actor.require_id()}:{payload.request_key}"
        key = hashlib.sha256(identity.encode()).hexdigest()
        old = await bound._db.applications.find_one({"creation_key": key, "is_deleted": False})
        if old:
            if old.get("created_by") != actor.require_id():
                raise ForbiddenError("This intake receipt belongs to another employee.")
            return await bound._applications.find_by_id(str(old["_id"]))
        user = await bound._users.find_by_mobile(payload.mobile)
        if user:
            if user.role != "customer" or user.is_deleted or user.status != "active":
                raise ConflictError("This contact cannot be used for a customer application.")
            customer = await bound._customers.find_by_user_id(user.require_id())
            if customer:
                await bound.get_customer_for_staff(customer.require_id(), actor)
                if normalized_name(customer.full_name) != normalized_name(details.full_name):
                    raise ConflictError(
                        "The contact belongs to a different customer. Review the existing identity."
                    )
            elif actor.role != "owner":
                raise ForbiddenError(
                    "An existing account without a linked customer requires Owner review."
                )
        else:
            user = User(
                mobile=payload.mobile,
                role="customer",
                password_hash=hash_password(secrets.token_urlsafe(24)),
                is_mobile_verified=False,
                must_change_password=True,
                created_by=actor.require_id(),
            )
            user.id = await bound._users.insert(user)
            customer = None
        # Employee-entered contact is not proof that historical same-phone leads
        # belong to this account. Retain only already established exact links.
        customer = customer or await bound._create_customer_from_profile(
            details, user, converted_from_lead_id=None, _link_mobile_leads=False
        )
        initial_owner = assigned
        if not initial_owner:
            initial_owner = await bound._resolve_initial_assigned_to(
                user.mobile,
                "loan",
                payload.product_id,
                linked_user_id=user.require_id(),
                linked_customer_id=customer.require_id(),
            )
        app = await bound._create_application(
            user_id=user.require_id(),
            customer_id=customer.require_id(),
            lead_id=None,
            product_category="loan",
            product_id=payload.product_id,
            form_definition=schema,
            actor=actor,
            initial_assigned_to=initial_owner,
            _defer_auto_assignment=True,
        )
        await bound._db.applications.update_one(
            {"_id": ObjectId(app.require_id())}, {"$set": {"creation_key": key}}
        )
        from app.features.customer.assisted_pin import initialize

        await initialize(bound._db, user.require_id(), customer.require_id(), details.date_of_birth or customer.date_of_birth, actor, app.require_id())
        if initial_owner:
            app = await bound.assign_application(app.require_id(), initial_owner, actor)
        return await bound.update_application(
            app.require_id(),
            UpdateApplicationRequest(form_data=payload.form_data),
            actor,
            _authorized_application=app,
        )

    try:
        async with await service._db.client.start_session() as session:
            # The callback contains only transactional Mongo writes; the driver can
            # retry transient creation conflicts without repeating external effects.
            app = await session.with_transaction(persist)
    except (DuplicateKeyError, OperationFailure) as exc:
        if isinstance(exc, OperationFailure) and not exc.has_error_label(
            "TransientTransactionError"
        ):
            raise
        raise ConflictError(
            "Concurrent customer creation. Retry with the same request key."
        ) from None

    # Assign only committed, newly pending intake. The existing durable pending flag
    # covers a crash here. Disabled/historical unassigned receipts are not reprocessed.
    if app.auto_assignment_eligible and app.assignment_pending and not app.assigned_to:
        from app.features.leads.auto_assignment import AutoAssignment

        await AutoAssignment(service._db).assign("applications", app.require_id(), actor)
    return await service._applications.find_by_id(app.require_id()) or app


@router.get("/staff-customer-intake/products")
async def products(service: Service, actor: CurrentUserDep):
    await authorize(service, actor, "create")
    from app.features.system_settings.schemas import NamedMasterDataResponse

    return ApiResponse.ok(
        [
            NamedMasterDataResponse.model_validate(p.model_dump() | {"id": p.require_id()})
            for p in await service.list_active_products("loan")
        ]
    )


@router.post("/staff-customer-intake")
async def intake(payload: IntakeRequest, service: Service, actor: CurrentUserDep):
    from app.features.customer.router import _resolve_application_response

    app = await create(service, payload, actor)
    own_id = await service._acting_employee_id(actor) if actor.role == "employee" else None
    if actor.role == "employee" and app.assigned_to != own_id:
        # A stable receipt permits transport retries without exposing another owner's
        # form answers or documents, including after a subsequent transfer.
        employee = (
            await service._db.employees.find_one(
                {"_id": ObjectId(app.assigned_to)}, {"display_name": 1}
            )
            if app.assigned_to
            else None
        )
        return ApiResponse.ok(
            {
                "id": app.require_id(),
                "application_code": app.application_code,
                "status": app.status,
                "assigned_to": app.assigned_to,
                "assigned_to_name": (employee or {}).get("display_name"),
                "can_view": False,
            }
        )
    return ApiResponse.ok(await _resolve_application_response(service, app))


@router.post("/applications/{application_id}/staff-submit")
async def staff_submit(application_id: str, service: Service, actor: CurrentUserDep):
    await authorize(service, actor, "edit")
    app = await service.get_application_for_staff(application_id, actor)
    if app.partner_attribution and not app.partner_attribution.get("released_at"):
        raise ConflictError("This referral must use its existing customer submission workflow.")
    if app.customer_id and not await service._db.customers.find_one(
        {"_id": ObjectId(app.customer_id), "user_id": app.user_id, "is_deleted": False}
    ):
        raise ConflictError("The application customer relationship requires Owner review.")
    user = await service._users.find_by_id(app.user_id)
    if not user or user.role != "customer" or user.is_deleted or user.status != "active":
        raise ConflictError("The application account requires Owner review.")
    from app.features.customer.router import _resolve_application_response

    try:
        async with await service._db.client.start_session() as session, session.start_transaction():
            bound = CustomerService(PartnerSessionDB(service._db, session), service._redis)
            await bound.get_application_for_staff(application_id, actor)
            result = await bound.submit_application(
                application_id, SubmitApplicationRequest(), user, _staff_actor=actor
            )
    except OperationFailure as exc:
        if not exc.has_error_label("TransientTransactionError"):
            raise
        raise ConflictError("Application changed. Reload and retry submission.") from None
    return ApiResponse.ok(await _resolve_application_response(service, result))
