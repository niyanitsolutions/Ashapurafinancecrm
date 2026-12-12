from app.features.access_control.models import Permission
from app.features.dashboard.models import NavItem

RESOURCES = {
    "tasks": ("Dev Tracker tasks", ["view", "create", "edit", "export"]),
    "development": ("Dev Tracker development", ["edit"]),
    "unit_testing": ("Dev Tracker unit testing", ["edit"]),
    "developer_approval": ("Dev Tracker developer approval", ["approve"]),
    "owner_approval": ("Dev Tracker owner approval", ["approve"]),
    "final_result": ("Dev Tracker final delivery", ["edit"]),
    "comments": ("Dev Tracker comments", ["create"]),
}


async def install(db):
    """Definitions/indexes only: never assign a role or modify a grant."""
    for resource, (label, actions) in RESOURCES.items():
        permission = Permission(
            module="dev_tracker", resource=resource, label=label, actions=actions
        )
        await db.permissions.update_one(
            {"module": "dev_tracker", "resource": resource},
            {"$setOnInsert": permission.model_dump(exclude={"id"})},
            upsert=True,
        )
    nav = NavItem(
        key="dev_tracker",
        label="Dev Tracker",
        route="/dev-tracker",
        icon="tasks",
        order=74,
        required_module="dev_tracker",
        required_resource="tasks",
        required_action="view",
    )
    await db.nav_items.update_one(
        {"key": nav.key}, {"$setOnInsert": nav.model_dump(exclude={"id"})}, upsert=True
    )
    await db.development_tasks.create_index(
        [("scope_id", 1), ("created_by", 1), ("request_key", 1)], unique=True
    )
    await db.development_tasks.create_index(
        [("scope_id", 1), ("developer_id", 1), ("created_at", -1)]
    )
    await db.development_tasks.create_index([("scope_id", 1), ("overall_status", 1)])
    await db.development_stages.create_index(
        [("scope_id", 1), ("task_id", 1), ("type", 1)], unique=True
    )
    await db.development_stages.create_index(
        [("scope_id", 1), ("responsible_id", 1), ("task_id", 1)]
    )
    await db.development_stages.create_index([("scope_id", 1), ("due_date", 1), ("status", 1)])
    await db.development_comments.create_index(
        [("scope_id", 1), ("stage_id", 1), ("created_at", -1), ("_id", -1)]
    )
    await db.development_comments.create_index(
        [("scope_id", 1), ("author_id", 1), ("request_key", 1)], unique=True
    )
    await db.development_activity_logs.create_index(
        [("scope_id", 1), ("task_id", 1), ("created_at", -1), ("_id", -1)]
    )
