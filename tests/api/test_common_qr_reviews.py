"""Feature integration against an owned disposable loopback MongoDB replica.

No configured production connection, SMS provider or customer records are used.
"""

import asyncio
from io import BytesIO
from uuid import uuid4

import pytest
from app.features.auth.models import User
from app.features.google_reviews.catalog import install
from app.features.google_reviews.schemas import ReviewSettings
from app.features.public_qr.artwork import render
from app.features.public_qr.service import PermanentQR
from app.security.password import hash_password
from bson import ObjectId
from test_customer import _seed_product_and_form
from test_partner_daily_commission_workflow import mock_db as db_fixture
from test_partner_daily_commission_workflow import partner_replica_db as replica_fixture
from test_partner_daily_commission_workflow import private_store as store_fixture

mock_db = db_fixture
partner_replica_db = replica_fixture
private_store = store_fixture
BASE = "/api/v1"
GOOGLE = "https://g.page/r/example-business/review"


@pytest.fixture
async def reviews(client, mock_db, owner_headers):
    await install(mock_db)
    settings = ReviewSettings(google_review_url=GOOGLE)
    r = await client.put(
        BASE + "/google-reviews/settings",
        headers=owner_headers,
        json=settings.model_dump(),
    )
    assert r.status_code == 200, r.text
    r = await client.post(BASE + "/common-qr/reviews", headers=owner_headers)
    assert r.status_code == 200, r.text
    return r.json()["data"]


async def entry(client, qr, campaign=None):
    r = await client.get(
        f"{BASE}/public/reviews/{qr['public_id']}"
        + (f"?campaign={campaign}" if campaign else "")
    )
    assert r.status_code == 200, r.text
    return r.json()["data"]


async def submit(client, qr, context, rating=3, **extra):
    return await client.post(
        f"{BASE}/public/reviews/{qr['public_id']}",
        json={
            "visit_token": context["visit_token"],
            "request_key": str(uuid4()),
            "rating": rating,
            "comment": "My honest dummy feedback",
            "consent": True,
            **extra,
        },
    )


async def test_page_opens_do_not_consume_feedback_submission_budget(
    client, mock_db, reviews
):
    for rating in range(1, 6):
        context = await entry(client, reviews)
        assert (await submit(client, reviews, context, rating)).status_code == 200
    assert await mock_db.google_review_feedback.count_documents({}) == 5


@pytest.mark.parametrize("purpose", ["registration", "reviews"])
async def test_permanent_identity_concurrency_lifecycle(
    client, mock_db, owner_headers, purpose
):
    rows = await asyncio.gather(
        *(
            client.post(f"{BASE}/common-qr/{purpose}", headers=owner_headers)
            for _ in range(8)
        )
    )
    assert all(r.status_code == 200 for r in rows)
    assert len({r.json()["data"]["public_id"] for r in rows}) == 1
    qr = rows[0].json()["data"]
    assert await mock_db.permanent_public_qrs.count_documents({"purpose": purpose}) == 1
    assert "expires_at" not in (
        await mock_db.permanent_public_qrs.find_one({"purpose": purpose})
    )
    r = await client.patch(
        f"{BASE}/common-qr/{purpose}", headers=owner_headers, json={"active": False}
    )
    assert r.status_code == 200
    path = f"{BASE}/public/{'registration-qr' if purpose == 'registration' else 'reviews'}/{qr['public_id']}"
    r = await (client.post(path) if purpose == "registration" else client.get(path))
    assert r.status_code == 404
    r = await client.patch(
        f"{BASE}/common-qr/{purpose}", headers=owner_headers, json={"active": True}
    )
    assert r.json()["data"] == qr
    r = await client.post(f"{BASE}/common-qr/{purpose}", headers=owner_headers)
    assert r.json()["data"] == qr


