import re
from typing import Any

from app.features.customer.constants import ApplicationStatus
from app.features.customer.models import (
    Application,
    ApplicationDocument,
    ApplicationFormDefinition,
    Customer,
    FormTemplateMaster,
    SecureLink,
)
from app.features.customer.ownership import CustomerOwnedRead
from app.shared.base_repository import BaseRepository
from app.utils.datetime import utc_now
from app.utils.helpers import to_object_id

_SEARCH_FIELDS = ("customer_code", "full_name", "mobile", "email")


class CustomerRepository(CustomerOwnedRead, BaseRepository[Customer]):
    collection_name = "customers"
    model = Customer

    async def find_by_user_id(self, user_id: str) -> Customer | None:
        doc = await self.collection.find_one({"user_id": user_id, "is_deleted": False})
        return await self._owned_model(doc)

    async def find_by_lead_id(self, lead_id: str) -> Customer | None:
        doc = await self.collection.find_one({"converted_from_lead_id": lead_id, "is_deleted": False})
        return await self._owned_model(doc)

    async def search_and_filter(
        self, *, search: str | None, skip: int, limit: int, sort: list[tuple[str, int]] | None
    ) -> tuple[list[Customer], int]:
        query: dict[str, Any] = {"is_deleted": False, "account_deleted_at": None, "account_bin_batch": None}
        if search:
            pattern = re.compile(re.escape(search), re.IGNORECASE)
            query["$or"] = [{field: pattern} for field in _SEARCH_FIELDS]
        query = await self._ownership_scope(query)
        total = await self.collection.count_documents(query)
        cursor = self.collection.find(query).skip(skip).limit(limit)
        from app.shared.bounded_reads import page, stable_sort

        cursor = cursor.sort(stable_sort(sort))

        items = await self._owned_models(await page(cursor, limit))
        return items, total


class ApplicationFormDefinitionRepository(BaseRepository[ApplicationFormDefinition]):
    collection_name = "application_form_definitions"
    model = ApplicationFormDefinition

    async def find_by_product(self, product_category: str, product_id: str) -> ApplicationFormDefinition | None:
        """The shared read every portal's dynamic form uses — only ever returns an
        ACTIVE schema, so an Owner can build/edit a DRAFT without it going live, and
        ARCHIVED retires one without deleting it. Admin lookups (list/edit) use
        `find_by_id`/`find_many` directly and see every status."""
        doc = await self.collection.find_one(
            {"product_category": product_category, "product_id": product_id, "status": "active", "is_deleted": False}
        )
        return self.model.model_validate(doc) if doc else None

    async def find_any_by_product(self, product_category: str, product_id: str) -> ApplicationFormDefinition | None:
        """Status-agnostic — used for the "one schema per product" uniqueness check on
        create, so a DRAFT doesn't let a second schema be created for the same product."""
        doc = await self.collection.find_one({"product_category": product_category, "product_id": product_id, "is_deleted": False})
        return self.model.model_validate(doc) if doc else None

    async def find_all_versions_by_product(self, product_category: str, product_id: str) -> list[ApplicationFormDefinition]:
        """Governance round — every version (active + draft + archived) of a product's
        schema, newest first. Used by Compare (§7) and to resolve one specific
        `version` number for it."""
        return await self.find_many(
            {"product_category": product_category, "product_id": product_id}, limit=500, sort=[("version", -1)]
        )


class FormTemplateMasterRepository(BaseRepository[FormTemplateMaster]):
    """Governance round — the client's official spec per product, written only by
    `scripts/apply_product_schema.py`. No service method here ever creates/updates one
    through an API request; this repository exists so the migration script (which does
    run inside the app's own Motor connection) can reuse the same model validation as
    everything else, not to back a CRUD endpoint."""

    collection_name = "form_template_masters"
    model = FormTemplateMaster

    async def find_by_product(self, product_category: str, product_id: str) -> FormTemplateMaster | None:
        doc = await self.collection.find_one({"product_category": product_category, "product_id": product_id, "is_deleted": False})
        return self.model.model_validate(doc) if doc else None


