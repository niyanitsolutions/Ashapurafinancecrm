"""Partner KYC routes; Employee permissions are deliberately not used or extended."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import Response

from app.config.database import get_database
from app.config.redis import get_redis
from app.core.exceptions import ConflictError, ForbiddenError
from app.core.pagination import PageParams, page_params
from app.core.response import ApiResponse, ResponseMeta
from app.features.auth.dependencies import get_current_active_user
from app.features.auth.models import User
from app.features.referral_partner_management.dependencies import (
    require_owner,
    require_referral_partner,
)
from app.features.referral_partner_management.kyc import PartnerKycService, public_row
from app.features.referral_partner_management.kyc_schemas import (
    AcceptAgreements,
    DocumentReview,
    KycPublish,
    KycReview,
    KycSubmit,
    default_fields,
)
from app.features.referral_partner_management.portal_service import (
    AttributionCorrection,
    LinkClaim,
    LinkLifecycle,
    LinkRequest,
    ManualReferral,
    PartnerPortalService,
    PartnerProfileUpdate,
    PartnerSettings,
    ReferralAction,
    ReferralEdit,
    partner_application_view,
)
from app.features.referral_partner_management.session_db import PartnerRoute
from app.middleware.rate_limit import enforce_rate_limit
from app.utils.datetime import utc_now

router = APIRouter(tags=["partner_portal"], route_class=PartnerRoute)
Owner = Annotated[User, Depends(require_owner)]
Partner = Annotated[User, Depends(require_referral_partner)]
Page = Annotated[PageParams, Depends(page_params)]
Current = Annotated[User, Depends(get_current_active_user)]


def service(db=Depends(get_database)):
    return PartnerKycService(db)


Service = Annotated[PartnerKycService, Depends(service)]


def portal_service(db=Depends(get_database), redis=Depends(get_redis)):
    return PartnerPortalService(db, redis)


Portal = Annotated[PartnerPortalService, Depends(portal_service)]


def public_link_limit(limit, action):
    async def dependency(request: Request, redis=Depends(get_redis)):
        # Share one IP bucket across tokens; random token paths cannot reset it.
        path = "/api/v1/partner-links/" + action
        scope = {**request.scope, "path": path, "raw_path": path.encode(), "query_string": b""}
        await enforce_rate_limit(Request(scope), redis, limit=limit)

    return Depends(dependency)


@router.post("/referral-partners/portal/referrals/{application_id}/attribution-correction")
async def correct_attribution(application_id: str, payload: AttributionCorrection, svc: Portal, actor: Owner):
    return ApiResponse.ok(await svc.correct_attribution(application_id, payload, actor))


@router.get("/referral-partners/portal/settings/{partner_id}")
async def partner_settings(partner_id: str, svc: Service, actor: Owner):
    return ApiResponse.ok(public_row(await svc.partner(actor, partner_id)))


@router.put("/referral-partners/portal/settings/{partner_id}")
async def configure_partner(partner_id: str, payload: PartnerSettings, svc: Portal, actor: Owner):
    return ApiResponse.ok(await svc.settings(partner_id, payload, actor))


@router.put("/referral-partners/portal/profile/{partner_id}")
async def update_partner_profile(partner_id: str, payload: PartnerProfileUpdate, svc: Portal, actor: Owner):
    return ApiResponse.ok(await svc.update_profile(partner_id, payload, actor))


@router.get("/referral-partners/me/referral-access")
async def referral_access(svc: Portal, actor: Partner):
    partner = await PartnerKycService(svc.db).partner(actor)
    try:
        await svc.eligible(actor, reserve=False)
        allowed, reason = True, None
    except ForbiddenError as exc:
        allowed, reason = False, exc.message
    return ApiResponse.ok({"allowed": allowed, "reason": reason,
                           "approval_status": partner["approval_status"],
                           "kyc_status": partner.get("kyc_status", "pending")})


@router.get("/referral-partners/me/referral-products")
async def referral_products(svc: Portal, actor: Partner):
    partner = await PartnerKycService(svc.db).partner(actor)
    query = {"status": "active", "is_deleted": False}
    if partner.get("allowed_product_ids"):
        from app.utils.helpers import to_object_id

        query["_id"] = {"$in": [to_object_id(value) for value in partner["allowed_product_ids"]]}
    rows = await svc.db.loan_products.find(query, {"name": 1}).sort("name", 1).limit(500).to_list(500)
    return ApiResponse.ok([public_row(row) for row in rows])


@router.post("/referral-partners/me/referrals")
async def create_manual_referral(payload: ManualReferral, svc: Portal, actor: Partner):
    try:
        return ApiResponse.ok(await svc.manual(payload, actor))
    except ConflictError:
        await svc.record_referral_exception(actor, payload.request_key, product_id=payload.product_id, mobile=payload.mobile)
        raise


@router.get("/referral-partners/me/referrals")
async def own_referrals(svc: Portal, actor: Partner, page: Page):
    partner = await PartnerKycService(svc.db).partner(actor)
    query = {"partner_attribution.partner_id": str(partner["_id"]), "is_deleted": False}
    total = await svc.db.applications.count_documents(query)
    rows = await svc.db.applications.find(query, {"form_data": 0, "pending_profile": 0}).sort("created_at", -1).skip(page.skip).limit(page.page_size).to_list(page.page_size)
    from app.utils.helpers import to_object_id

    customers = {str(item["_id"]): item async for item in svc.db.customers.find({"_id": {"$in": [to_object_id(row["customer_id"]) for row in rows if row.get("customer_id")]}, "is_deleted": False}, {"full_name": 1, "mobile": 1, "customer_code": 1})}
    products = {str(item["_id"]): item["name"] async for item in svc.db.loan_products.find({"_id": {"$in": [to_object_id(row["product_id"]) for row in rows]}}, {"name": 1})}
    cases = {item["application_id"]: item async for item in svc.db.application_workflows.find({"application_id": {"$in": [str(row["_id"]) for row in rows]}, "is_deleted": False}, {"application_id": 1, "current_status": 1})}
    from app.features.daily_operations.follow_status import effective_status
    from app.utils.datetime import utc_now

    followups = {item["application_id"]: item async for item in svc.db.daily_follow_ups.find({"working_key": {"$in": [f"application:{row['_id']}" for row in rows]}, "is_deleted": False}, {"application_id": 1, "status": 1, "status_label": 1, "due_date": 1})}
    result = []
    for row in rows:
        customer = customers.get(row.get("customer_id"), {})
        case = cases.get(str(row["_id"]), {})
        case_status = case.get("current_status")
        external = case_status if case_status in {"disbursed", "rejected"} else ("document_collection" if row["partner_attribution"].get("released_at") and case_status in {None, "new_customer", "documents_pending"} else ("under_review" if row["partner_attribution"].get("released_at") else row["partner_attribution"]["state"]))
        followup = followups.get(str(row["_id"]))
        if followup and row["partner_attribution"].get("released_at") and case_status not in {"disbursed", "rejected"}:
            status = effective_status(followup["status"], followup.get("due_date"), utc_now())
            permitted = {"FOLLOW UP": "follow_up", "FOLLOW UP PENDING": "follow_up_pending", "NEXT FOLLOW UP": "next_follow_up", "CASE ON HOLD WITH REASON": "on_hold", "Re-Eligible": "re_eligible", "DISBURSE": "disbursed", "REJECTED": "rejected", "REJECTED WITH REASON": "rejected"}
            external = permitted.get(status, "under_review")
            if status not in permitted and str(followup.get("status_label") or "").strip().casefold() in {"follow up", "follow-up"}:
                external = "follow_up"
        result.append({**partner_application_view(row), "customer_name": customer.get("full_name"), "mobile": customer.get("mobile"), "customer_code": customer.get("customer_code"), "product_name": products.get(row["product_id"]), "application_status": external})
    return ApiResponse.ok(result, meta=ResponseMeta(pagination=page.build_meta(total)))


@router.get("/referral-partners/me/referrals/{application_id}")
async def own_referral(application_id: str, svc: Portal, actor: Partner, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return ApiResponse.ok(await svc.detail(application_id, actor))


@router.patch("/referral-partners/me/referrals/{application_id}")
async def edit_referral(application_id: str, payload: ReferralEdit, svc: Portal, actor: Partner):
    return ApiResponse.ok(await svc.edit(application_id, payload, actor))


@router.post("/referral-partners/me/referrals/{application_id}/action")
async def submit_referral(application_id: str, payload: ReferralAction, svc: Portal, actor: Partner):
    return ApiResponse.ok(await svc.action(application_id, payload, actor))


@router.post("/referral-partners/me/referrals/{application_id}/documents")
async def upload_referral_document(
    application_id: str, svc: Portal, actor: Partner, file: Annotated[UploadFile, File()],
    document_type_id: Annotated[str, Form()], side: Annotated[str | None, Form()] = None,
    pdf_password: Annotated[str | None, Form()] = None,
    version: Annotated[int | None, Form(ge=1)] = None,
):
    return ApiResponse.ok(await svc.upload_document(application_id, document_type_id, side, file, pdf_password, actor, version=version))


@router.get("/referral-partners/me/referrals/{application_id}/documents/{document_id}")
async def referral_document(application_id: str, document_id: str, svc: Portal, actor: Partner, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return ApiResponse.ok(await svc.document_url(application_id, document_id, actor))


@router.post("/referral-partners/me/customer-links")
async def create_customer_link(payload: LinkRequest, svc: Portal, actor: Partner):
    return ApiResponse.ok(await svc.link(payload, actor))


@router.get("/referral-partners/me/customer-links")
async def own_customer_links(svc: Portal, actor: Partner, page: Page):
    partner = await PartnerKycService(svc.db).partner(actor)
    query = {"partner_id": str(partner["_id"])}
    total = await svc.db.partner_customer_links.count_documents(query)
    rows = await svc.db.partner_customer_links.find(query).sort([("created_at", -1), ("_id", -1)]).skip(page.skip).limit(page.page_size).to_list(page.page_size)
    from bson import ObjectId
    ids = [ObjectId(row["product_id"]) for row in rows if ObjectId.is_valid(row.get("product_id"))]
    products = {str(product["_id"]): product["name"] async for product in svc.db.loan_products.find({"_id": {"$in": ids}}, {"name": 1})}
    return ApiResponse.ok([{**svc.link_view(row), "product_name": products.get(row["product_id"], "Unavailable product")} for row in rows], meta=ResponseMeta(pagination=page.build_meta(total)))


@router.post("/referral-partners/portal/customer-links/{link_id}/revoke")
async def revoke_customer_link(link_id: str, svc: Portal, actor: Owner):
    from app.features.referral_partner_management.kyc import audit
    from app.utils.helpers import to_object_id

    async with await svc.db.client.start_session() as session, session.start_transaction():
        row = await svc.db.partner_customer_links.find_one({"_id": to_object_id(link_id), "is_deleted": False}, session=session)
        if not row:
            from app.core.exceptions import NotFoundError

            raise NotFoundError("Referral link not found.")
        await svc.db.partner_customer_links.update_one({"_id": row["_id"]}, {"$set": {"status": "revoked", "revoked_at": utc_now(), "revoked_by": actor.require_id()}}, session=session)
        await audit(svc.db, session, actor, "partner_link_revoked", partner_id=row["partner_id"], link_id=link_id)
    return ApiResponse.ok({"revoked": True})


@router.get("/partner-links/{token}", dependencies=[public_link_limit(20, "resolve")])
async def public_link(token: str, svc: Portal):
    row = await svc.load_link(token)
    from app.utils.helpers import to_object_id

    product = await svc.db.loan_products.find_one({"_id": to_object_id(row["product_id"]), "status": "active", "is_deleted": False}, {"name": 1})
    partner = await svc.db.referral_partners.find_one({"_id": to_object_id(row["partner_id"])}, {"full_name": 1})
    return ApiResponse.ok({"product_id": row["product_id"], "partner_name": (partner or {}).get("full_name", "Referring Partner"), "product_name": product["name"] if product else "Unavailable product", "expires_at": row["expires_at"], "status": row["status"]})


@router.post("/partner-links/{token}/claim", dependencies=[public_link_limit(10, "claim")])
async def claim_customer_link(token: str, payload: LinkClaim, svc: Portal, actor: Current):
    try:
        return ApiResponse.ok(await svc.claim(token, payload, actor))
    except ConflictError:
        await svc.record_referral_exception(actor, payload.request_key, token=token)
        raise


@router.get("/referral-partners/kyc/configuration/defaults")
async def defaults(actor: Owner):
    return ApiResponse.ok({"fields": [field.model_dump() for field in default_fields()], "agreement_ids": [], "aadhaar_format": "either"})


@router.get("/referral-partners/kyc/configuration")
async def current_configuration(svc: Service, actor: Owner, version_id: str | None = None):
    return ApiResponse.ok(public_row(await svc.configuration(version_id)))


@router.post("/referral-partners/kyc/configuration")
async def publish_configuration(payload: KycPublish, svc: Service, actor: Owner):
    return ApiResponse.ok(await svc.publish(payload, actor))


@router.post("/referral-partners/kyc/agreements")
async def upload_agreement(svc: Service, actor: Owner, file: Annotated[UploadFile, File()]):
    return ApiResponse.ok(await svc.upload(actor, file, "agreement", agreement=True))


@router.get("/referral-partners/kyc/review")
async def review_queue(svc: Service, actor: Owner, page: Page, status: str | None = None, search: str | None = None):
    import re

    query = {"is_deleted": False}
    if status:
        if status == "pending":
            query["$and"] = [{"$or": [{"kyc_status": "pending"}, {"kyc_status": {"$exists": False}}]}]
        else:
            query["kyc_status"] = status
    if search:
        query["$or"] = [{key: {"$regex": re.escape(search), "$options": "i"}} for key in ("full_name", "mobile", "partner_code")]
    count = await svc.db.referral_partners.count_documents(query)
    items = await svc.db.referral_partners.find(query).sort("updated_at", -1).skip(page.skip).limit(page.page_size).to_list(page.page_size)
    return ApiResponse.ok([public_row(item) for item in items], meta=ResponseMeta(pagination=page.build_meta(count)))


@router.get("/referral-partners/kyc/review/{partner_id}")
async def inspect_kyc(partner_id: str, svc: Service, actor: Owner):
    return ApiResponse.ok(await svc.get(actor, partner_id))


@router.post("/referral-partners/kyc/review/{partner_id}")
async def review_kyc(partner_id: str, payload: KycReview, svc: Service, actor: Owner):
    return ApiResponse.ok(await svc.review(partner_id, payload, actor))


@router.get("/referral-partners/kyc/review/{partner_id}/sensitive")
async def sensitive_review(partner_id: str, svc: Service, actor: Owner, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return ApiResponse.ok(await svc.sensitive_review_values(partner_id, actor))


@router.post("/referral-partners/kyc/documents/{document_id}/review")
async def review_document(document_id: str, payload: DocumentReview, svc: Service, actor: Owner):
    return ApiResponse.ok(await svc.review_document(document_id, payload, actor))


@router.get("/referral-partners/me/kyc/configuration")
async def own_configuration(svc: Service, actor: Partner, version_id: str | None = None):
    await svc.partner(actor)
    if version_id:
        own = await svc.db.partner_kyc.find_one({"partner_id": str((await svc.partner(actor))["_id"])})
        if not own or own["form_version_id"] != version_id:
            from app.core.exceptions import ForbiddenError

            raise ForbiddenError("This form version is not assigned to your KYC.")
    return ApiResponse.ok(public_row(await svc.configuration(version_id)))


@router.get("/referral-partners/me/kyc")
async def own_kyc(svc: Service, actor: Partner):
    return ApiResponse.ok(await svc.get(actor))


async def kyc_history_page(svc, actor, page, kind, partner_id=None):
    partner = await svc.partner(actor, partner_id)
    pid = str(partner["_id"])
    names = {"documents": "partner_kyc_documents", "submissions": "partner_kyc_submissions", "reviews": "audit_logs"}
    query = {"metadata.partner_id": pid, "event_type": {"$regex": "^partner_kyc"}} if kind == "reviews" else {"partner_id": pid}
    collection = svc.db[names[kind]]
    count = await collection.count_documents(query)
    rows = await collection.find(query, {"answers_encrypted": 0, "s3_key": 0, "s3_version_id": 0}).sort([("submitted_at" if kind == "submissions" else "created_at", -1), ("_id", -1)]).skip(page.skip).limit(page.page_size).to_list(page.page_size)
    items = [await svc.submission_view(row, count - page.skip - index) for index, row in enumerate(rows)] if kind == "submissions" else [public_row(row) for row in rows]
    return ApiResponse.ok(items, meta=ResponseMeta(pagination=page.build_meta(count)))


@router.get("/referral-partners/me/kyc/history")
async def own_kyc_history(svc: Service, actor: Partner, page: Page, kind: Literal["documents", "reviews", "submissions"] = "documents"):
    return await kyc_history_page(svc, actor, page, kind)


@router.get("/referral-partners/kyc/review/{partner_id}/history")
async def review_kyc_history(partner_id: str, svc: Service, actor: Owner, page: Page, kind: Literal["documents", "reviews", "submissions"] = "documents"):
    return await kyc_history_page(svc, actor, page, kind, partner_id)


@router.put("/referral-partners/me/kyc")
async def save_kyc(payload: KycSubmit, svc: Service, actor: Partner):
    return ApiResponse.ok(await svc.save(payload, actor, submit=False))


@router.post("/referral-partners/me/kyc/submit")
async def submit_kyc(payload: KycSubmit, svc: Service, actor: Partner):
    return ApiResponse.ok(await svc.save(payload, actor, submit=True))


@router.post("/referral-partners/me/kyc/documents")
async def upload_document(
    svc: Service, actor: Partner, file: Annotated[UploadFile, File()],
    field_key: Annotated[str, Form()], form_version_id: Annotated[str, Form()],
    pdf_password: Annotated[str | None, Form()] = None,
    consent: Annotated[bool, Form()] = False,
):
    return ApiResponse.ok(await svc.upload(actor, file, field_key, form_version_id, pdf_password, consent=consent))


@router.get("/referral-partners/me/kyc/terms")
async def current_terms(svc: Service, actor: Partner):
    return ApiResponse.ok(await svc.terms(actor))


@router.post("/referral-partners/me/kyc/terms")
async def accept_terms(payload: AcceptAgreements, svc: Service, actor: Partner):
    return ApiResponse.ok(await svc.accept_terms(payload, actor))


@router.get("/referral-partners/kyc/documents/{document_id}/content")
async def owner_document(document_id: str, svc: Service, actor: Owner):
    data, mime = await svc.download(document_id, actor)
    return Response(data, media_type=mime, headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Content-Disposition": "attachment", "Content-Security-Policy": "sandbox"})


@router.get("/referral-partners/me/kyc/documents/{document_id}/content")
async def own_document(document_id: str, svc: Service, actor: Partner):
    data, mime = await svc.download(document_id, actor)
    return Response(data, media_type=mime, headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Content-Disposition": "attachment", "Content-Security-Policy": "sandbox"})


@router.get("/referral-partners/me/referrals/{application_id}/document-history/{document_type_id}")
async def referral_document_history(application_id: str, document_type_id: str, svc: Portal, actor: Partner, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return ApiResponse.ok(await svc.document_history(application_id, document_type_id, actor))


@router.post("/referral-partners/me/referrals/{application_id}/document-not-available/{document_type_id}")
async def referral_document_not_available(application_id: str, document_type_id: str, payload: dict, svc: Portal, actor: Partner):
    return ApiResponse.ok(await svc.not_available(application_id, document_type_id, actor, payload.get("version")))


@router.post("/referral-partners/me/customer-links/{link_id}/action")
async def manage_customer_link(link_id: str, payload: LinkLifecycle, svc: Portal, actor: Partner):
    from pymongo.errors import OperationFailure

    from app.core.exceptions import ConflictError
    try:
        return ApiResponse.ok(await svc.manage_link(link_id, payload, actor))
    except OperationFailure as exc:
        if exc.has_error_label("TransientTransactionError"):
            raise ConflictError("Link changed concurrently. Refresh and retry.") from None
        raise