@pytest.mark.parametrize("rating", [1, 2, 3, 4, 5])
async def test_every_rating_same_google_link_and_idempotent_feedback(
    client, mock_db, owner_headers, reviews, rating
):
    context = await entry(client, reviews)
    assert context["google_review_url"] == GOOGLE
    assert not {"scope_id", "feedback", "business_id"} & context.keys()
    rows = await asyncio.gather(
        *(submit(client, reviews, context, rating) for _ in range(3))
    )
    assert all(r.status_code == 200 for r in rows), [r.text for r in rows]
    assert all(r.json()["data"]["google_review_url"] == GOOGLE for r in rows)
    assert await mock_db.google_review_feedback.count_documents({"rating": rating}) == 1
    changed = await submit(
        client, reviews, context, rating, comment="Changed customer text"
    )
    assert changed.status_code == 409
    click = await client.post(
        f"{BASE}/public/reviews/{reviews['public_id']}/google-click",
        json={"visit_token": context["visit_token"]},
    )
    assert click.json()["data"]["url"] == GOOGLE
    overview = (
        await client.get(BASE + "/google-reviews/overview", headers=owner_headers)
    ).json()["data"]
    assert overview["total"] == 1 and overview["average"] == rating
    assert overview["google_clicks"] == 1 and overview["scans"] == 1


async def test_feedback_filters_followup_export_campaigns(
    client, mock_db, owner_headers, reviews
):
    campaign = (
        await client.post(
            BASE + "/google-reviews/campaigns",
            headers=owner_headers,
            json={"name": "Dummy campaign"},
        )
    ).json()["data"]
    context = await entry(client, reviews, campaign["id"])
    response = await submit(
        client, reviews, context, name="Dummy Customer", comment="=malicious formula"
    )
    assert response.status_code == 200
    listing = (
        await client.get(
            BASE + "/google-reviews/feedback",
            headers=owner_headers,
            params={
                "search": "DUMMY",
                "rating": 3,
                "campaign_id": campaign["id"],
                "page_size": 1,
            },
        )
    ).json()["data"]
    assert listing["total"] == 1
    row = listing["items"][0]
    assert (
        await client.get(
            BASE + "/google-reviews/feedback",
            headers=owner_headers,
            params={"rating": 1},
        )
    ).json()["data"]["total"] == 0
    assert (
        await client.get(
            BASE + "/google-reviews/feedback",
            headers=owner_headers,
            params={"page": 2, "page_size": 1},
        )
    ).json()["data"]["items"] == []
    update = await client.patch(
        f"{BASE}/google-reviews/feedback/{row['id']}",
        headers=owner_headers,
        json={
            "note": "Private staff note",
            "follow_up_required": True,
            "follow_up_status": "in_progress",
        },
    )
    assert update.status_code == 200, update.text
    assert update.json()["data"]["comment"] == "=malicious formula"
    assert update.json()["data"]["notes"][0]["text"] == "Private staff note"
    csv = await client.get(BASE + "/google-reviews/export", headers=owner_headers)
    assert "'=malicious formula" in csv.text
    xlsx = await client.get(
        BASE + "/google-reviews/export?format=xlsx", headers=owner_headers
    )
    assert xlsx.content[:2] == b"PK"
    await client.put(
        f"{BASE}/google-reviews/campaigns/{campaign['id']}",
        headers=owner_headers,
        json={"name": "Dummy campaign", "active": False},
    )
    assert (
        await client.get(
            f"{BASE}/public/reviews/{reviews['public_id']}?campaign={campaign['id']}"
        )
    ).status_code == 404


async def test_import_preview_duplicates_invalid_upload_and_edit(
    client, mock_db, owner_headers, reviews
):
    content = b"prompt,language,category\nWhat could we improve?,en,service\nWhat could we improve?,en,service\nx,en,service\nHow was your experience?,hi,service\n"
    preview = await client.post(
        BASE + "/google-reviews/suggestions/preview",
        headers=owner_headers,
        files={"file": ("prompts.csv", content, "text/csv")},
    )
    assert preview.status_code == 200, preview.text
    data = preview.json()["data"]
    assert (
        len(data["rows"]) == 2
        and data["duplicate_rows"] == [3]
        and data["errors"][0]["row"] == 4
    )
    for count in (2, 0):
        result = await client.post(
            BASE + "/google-reviews/suggestions/import",
            headers=owner_headers,
            json={"rows": data["rows"]},
        )
        assert result.status_code == 200, result.text
        assert result.json()["data"]["created"] == count
    assert (
        await client.post(
            BASE + "/google-reviews/suggestions/preview",
            headers=owner_headers,
            files={"file": ("bad.exe", b"x")},
        )
    ).status_code == 422
    assert (
        await client.post(
            BASE + "/google-reviews/suggestions/preview",
            headers=owner_headers,
            files={"file": ("large.csv", b"x" * 1048577)},
        )
    ).status_code == 422
    from openpyxl import Workbook

    book = Workbook()
    book.active.append(["prompt", "language"])
    book.active.append(["What happened during your visit?", "en"])
    buffer = BytesIO()
    book.save(buffer)
    assert (
        await client.post(
            BASE + "/google-reviews/suggestions/preview",
            headers=owner_headers,
            files={"file": ("prompts.xlsx", buffer.getvalue())},
        )
    ).json()["data"]["total"] == 1
    rows = (
        await client.get(BASE + "/google-reviews/suggestions", headers=owner_headers)
    ).json()["data"]
    await client.put(
        f"{BASE}/google-reviews/suggestions/{rows[0]['id']}",
        headers=owner_headers,
        json={"prompt": "How was your visit?", "active": False},
    )
    assert len((await entry(client, reviews))["suggestions"]) == 1
    await client.delete(
        f"{BASE}/google-reviews/suggestions/{rows[1]['id']}", headers=owner_headers
    )
    assert (await entry(client, reviews))["suggestions"] == []


