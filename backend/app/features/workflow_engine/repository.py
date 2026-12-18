import re
from typing import Any

from pymongo import ReturnDocument

from app.features.customer.ownership import CustomerOwnedRead
from app.features.workflow_engine.models import (
    ApplicationDecision,
    ApplicationNote,
    ApplicationStatusHistory,
    ApplicationWorkflow,
    WorkflowDefinition,
)
from app.shared.base_repository import BaseRepository
from app.utils.datetime import utc_now
from app.utils.helpers import to_object_id

_SEARCH_FIELDS = ("case_code",)


class WorkflowDefinitionRepository(BaseRepository[WorkflowDefinition]):
    collection_name = "workflow_definitions"
    model = WorkflowDefinition

    async def find_by_case_type_status(self, case_type: str, status: str) -> WorkflowDefinition | None:
        doc = await self.collection.find_one({"case_type": case_type, "status": status, "is_deleted": False})
        return self.model.model_validate(doc) if doc else None

    async def find_for_case_type(self, case_type: str) -> list[WorkflowDefinition]:
        return await self.find_many({"case_type": case_type}, limit=50, sort=[("sequence", 1)])


class ApplicationWorkflowRepository(CustomerOwnedRead, BaseRepository[ApplicationWorkflow]):
    collection_name = "application_workflows"
    model = ApplicationWorkflow

    async def counts_by_status(self, *, case_type, assigned_to=None, extra_filter=None):
        query = {"is_deleted": False, "case_type": case_type}
        if assigned_to:
            query["assigned_to"] = assigned_to
        if extra_filter:
            query.update(extra_filter)
        query = await self._ownership_scope(query)
        rows = await self.collection.aggregate([{"$match": query}, {"$group": {"_id": "$current_status", "count": {"$sum": 1}}}]).to_list(None)
        return {row["_id"]: row["count"] for row in rows}

    async def update_if_current(
        self, workflow: ApplicationWorkflow, updates: dict[str, Any], *,
        expected: dict[str, Any], updated_by: str | None,
    ) -> ApplicationWorkflow | None:
        """Claim a transition only while its status and schedule still match the read."""
        doc = await self.collection.find_one_and_update(
            {
                **expected, "_id": to_object_id(workflow.require_id()), "is_deleted": False,
                "case_type": workflow.case_type, "current_status": workflow.current_status,
            },
            {
                "$set": {**updates, "updated_at": utc_now(), "updated_by": updated_by},
                "$inc": {"version": 1},
            },
            return_document=ReturnDocument.AFTER,
        )
        return self.model.model_validate(doc) if doc else None

    async def find_by_application_id(self, application_id: str, *, include_deleted: bool = False) -> ApplicationWorkflow | None:
        query: dict[str, Any] = {"application_id": application_id}
        if not include_deleted:
            query["is_deleted"] = False
        doc = await self.collection.find_one(query)
        return await self._owned_model(doc)

    async def find_existing_application_ids(self, case_type: str, *, include_deleted: bool = False) -> set[str]:
        # `include_deleted=True` for the lazy case-sync (`*Service._sync_new_cases`): the
        # unique index on `application_workflows.application_id` counts SOFT-DELETED rows,
        # so a submitted Application whose case is in the Bin must NOT be re-synced into a
        # brand-new case — that both hits a DuplicateKeyError and resurrects a record the
        # Owner deliberately deleted.
        query: dict[str, Any] = {"case_type": case_type}
        if not include_deleted:
            query["is_deleted"] = False
        cursor = self.collection.find(query, {"application_id": 1})
        return {doc["application_id"] async for doc in cursor}

    async def search_and_filter(
        self,
        *,
        case_type: str,
        search: str | None,
        customer_id: str | None,
        assigned_to: str | None,
        unassigned_only: bool = False,
        status: str | None,
        skip: int,
        limit: int,
        sort: list[tuple[str, int]] | None,
        extra_filter: dict[str, Any] | None = None,
    ) -> tuple[list[ApplicationWorkflow], int]:
        query: dict[str, Any] = {"is_deleted": False, "case_type": case_type}
        if unassigned_only:
            query["assigned_to"] = None
        elif assigned_to:
            query["assigned_to"] = assigned_to
        if status:
            query["current_status"] = status
        if customer_id:
            query["customer_id"] = customer_id
        if search:
            pattern = re.compile(re.escape(search), re.IGNORECASE)
            query["$or"] = [{field: pattern} for field in _SEARCH_FIELDS]
        if extra_filter:
            query.update(extra_filter)

        query = await self._ownership_scope(query)
        total = await self.collection.count_documents(query)
        cursor = self.collection.find(query).skip(skip).limit(limit)
        from app.shared.bounded_reads import page, stable_sort

        cursor = cursor.sort(stable_sort(sort))

        items = await self._owned_models(await page(cursor, limit))
        return items, total

    async def find_for_customer(self, customer_id: str, case_type: str) -> list[ApplicationWorkflow]:
        return await self.find_many({"customer_id": customer_id, "case_type": case_type}, limit=200, sort=[("created_at", -1)])

    async def count_filtered(
        self, *, case_type: str, status: str, assigned_to: str | None = None, unassigned_only: bool = False,
        extra_filter: dict[str, Any] | None = None,
    ) -> int:
        """Same query-building as `search_and_filter`'s status/assigned_to branch,
        without paginating — backs a status-tab count badge (e.g.
        `LoanCaseService.get_counts`) so a count can never disagree with what its
        matching list call actually returns."""
        query: dict[str, Any] = {"is_deleted": False, "case_type": case_type, "current_status": status}
        if unassigned_only:
            query["assigned_to"] = None
        elif assigned_to:
            query["assigned_to"] = assigned_to
        if extra_filter:
            query.update(extra_filter)
        query = await self._ownership_scope(query)
        return await self.collection.count_documents(query)


class ApplicationStatusHistoryRepository(BaseRepository[ApplicationStatusHistory]):
    collection_name = "application_status_history"
    model = ApplicationStatusHistory

    async def find_for_workflow(self, application_workflow_id: str) -> list[ApplicationStatusHistory]:
        return await self.find_many({"application_workflow_id": application_workflow_id}, limit=200, sort=[("created_at", -1)])


class ApplicationNoteRepository(BaseRepository[ApplicationNote]):
    collection_name = "application_notes"
    model = ApplicationNote

    async def find_for_workflow(self, application_workflow_id: str) -> list[ApplicationNote]:
        return await self.find_many({"application_workflow_id": application_workflow_id}, limit=200, sort=[("created_at", -1)])


class ApplicationDecisionRepository(BaseRepository[ApplicationDecision]):
    collection_name = "application_decisions"
    model = ApplicationDecision

    async def find_for_workflow(self, application_workflow_id: str) -> list[ApplicationDecision]:
        return await self.find_many({"application_workflow_id": application_workflow_id}, limit=200, sort=[("created_at", -1)])