class ApplicationRepository(CustomerOwnedRead, BaseRepository[Application]):
    collection_name = "applications"
    model = Application

    async def find_for_user(self, user_id: str, *, status: str | None = None) -> list[Application]:
        query: dict[str, Any] = {"user_id": user_id, "is_deleted": False}
        if status:
            query["status"] = status
        return await self.find_many(query, limit=200, sort=[("created_at", -1)])

    async def find_pending_conversion_for_user(self, user_id: str) -> Application | None:
        """Unified onboarding — a Flow-1 (secure-link) application this user has already
        started but not yet converted to a real `Customer`. Used by
        `CustomerService.complete_profile` to link the two the moment the customer
        finishes their one profile step, instead of waiting for submission."""
        doc = await self.collection.find_one(
            {"user_id": user_id, "customer_id": None, "lead_id": {"$ne": None}, "status": ApplicationStatus.DRAFT, "is_deleted": False}
        )
        return self.model.model_validate(doc) if doc else None

    async def find_by_lead_id(self, lead_id: str) -> Application | None:
        """Leads workflow redesign Phase 3 (decision 126) — the reverse lookup
        `claim_secure_link` already does inline (`find_many({"lead_id": ...}, limit=1)`),
        extracted here as a named, reusable read for Module 6A's Document Collection tab
        to resolve which Application (if any) belongs to a given Lead. Most recent first:
        a lead is expected to have at most one Application in practice (`claim_secure_link`
        is itself get-or-create per lead+user), but this stays defensive against an
        unexpected second row rather than assuming uniqueness."""
        results = await self.find_many({"lead_id": lead_id}, limit=1, sort=[("created_at", -1)])
        return results[0] if results else None

    async def find_for_leads(self, lead_ids: list[str]) -> list[Application]:
        """Batched counterpart of `find_by_lead_id`, for list views enriching many Leads
        at once (Document Collection tab) without one query per row."""
        if not lead_ids:
            return []
        return await self.find_many({"lead_id": {"$in": lead_ids}}, limit=len(lead_ids) * 2, sort=[("created_at", -1)])

    async def find_latest_by_customer_and_product(self, customer_id: str, product_category: str, product_id: str) -> Application | None:
        """Fallback join for Document Collection when `find_by_lead_id` finds nothing —
        `Application.lead_id` is only ever set by the secure-link claim flow (Flow 1);
        every application created via `start_application` (Flow 2, and any Flow-1
        customer continuing after profile completion) has `lead_id=None` even though
        `Lead.customer_id`/`Application.customer_id` are reliably linked on both sides
        (see `CustomerService._link_existing_leads_to_customer`). Scoped to
        `product_category`/`product_id` too, not `customer_id` alone, so a customer with
        more than one product's application can't have the wrong one attached to a Lead."""
        results = await self.find_many(
            {"customer_id": customer_id, "product_category": product_category, "product_id": product_id},
            limit=1, sort=[("created_at", -1)],
        )
        return results[0] if results else None

    async def find_for_customers_and_products(self, triples: list[tuple[str, str, str]]) -> list[Application]:
        """Batched counterpart of `find_latest_by_customer_and_product`, for the
        Document Collection list view's fallback pass."""
        if not triples:
            return []
        return await self.find_many(
            {"$or": [{"customer_id": c, "product_category": pc, "product_id": p} for c, pc, p in triples]},
            limit=len(triples) * 2, sort=[("created_at", -1)],
        )

    async def search_and_filter(
        self,
        *,
        search: str | None,
        customer_id: str | None,
        assigned_to: str | None,
        unassigned_only: bool = False,
        status: str | None,
        product_category: str | None,
        skip: int,
        limit: int,
        sort: list[tuple[str, int]] | None,
        lead_id_is_none: bool = False,
        include_partner_drafts: bool = False,
    ) -> tuple[list[Application], int]:
        query: dict[str, Any] = {"is_deleted": False}
        if not include_partner_drafts:
            query["$and"] = [{"$or": [{"partner_attribution": None}, {"partner_attribution.released_at": {"$ne": None}}]}]
        if customer_id:
            query["customer_id"] = customer_id
        if unassigned_only:
            # The "Unassigned Applications" queue — deliberately takes precedence over
            # `assigned_to` (the two are mutually exclusive filters).
            query["assigned_to"] = None
        elif assigned_to:
            query["assigned_to"] = assigned_to
        if status:
            query["status"] = status
        if product_category:
            query["product_category"] = product_category
        # Production fix "DC vs LM" — `LeadService`'s Document Collection tab needs the
        # Lead-less half of its merged list/count (an application with no Lead at all,
        # Flow 2). Additive/default-False: every existing caller is unaffected.
        if lead_id_is_none:
            query["lead_id"] = None
        if search:
            pattern = re.compile(re.escape(search), re.IGNORECASE)
            query["$or"] = [{"application_code": pattern}]

        query = await self._ownership_scope(query)
        total = await self.collection.count_documents(query)
        cursor = self.collection.find(query).skip(skip).limit(limit)
        from app.shared.bounded_reads import page, stable_sort

        cursor = cursor.sort(stable_sort(sort))

        items = await self._owned_models(await page(cursor, limit))
        return items, total