@pytest.mark.parametrize(
    "url",
    [
        "javascript:alert(1)",
        "https://evil.com/review",
        "https://g.page.evil.com/r/x/review",
        "https://g.page/r/x/review?redirect=https://evil.com",
        "https://user@g.page/r/x/review",
        "http://g.page/r/x/review",
    ],
)
async def test_unsafe_google_destinations_rejected(client, owner_headers, url):
    response = await client.put(
        BASE + "/google-reviews/settings",
        headers=owner_headers,
        json={"google_review_url": url},
    )
    assert response.status_code == 422


async def test_privacy_validation_honeypot_and_rate_limits(
    client, mock_db, mock_redis, reviews
):
    context = await entry(client, reviews)
    assert (await submit(client, reviews, context, consent=False)).status_code == 422
    assert (await submit(client, reviews, context, rating=0)).status_code == 422
    assert (
        await submit(client, reviews, context, phone="9876543210")
    ).status_code == 422
    assert (await submit(client, reviews, context, website="spam")).status_code == 422
    assert (
        await submit(client, reviews, context, visit_token=str(uuid4()))
    ).status_code == 422
    assert (
        await submit(client, reviews, context, comment="x" * 4001)
    ).status_code == 422
    assert await mock_db.google_review_feedback.count_documents({}) == 0
    await mock_redis.flushdb()
    results = [await submit(client, reviews, context) for _ in range(11)]
    assert results[-1].status_code == 429
    assert await mock_db.google_review_feedback.count_documents({}) == 1


async def test_permissions_scope_and_public_invisibility(
    client, mock_db, owner_headers, employee_headers, reviews
):
    assert (
        await client.get(BASE + "/google-reviews/settings", headers=employee_headers)
    ).status_code == 403
    assert (
        await client.get(BASE + "/google-reviews/feedback", headers=employee_headers)
    ).status_code == 403
    assert (
        await client.patch(
            BASE + "/common-qr/registration",
            headers=employee_headers,
            json={"active": False},
        )
    ).status_code == 403
    assert (await client.get(BASE + "/google-reviews/feedback")).status_code == 401
    foreign = str(uuid4())
    await mock_db.google_review_feedback.insert_one(
        {
            "_id": foreign,
            "scope_id": "different-business",
            "rating": 5,
            "comment": "foreign",
        }
    )
    assert (
        await client.get(BASE + "/google-reviews/feedback", headers=owner_headers)
    ).json()["data"]["total"] == 0
    assert (
        await client.patch(
            f"{BASE}/google-reviews/feedback/{foreign}",
            headers=owner_headers,
            json={"note": "bad"},
        )
    ).status_code == 404
    other_db = mock_db.client["afs_qr_disposable_foreign_scope"]
    try:
        from app.core.exceptions import NotFoundError

        with pytest.raises(NotFoundError):
            await PermanentQR(other_db).resolve("reviews", reviews["public_id"])
    finally:
        await mock_db.client.drop_database(other_db.name)


