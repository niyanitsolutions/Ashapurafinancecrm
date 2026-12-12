import hashlib
import json
import re
from datetime import UTC, datetime

from bson import ObjectId
from fastapi.encoders import jsonable_encoder
from pymongo.errors import DuplicateKeyError

from app.core.exceptions import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    UnauthorizedError,
    ValidationError,
)
from app.features.access_control.permission_engine import PermissionEngine
from app.features.auth.models import User
from app.features.auth.role_context import effective_user
from app.features.referral_partner_management.session_db import PartnerSessionDB
from app.shared.base_document import BaseDocument
from app.utils.datetime import now_ist, utc_now

from .schemas import STAGES, SUCCESS, overall


def oid(value):
    if not ObjectId.is_valid(value):
        raise ValidationError("Invalid Dev Tracker ID.")
    return ObjectId(value)


def day(value):
    return datetime.combine(value, datetime.min.time(), UTC) if value else None


def public(row):
    if isinstance(row, list):
        return [public(item) for item in row]
    if isinstance(row, dict):
        return {
            ("id" if key == "_id" else key): public(
                sorted(value, key=lambda stage: list(STAGES).index(stage["type"]))
                if key == "stages"
                else value
            )
            for key, value in row.items()
            if key not in {"scope_id", "fingerprint", "request_key", "mutation"}
        }
    if isinstance(row, ObjectId):
        return str(row)
    return jsonable_encoder(row)


def fingerprint(payload):
    values = payload.model_dump(mode="json", exclude={"request_key"})
    # Keep pre-name-field idempotency keys valid for legacy ID-only callers.
    if values.get("developer_name") is None:
        values.pop("developer_name", None)
    return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()