class ApplicationDocumentRepository(BaseRepository[ApplicationDocument]):
    collection_name = "application_documents"
    model = ApplicationDocument

    async def find_for_application(self, application_id: str) -> list[ApplicationDocument]:
        # Unfiltered — full history, including superseded/not-available rows. Only meant
        # as a building block for `find_for_application_and_type` below; every other
        # caller (submission checks, dashboards, the default document list) must use
        # `find_current_for_application` instead so an application with several rounds of
        # re-upload doesn't silently truncate against this limit.
        return await self.find_many({"application_id": application_id}, limit=100)

    async def find_current_for_application(self, application_id: str) -> list[ApplicationDocument]:
        return await self.find_many({"application_id": application_id, "is_current": True}, limit=200)

    async def find_for_application_and_type(self, application_id: str, document_type_id: str) -> list[ApplicationDocument]:
        return await self.find_many({"application_id": application_id, "document_type_id": document_type_id}, limit=50)

    async def supersede_current(
        self, application_id: str, document_type_id: str, *, keep_document_id: str, updated_by: str | None, side: str | None = None,
    ) -> None:
        # Insert-then-sweep: the caller inserts the new row first and passes its id here,
        # so this demotes every OTHER current row for the same (application, document
        # type, side) — including one demoted by a concurrent re-upload that raced this
        # one. Whichever sweep runs last always converges on exactly one current row,
        # unlike a naive find-current-then-demote-then-insert sequence, which can leave
        # two. `side` scopes this to Front & Back uploads (a new "front" must never
        # supersede the current "back") — Mongo's `{"side": None}` filter matches both a
        # missing key and an explicit null, so every pre-existing (non-front-back) row,
        # and every call site that never passes `side`, supersedes exactly as before.
        await self.collection.update_many(
            {
                "application_id": application_id,
                "document_type_id": document_type_id,
                "side": side,
                "is_current": True,
                "_id": {"$ne": to_object_id(keep_document_id)},
            },
            {"$set": {"is_current": False, "updated_at": utc_now(), "updated_by": updated_by}},
        )


class SecureLinkRepository(BaseRepository[SecureLink]):
    collection_name = "secure_links"
    model = SecureLink

    async def find_by_code(self, secure_code: str) -> SecureLink | None:
        doc = await self.collection.find_one({"secure_code": secure_code, "is_deleted": False})
        return self.model.model_validate(doc) if doc else None

    async def code_exists(self, secure_code: str) -> bool:
        return await self.collection.count_documents({"secure_code": secure_code}, limit=1) > 0

    async def find_active_for_lead(self, lead_id: str) -> list[SecureLink]:
        return await self.find_many({"lead_id": lead_id, "status": "active"}, limit=50)

    async def find_latest_for_lead(self, lead_id: str) -> SecureLink | None:
        # `_id` as a tiebreaker: BSON datetimes truncate to millisecond precision, so two
        # links generated in rapid succession (e.g. "Regenerate" clicked twice quickly,
        # or in a fast test) can share an identical stored `created_at` — `_id` embeds a
        # monotonic counter that still orders them correctly when that happens.
        results = await self.find_many({"lead_id": lead_id}, limit=1, sort=[("created_at", -1), ("_id", -1)])
        return results[0] if results else None