async def test_employee_explicit_grants_manage_only_original_feedback_stays_immutable(
    client, mock_db, owner_headers, reviews
):
    from app.features.access_control.models import EmployeeRole, Role, RolePermission
    from test_unified_operations import seed_team
    from test_workflow import _login

    _, team = await seed_team(mock_db)
    employee, user = team[0]
    role = Role(name="Disposable review feedback access")
    role_id = str(
        (await mock_db.roles.insert_one(role.model_dump(exclude={"id"}))).inserted_id
    )
    await mock_db.employee_roles.insert_one(
        EmployeeRole(employee_id=employee.require_id(), role_id=role_id).model_dump(
            exclude={"id"}
        )
    )
    permission = await mock_db.permissions.find_one(
        {"module": "google_reviews", "resource": "feedback"}
    )
    await mock_db.role_permissions.insert_one(
        RolePermission(
            role_id=role_id,
            permission_id=str(permission["_id"]),
            granted_actions=["view", "edit"],
        ).model_dump(exclude={"id"})
    )
    headers = await _login(client, user.mobile, "InitialPass1!")
    context = await entry(client, reviews)
    assert (await submit(client, reviews, context)).status_code == 200
    rows = (
        await client.get(BASE + "/google-reviews/feedback", headers=headers)
    ).json()["data"]["items"]
    assert len(rows) == 1
    assert (
        await client.get(BASE + "/google-reviews/settings", headers=headers)
    ).status_code == 403
    assert (
        await client.get(BASE + "/google-reviews/export", headers=headers)
    ).status_code == 403
    assert (
        await client.post(BASE + "/common-qr/reviews", headers=headers)
    ).status_code == 403
    changed = await client.patch(
        f"{BASE}/google-reviews/feedback/{rows[0]['id']}",
        headers=headers,
        json={
            "note": "Follow-up by granted employee",
            "assignee_id": user.require_id(),
        },
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["data"]["comment"] == "My honest dummy feedback"
    assert (
        await client.patch(
            f"{BASE}/google-reviews/feedback/{rows[0]['id']}",
            headers=headers,
            json={"comment": "Owner-written replacement"},
        )
    ).status_code == 422


async def test_registration_source_context_real_application_and_forgery(
    client, mock_db, owner_headers
):
    product = await _seed_product_and_form(mock_db)
    user = User(
        mobile="9888000011",
        role="customer",
        status="active",
        password_hash=hash_password("DummyPass1!"),
        is_mobile_verified=True,
    )
    result = await mock_db.users.insert_one(
        user.model_dump(by_alias=True, exclude={"id"})
        | {"registration_method": "mobile_pin"}
    )
    login = await client.post(
        BASE + "/auth/login", json={"mobile": user.mobile, "password": "DummyPass1!"}
    )
    headers = {"Authorization": "Bearer " + login.json()["data"]["access_token"]}
    qr = (
        await client.post(BASE + "/common-qr/registration", headers=owner_headers)
    ).json()["data"]
    entry_token = (
        await client.post(f"{BASE}/public/registration-qr/{qr['public_id']}")
    ).json()["data"]["entry_token"]
    body = {
        "product_category": "loan",
        "product_id": product["product_id"],
        "request_key": str(uuid4()),
        "qr_entry_token": entry_token,
    }
    response = await client.post(BASE + "/applications", headers=headers, json=body)
    assert response.status_code == 200, response.text
    app = await mock_db.applications.find_one(
        {"_id": ObjectId(response.json()["data"]["id"])}
    )
    assert app["submission_source"] == "qr_customer" and app["user_id"] == str(
        result.inserted_id
    )
    assert not app["partner_attribution"]
    assert (
        await client.post(
            BASE + "/applications",
            headers=headers,
            json=body | {"request_key": str(uuid4()), "qr_entry_token": str(uuid4())},
        )
    ).status_code == 422
    body.pop("qr_entry_token")
    body["request_key"] = str(uuid4())
    normal = await client.post(BASE + "/applications", headers=headers, json=body)
    assert normal.status_code == 200, normal.text
    stored = await mock_db.applications.find_one(
        {"_id": ObjectId(normal.json()["data"]["id"])}
    )
    assert stored["submission_source"] == "customer_portal"


@pytest.mark.parametrize("format", ["png", "svg", "pdf"])
def test_artwork_exact_dimensions_and_stable_destination(format):
    url = "https://portal.ashapurafinancialservices.com/register-qr/" + str(uuid4())
    data, media = render(url, format)
    assert media
    if format == "svg":
        assert b'width="110mm" height="40mm"' in data
        assert b"SCAN TO APPLY" in data
    elif format == "pdf":
        import pymupdf

        pdf = pymupdf.open(stream=data, filetype="pdf")
        assert abs(pdf[0].rect.width * 25.4 / 72 - 110) < 0.01
        assert abs(pdf[0].rect.height * 25.4 / 72 - 40) < 0.01
        assert "Loans designed for your success." in pdf[0].get_text()
        pdf.close()
    else:
        from PIL import Image

        image = Image.open(BytesIO(data))
        assert abs(image.width / image.info["dpi"][0] * 25.4 - 110) < 0.1
        assert abs(image.height / image.info["dpi"][1] * 25.4 - 40) < 0.1


@pytest.mark.parametrize("purpose", ["registration", "reviews"])
@pytest.mark.parametrize("format", ["png", "svg", "pdf"])
def test_artwork_decodes_exact_permanent_url(purpose, format):
    decoder = pytest.importorskip(
        "zxingcpp",
        reason="Optional QR decode test dependency; see implementation report",
    )
    import pymupdf
    from PIL import Image

    target = f"https://portal.ashapurafinancialservices.com/{'review' if purpose == 'reviews' else 'register-qr'}/{uuid4()}"
    data, _ = render(target, format, review=purpose == "reviews")
    if format == "png":
        image = Image.open(BytesIO(data)).convert("RGB")
    else:
        document = pymupdf.open(stream=data, filetype=format)
        if format == "svg":
            document = pymupdf.open(stream=document.convert_to_pdf(), filetype="pdf")
        pixmap = document[0].get_pixmap(dpi=300, alpha=False)
        image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
        document.close()
    results = decoder.read_barcodes(image)
    assert len(results) == 1 and results[0].text == target


async def test_existing_qr_survives_base_url_changes_and_new_production_qr_rejects_loopback(
    client, owner_headers, monkeypatch
):
    from types import SimpleNamespace

    from app.features.public_qr import service

    qr = (
        await client.post(BASE + "/common-qr/registration", headers=owner_headers)
    ).json()["data"]
    monkeypatch.setattr(
        service,
        "get_settings",
        lambda: SimpleNamespace(
            frontend_base_url="http://localhost:5173", app_env="production"
        ),
    )
    repeated = await client.post(
        BASE + "/common-qr/registration", headers=owner_headers
    )
    assert repeated.status_code == 200 and repeated.json()["data"] == qr
    assert (
        await client.post(BASE + "/common-qr/reviews", headers=owner_headers)
    ).status_code == 422


async def test_public_body_limit_and_changed_privacy_notice_require_reload(
    client, mock_db, owner_headers, reviews
):
    context = await entry(client, reviews)
    response = await client.post(
        f"{BASE}/public/reviews/{reviews['public_id']}",
        content=b"x" * 65537,
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 413
    config = (
        await client.get(BASE + "/google-reviews/settings", headers=owner_headers)
    ).json()["data"]
    config["privacy_notice"] = "Updated dummy privacy notice"
    await client.put(
        BASE + "/google-reviews/settings", headers=owner_headers, json=config
    )
    stale = await submit(client, reviews, context)
    assert stale.status_code == 422 and "privacy settings changed" in stale.text
    assert await mock_db.google_review_feedback.count_documents({}) == 0


@pytest.mark.parametrize(
    "comment", ["", "   ", "  Exact\nUnicode \U0001f44d caf\u00e9 <>&  ", "x" * 4000]
)
async def test_feedback_preserves_exact_comment(client, mock_db, reviews, comment):
    context = await entry(client, reviews)
    response = await submit(client, reviews, context, comment=comment)
    assert response.status_code == 200, response.text
    row = await mock_db.google_review_feedback.find_one({"_id": context["visit_token"]})
    assert row["comment"] == comment
    repeat = await submit(client, reviews, context, comment=comment)
    assert repeat.status_code == 200
    assert (
        await mock_db.google_review_feedback.count_documents(
            {"_id": context["visit_token"]}
        )
        == 1
    )


async def test_feedback_overlong_rejected(client, reviews):
    context = await entry(client, reviews)
    response = await submit(client, reviews, context, comment="x" * 4001)
    assert response.status_code == 422
