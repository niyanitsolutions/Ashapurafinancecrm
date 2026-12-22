from app.features.access_control.models import Permission
from app.features.dashboard.models import NavItem


async def install(db):
    permission = Permission(
        module="google_reviews",
        resource="feedback",
        label="Google Reviews feedback",
        actions=["view", "edit", "export"],
    )
    await db.permissions.update_one(
        {"module": "google_reviews", "resource": "feedback"},
        {"$setOnInsert": permission.model_dump(exclude={"id"})},
        upsert=True,
    )
    nav = NavItem(
        key="google_reviews",
        label="Google Reviews",
        route="/google-reviews",
        icon="communication",
        order=75,
        required_module="google_reviews",
        required_resource="feedback",
        required_action="view",
    )
    await db.nav_items.update_one(
        {"key": nav.key}, {"$setOnInsert": nav.model_dump(exclude={"id"})}, upsert=True
    )
    # Only feature-specific indexes. Never touch existing role grants or customer data.
    for collection in ("google_review_feedback", "google_review_visits"):
        await db[collection].create_index([("scope_id", 1), ("created_at", -1)])
        await db[collection].create_index([("scope_id", 1), ("campaign_id", 1), ("created_at", -1)])
    await db.google_review_feedback.create_index(
        [("scope_id", 1), ("rating", 1), ("created_at", -1)]
    )
    await db.qr_registration_entries.create_index("created_at", expireAfterSeconds=7200)

    await db.google_review_suggestions.create_index(
        [("scope_id", 1), ("dedupe_key", 1)], unique=True
    )