class Tracker:
    def __init__(self, db):
        self.db = db
        # The existing CRM has database isolation, not request-supplied tenant IDs.
        self.scope = db.name

    async def allow(self, actor, resource="tasks", action="view"):
        if actor.role == "employee" and not await self.db.employees.find_one(
            {"user_id": actor.require_id(), "status": "active", "is_deleted": False},
            {"_id": 1},
        ):
            raise ForbiddenError("An active employee profile is required.")
        if actor.role not in {"owner", "employee"} or not await PermissionEngine(
            self.db
        ).has_permission(actor, module="dev_tracker", resource="tasks", action="view"):
            raise ForbiddenError("Dev Tracker access is not granted.")
        if (resource != "tasks" or action != "view") and not await PermissionEngine(
            self.db
        ).has_permission(actor, module="dev_tracker", resource=resource, action=action):
            raise ForbiddenError("This Dev Tracker action is not granted.")

    async def visibility(self, actor):
        query = {"scope_id": self.scope, "is_deleted": False}
        if actor.role != "owner":
            responsible = await self.db.development_stages.distinct(
                "task_id", {"scope_id": self.scope, "responsible_id": actor.require_id()}
            )
            query["$or"] = [
                {"created_by": actor.require_id()},
                {"developer_id": actor.require_id()},
                {"_id": {"$in": [oid(value) for value in responsible]}},
            ]
        return query

    async def task(self, task_id, actor):
        row = await self.db.development_tasks.find_one(
            {**await self.visibility(actor), "_id": oid(task_id)}
        )
        if not row:
            raise NotFoundError("Development task not found.")
        return row

    async def name(self, actor):
        if actor.role == "owner":
            profile = await self.db.owner_profiles.find_one(
                {"user_id": actor.require_id(), "is_deleted": False}
            )
            return (profile or {}).get("full_name") or "Owner"
        employee = await self.db.employees.find_one(
            {"user_id": actor.require_id(), "is_deleted": False}
        )
        if employee:
            return employee.get("display_name") or " ".join(
                filter(None, [employee.get("first_name"), employee.get("last_name")])
            )
        return actor.mobile

    async def reference(self, user_id):
        if not user_id:
            return ""
        row = await self.db.users.find_one(
            {"_id": oid(user_id), "status": "active", "is_deleted": False}
        )
        employee = await self.db.employees.find_one(
            {"user_id": user_id, "status": "active", "is_deleted": False}
        )
        if not row or not employee:
            raise ValidationError("Choose an existing active employee.")
        try:
            await effective_user(self.db, User.model_validate(row), "employee")
        except UnauthorizedError as exc:
            raise ValidationError("An active employee login is required.") from exc
        return employee["display_name"]

    async def people(self, actor):
        await self.allow(actor)
        employees = (
            await self.db.employees.find({"status": "active", "is_deleted": False})
            .sort("display_name", 1)
            .limit(1000)
            .to_list(None)
        )
        users = await self.db.users.find(
            {
                "_id": {
                    "$in": [
                        oid(row["user_id"])
                        for row in employees
                        if ObjectId.is_valid(row.get("user_id"))
                    ]
                },
                "status": "active",
                "is_deleted": False,
            }
        ).to_list(None)
        valid = {
            str(user["_id"])
            for user in users
            if user["role"] == "employee" or (user.get("employee_access") or {}).get("enabled")
        }
        return [
            {"id": row["user_id"], "name": row["display_name"]}
            for row in employees
            if row["user_id"] in valid
        ]

    async def event(self, db, task_id, actor, name, action, before=None, after=None, stage_id=None):
        await db.development_activity_logs.insert_one(
            {
                "scope_id": self.scope,
                "task_id": task_id,
                "stage_id": stage_id,
                "action": action,
                "before": before,
                "after": after,
                "actor_id": actor.require_id(),
                "actor_name": name,
                "created_at": utc_now(),
            }
        )

    async def transaction(self, callback):
        async with await self.db.client.start_session() as session:
            return await session.with_transaction(
                lambda current: callback(PartnerSessionDB(self.db, current))
            )

    async def details(self, task_id, actor):
        await self.allow(actor)
        row = await self.task(task_id, actor)
        row["stages"] = await self.db.development_stages.find(
            {"scope_id": self.scope, "task_id": task_id}
        ).to_list(None)
        return public(row)

    async def create(self, data, actor):
        await self.allow(actor, action="create")
        if data.developer_name is not None:
            developer_name, developer_id = data.developer_name, None
        else:
            # Backward compatibility for existing ID-based API callers only.
            developer_id = data.developer_id
            developer_name = await self.reference(developer_id)
        name = await self.name(actor)
        key = {
            "scope_id": self.scope,
            "created_by": actor.require_id(),
            "request_key": str(data.request_key),
        }
        signature = fingerprint(data)

        async def apply(db):
            old = await db.development_tasks.find_one(key)
            if old:
                if old["fingerprint"] != signature:
                    raise ConflictError("This request key belongs to different task details.")
                return str(old["_id"])
            now = utc_now()
            row = BaseDocument(
                created_by=actor.require_id(), updated_by=actor.require_id()
            ).model_dump(exclude={"id"})
            row.update(
                {
                    **key,
                    "fingerprint": signature,
                    "name": data.name,
                    "description": data.description,
                    "developer_id": developer_id,
                    "developer_name": developer_name,
                    "overall_status": "Not Started",
                }
            )
            task_id = str((await db.development_tasks.insert_one(row)).inserted_id)
            await db.development_stages.insert_many(
                [
                    {
                        "scope_id": self.scope,
                        "task_id": task_id,
                        "type": stage_type,
                        "status": "Not Started"
                        if stage_type in {"development", "unit_testing"}
                        else "Pending",
                        "due_date": day(data.due_dates.get(stage_type)),
                        "completed_date": None,
                        "responsible_id": developer_id
                        if stage_type in {"development", "unit_testing"}
                        else None,
                        "comment_count": 0,
                        "created_at": now,
                        "updated_at": now,
                        "created_by": actor.require_id(),
                        "updated_by": actor.require_id(),
                        "version": 1,
                    }
                    for stage_type in STAGES
                ]
            )
            await self.event(
                db,
                task_id,
                actor,
                name,
                "task_created",
                after={
                    "name": data.name,
                    "developer_id": developer_id,
                    "developer_name": developer_name,
                },
            )
            return task_id

        try:
            task_id = await self.transaction(apply)
        except DuplicateKeyError as exc:
            old = await self.db.development_tasks.find_one(key)
            if not old or old["fingerprint"] != signature:
                raise ConflictError("Concurrent create; retry with the same request key.") from exc
            task_id = str(old["_id"])
        return await self.details(task_id, actor)

    async def edit(self, task_id, data, actor):
        await self.allow(actor, action="edit")
        current = await self.task(task_id, actor)
        if data.developer_name is not None:
            developer_name = data.developer_name
            developer_id = (
                current.get("developer_id")
                if developer_name == current.get("developer_name", "")
                else None
            )
        elif "developer_id" not in data.model_fields_set or data.developer_id == current.get(
            "developer_id"
        ):
            developer_id = current.get("developer_id")
            developer_name = current.get("developer_name", "")
        else:
            developer_id = data.developer_id
            developer_name = await self.reference(developer_id)
        name = await self.name(actor)

        async def apply(db):
            old = await db.development_tasks.find_one(
                {"scope_id": self.scope, "_id": oid(task_id), "version": data.version}
            )
            if not old:
                raise ConflictError("Task changed. Reload before editing.")
            changes = {
                "name": data.name,
                "description": data.description,
                "developer_id": developer_id,
                "developer_name": developer_name,
            }
            await db.development_tasks.update_one(
                {"_id": old["_id"], "scope_id": self.scope},
                {
                    "$set": {**changes, "updated_at": utc_now(), "updated_by": actor.require_id()},
                    "$inc": {"version": 1},
                },
            )
            for field in ["name", "description", "developer_id", "developer_name"]:
                if old.get(field) != changes[field]:
                    await self.event(
                        db,
                        task_id,
                        actor,
                        name,
                        {
                            "name": "task_name_changed",
                            "developer_id": "developer_changed",
                            "developer_name": "developer_name_changed",
                            "description": "description_changed",
                        }[field],
                        old.get(field),
                        changes[field],
                    )

        await self.transaction(apply)
        return await self.details(task_id, actor)

    async def stage(self, task_id, stage_type, data, actor):
        await self.allow(
            actor,
            stage_type,
            "approve" if stage_type in {"developer_approval", "owner_approval"} else "edit",
        )
        await self.task(task_id, actor)
        if stage_type not in STAGES:
            raise ValidationError("Invalid development stage.")
        await self.reference(data.responsible_id)
        name = await self.name(actor)

        async def apply(db):
            # Serialize derived overall state without serializing stage versions: two
            # different stages can both commit after Mongo's transaction retry.
            task = await db.development_tasks.find_one(
                {"_id": oid(task_id), "scope_id": self.scope}
            )
            await db.development_tasks.update_one(
                {"_id": task["_id"], "scope_id": self.scope},
                {
                    "$inc": {"version": 1},
                    "$set": {"updated_at": utc_now(), "updated_by": actor.require_id()},
                },
            )
            old = await db.development_stages.find_one(
                {"scope_id": self.scope, "task_id": task_id, "type": stage_type}
            )
            if not old or old["version"] != data.version:
                raise ConflictError("Stage changed. Reload before editing.")
            completed = day(data.completed_date)
            if old.get("completed_date") and completed is None and not data.clear_completed_date:
                raise ValidationError("Explicitly confirm clearing the saved completion date.")
            if data.status in SUCCESS and completed is None:
                raise ValidationError("Enter a completed date for Completed or Approved.")
            if stage_type == "final_result" and data.status in SUCCESS:
                prior = await db.development_stages.find(
                    {"scope_id": self.scope, "task_id": task_id, "type": {"$ne": "final_result"}}
                ).to_list(None)
                if any(row["status"] not in SUCCESS for row in prior):
                    raise ValidationError(
                        "Complete development, testing and both approvals before final delivery."
                    )
            changes = {
                "status": data.status,
                "due_date": day(data.due_date),
                "completed_date": completed,
                "responsible_id": data.responsible_id,
            }
            await db.development_stages.update_one(
                {"_id": old["_id"], "scope_id": self.scope},
                {
                    "$set": {**changes, "updated_at": utc_now(), "updated_by": actor.require_id()},
                    "$inc": {"version": 1},
                },
            )
            for field, action in {
                "status": "stage_status_changed",
                "due_date": "due_date_changed",
                "completed_date": "completed_date_changed",
                "responsible_id": "responsible_changed",
            }.items():
                if old.get(field) != changes[field]:
                    await self.event(
                        db,
                        task_id,
                        actor,
                        name,
                        action,
                        old.get(field),
                        changes[field],
                        str(old["_id"]),
                    )
            if (
                stage_type in {"developer_approval", "owner_approval"}
                and old["status"] != data.status
                and data.status in {"Approved", "Completed", "Rejected"}
            ):
                await self.event(
                    db,
                    task_id,
                    actor,
                    name,
                    "approval_rejected" if data.status == "Rejected" else "approval_granted",
                    old["status"],
                    data.status,
                    str(old["_id"]),
                )
            stages = await db.development_stages.find(
                {"scope_id": self.scope, "task_id": task_id}
            ).to_list(None)
            result = overall(stages)
            await db.development_tasks.update_one(
                {"_id": task["_id"], "scope_id": self.scope}, {"$set": {"overall_status": result}}
            )
            if task["overall_status"] != result:
                await self.event(
                    db,
                    task_id,
                    actor,
                    name,
                    "task_completed"
                    if result == "Completed"
                    else "task_reopened"
                    if task["overall_status"] == "Completed"
                    else "overall_status_changed",
                    task["overall_status"],
                    result,
                )

        await self.transaction(apply)
        return await self.details(task_id, actor)

    async def comments(self, task_id, stage_type, actor, page=1):
        await self.allow(actor)
        await self.task(task_id, actor)
        stage = await self.db.development_stages.find_one(
            {"scope_id": self.scope, "task_id": task_id, "type": stage_type}
        )
        if not stage:
            raise NotFoundError("Stage not found.")
        query = {"scope_id": self.scope, "task_id": task_id, "stage_id": str(stage["_id"])}
        return {
            "items": public(
                await self.db.development_comments.find(query)
                .sort([("created_at", -1), ("_id", -1)])
                .skip((page - 1) * 50)
                .limit(50)
                .to_list(None)
            ),
            "total": await self.db.development_comments.count_documents(query),
        }

    async def comment(self, task_id, stage_type, data, actor):
        await self.allow(actor, "comments", "create")
        await self.task(task_id, actor)
        name = await self.name(actor)
        key = {
            "scope_id": self.scope,
            "author_id": actor.require_id(),
            "request_key": str(data.request_key),
        }

        async def apply(db):
            stage = await db.development_stages.find_one(
                {"scope_id": self.scope, "task_id": task_id, "type": stage_type}
            )
            if not stage:
                raise NotFoundError("Stage not found.")
            old = await db.development_comments.find_one(key)
            if old:
                if (
                    old["task_id"] != task_id
                    or old["stage_id"] != str(stage["_id"])
                    or old["text"] != data.text
                ):
                    raise ConflictError("Request key already used for another comment.")
                return
            now = utc_now()
            await db.development_comments.insert_one(
                {
                    **key,
                    "task_id": task_id,
                    "stage_id": str(stage["_id"]),
                    "text": data.text,
                    "author_name": name,
                    "created_at": now,
                    "updated_at": None,
                    "edited_by": None,
                }
            )
            await db.development_stages.update_one(
                {"_id": stage["_id"], "scope_id": self.scope}, {"$inc": {"comment_count": 1}}
            )
            await self.event(db, task_id, actor, name, "comment_added", stage_id=str(stage["_id"]))

        try:
            await self.transaction(apply)
        except DuplicateKeyError:
            old = await self.db.development_comments.find_one(key)
            stage = await self.db.development_stages.find_one(
                {"scope_id": self.scope, "task_id": task_id, "type": stage_type}
            )
            if (
                not old
                or old["text"] != data.text
                or old["task_id"] != task_id
                or not stage
                or old["stage_id"] != str(stage["_id"])
            ):
                raise ConflictError(
                    "Concurrent comment; retry with the same request key."
                ) from None
        return await self.comments(task_id, stage_type, actor)

    async def activity(self, task_id, actor, page=1):
        await self.allow(actor)
        await self.task(task_id, actor)
        query = {"scope_id": self.scope, "task_id": task_id}
        return {
            "items": public(
                await self.db.development_activity_logs.find(query)
                .sort([("created_at", -1), ("_id", -1)])
                .skip((page - 1) * 50)
                .limit(50)
                .to_list(None)
            ),
            "total": await self.db.development_activity_logs.count_documents(query),
        }

    async def listing(self, criteria, actor, export=False):
        await self.allow(actor, action="export" if export else "view")
        if criteria.date_from and criteria.date_to and criteria.date_from > criteria.date_to:
            raise ValidationError("Date from must not exceed Date to.")
        query = await self.visibility(actor)
        if criteria.search:
            query["name"] = {"$regex": re.escape(criteria.search), "$options": "i"}
        if criteria.developer_id:
            oid(criteria.developer_id)
            query["developer_id"] = criteria.developer_id
        if criteria.developer_name:
            query["developer_name"] = {
                "$regex": re.escape(criteria.developer_name),
                "$options": "i",
            }
        if criteria.status:
            query["overall_status"] = criteria.status
        today = day(now_ist().date())
        pipeline = [
            {"$match": query},
            {
                "$lookup": {
                    "from": "development_stages",
                    "let": {"task": {"$toString": "$_id"}},
                    "pipeline": [
                        {
                            "$match": {
                                "scope_id": self.scope,
                                "$expr": {"$eq": ["$task_id", "$$task"]},
                            }
                        }
                    ],
                    "as": "stages",
                }
            },
        ]
        due = {}
        if criteria.date_from:
            due["$gte"] = day(criteria.date_from)
        if criteria.date_to:
            due["$lte"] = day(criteria.date_to)
        if due:
            pipeline.append({"$match": {"stages": {"$elemMatch": {"due_date": due}}}})
        pipeline.append(
            {
                "$set": {
                    "overdue": {
                        "$anyElementTrue": [
                            {
                                "$map": {
                                    "input": "$stages",
                                    "as": "stage",
                                    "in": {
                                        "$and": [
                                            {"$ne": ["$$stage.due_date", None]},
                                            {"$lt": ["$$stage.due_date", today]},
                                            {"$not": [{"$in": ["$$stage.status", list(SUCCESS)]}]},
                                        ]
                                    },
                                }
                            }
                        ]
                    }
                }
            }
        )
        if criteria.overdue:
            pipeline.append({"$match": {"overdue": True}})
        tabs = {
            "in_progress": {"overall_status": "In Progress"},
            "completed": {"overall_status": "Completed"},
            "pending": {"overall_status": {"$in": ["Not Started", "Pending Approval", "On Hold"]}},
        }
        item_pipeline = [{"$match": tabs[criteria.tab]}] if criteria.tab in tabs else []
        count_pipeline = [*item_pipeline, {"$count": "value"}]
        item_pipeline += [
            {"$sort": {"created_at": -1, "_id": -1}},
            {"$skip": 0 if export else (criteria.page - 1) * criteria.page_size},
            {"$limit": 5001 if export else criteria.page_size},
        ]

        if export:
            # A normal cursor avoids MongoDB's 16 MB single-facet-document limit.
            records = await self.db.development_tasks.aggregate(
                [*pipeline, *item_pipeline, {"$project": {"description": 0}}]
            ).to_list(5001)
            if len(records) > 5000:
                raise ValidationError("Refine filters to export at most 5,000 tasks.")
            return {"items": public(records), "total": len(records), "summary": {}}

        def count(condition):
            return {"$sum": {"$cond": [condition, 1, 0]}}

        pipeline.append(
            {
                "$facet": {
                    "items": item_pipeline,
                    "total": count_pipeline,
                    "summary": [
                        {
                            "$group": {
                                "_id": None,
                                "total": {"$sum": 1},
                                "in_progress": count({"$eq": ["$overall_status", "In Progress"]}),
                                "pending_approval": count(
                                    {"$eq": ["$overall_status", "Pending Approval"]}
                                ),
                                "pending": count(
                                    {
                                        "$in": [
                                            "$overall_status",
                                            ["Not Started", "Pending Approval", "On Hold"],
                                        ]
                                    }
                                ),
                                "completed": count({"$eq": ["$overall_status", "Completed"]}),
                                "overdue": count("$overdue"),
                            }
                        }
                    ],
                }
            }
        )
        result = (await self.db.development_tasks.aggregate(pipeline).to_list(1))[0]
        if export and len(result["items"]) > 5000:
            raise ValidationError("Refine filters to export at most 5,000 tasks.")
        summary = (
            result["summary"][0]
            if result["summary"]
            else {
                key: 0
                for key in [
                    "total",
                    "in_progress",
                    "pending_approval",
                    "pending",
                    "completed",
                    "overdue",
                ]
            }
        )
        summary.pop("_id", None)
        return {
            "items": public(result["items"]),
            "total": result["total"][0]["value"] if result["total"] else 0,
            "summary": summary,
        }
