import asyncio
from decimal import Decimal
from io import BytesIO
from urllib.parse import parse_qs, urlparse

import pymupdf
import pytest
from app.features.access_control.models import (
    EmployeeRole,
    Permission,
    Role,
    RolePermission,
)
from app.features.customer.models import Customer
from app.features.invoices.calculations import amount_in_words, calculate
from app.features.invoices.repository import ensure_invoice_indexes
from app.features.invoices.schemas import InvoiceItem
from bson import ObjectId
from PIL import Image


def sample():
    return {
        "customer_id": None,
        "customer": {
            "name": "AADIFIDELIS SOLUTIONS PRIVATE LIMITED",
            "address": "1ST FLOOR, FLAT NO. B-2, YASHODEEP APARTMENT,\nOMKARESHWAR PATH, VEER MARUTI TEMPLE,\n434 SHANIWAR PETH",
            "city": "PUNE",
            "state": "MAHARASHTRA",
            "pincode": "411030",
            "country": "India",
            "gstin": "27AAQCA5897E1Z3",
            "phone": "9880969798",
            "email": "",
        },
        "invoice_date": "2026-10-04",
        "due_date": "2026-10-04",
        "place_of_supply": "",
        "terms": "",
        "tax_type": "IGST",
        "version": 1,
        "items": [
            {
                "description": "PERSONAL LOAN\nLOAN CONSULTANCY\nCOMMISSION",
                "hsn": "9971",
                "quantity": "3",
                "unit": "nos.s",
                "rate": "7753.71",
                "gst_rate": "18",
            }
        ],
    }


async def create(client, headers, payload=None):
    response = await client.post(
        "/api/v1/invoices", headers=headers, json=payload or sample()
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


async def configure(client, headers):
    r = await client.patch(
        "/api/v1/company-settings",
        headers=headers,
        json={
            "company_name": "Ashapura Financial Services",
            "contact_phone": "8431002626",
            "contact_email": "ashapurafinance26@gmail.com",
            "address": {
                "line1": "GROUND FLOOR DOOR NO-146 A KONAPPANA AGRAHARA",
                "city": "BANGALORE",
                "state": "KARNATAKA",
                "pincode": "560100",
            },
        },
    )
    assert r.status_code == 200, r.text
    r = await client.put(
        "/api/v1/invoice-settings",
        headers=headers,
        json={
            "gstin": "29DFPPP1103E1ZI",
            "website": "ashapurafinancialservices.com",
            "bank_name": "Union Bank of India",
            "branch": "71247",
            "account_number": "139812010002347",
            "ifsc": "UBIN0813982",
            "qr_type": "identifier",
        },
    )
    assert r.status_code == 200, r.text


async def test_create_retrieve_update_search_and_audit(client, owner_headers, mock_db):
    await ensure_invoice_indexes(mock_db)
    doc = await create(client, owner_headers)
    assert doc["subtotal"] == "23261.13"
    assert doc["gst_total"] == "4187.00"
    assert doc["grand_total"] == "27448.13"
    assert doc["total_quantity"] == "3"
    assert (
        doc["amount_in_words"]
        == "Rupees Twenty Seven Thousand Four Hundred Forty Eight and Paise Thirteen only"
    )
    assert doc["invoice_number"] == "INV-000001"
    fetched = await client.get("/api/v1/invoices/" + doc["id"], headers=owner_headers)
    assert fetched.json()["data"]["customer"] == doc["customer"]
    payload = sample()
    payload["items"][0]["quantity"] = "4"
    r = await client.put(
        "/api/v1/invoices/" + doc["id"], headers=owner_headers, json=payload
    )
    assert r.status_code == 200, r.text
    assert r.json()["data"]["version"] == 2
    assert r.json()["data"]["invoice_number"] == doc["invoice_number"]
    assert (
        await client.put(
            "/api/v1/invoices/" + doc["id"], headers=owner_headers, json=payload
        )
    ).status_code == 409
    found = await client.get(
        "/api/v1/invoices?search=AADIFIDELIS&from_date=2026-10-04&to_date=2026-10-04&page_size=1",
        headers=owner_headers,
    )
    assert found.json()["data"]["total"] == 1
    assert (
        await mock_db.audit_logs.count_documents({"event_type": "invoice_created"}) == 1
    )
    assert (
        await mock_db.audit_logs.count_documents({"event_type": "invoice_edited"}) == 1
    )


async def test_numbering_parallel_floor_and_duplicate(client, owner_headers, mock_db):
    await ensure_invoice_indexes(mock_db)
    r = await client.put(
        "/api/v1/invoice-settings",
        headers=owner_headers,
        json={"prefix": "AFS-", "starting_number": 50},
    )
    assert r.status_code == 200
    docs = await asyncio.gather(*(create(client, owner_headers) for _ in range(12)))
    assert sorted(d["invoice_number"] for d in docs) == [
        f"AFS-{i:06}" for i in range(50, 62)
    ]
    response = await client.post(
        "/api/v1/invoices/" + docs[0]["id"] + "/duplicate", headers=owner_headers
    )
    assert response.status_code == 200, response.text
    copy = response.json()["data"]
    assert copy["invoice_number"] == "AFS-000062"
    assert copy["status"] == "draft" and copy["items"] == docs[0]["items"]
    # Lowering the floor and changing prefixes never resets the global counter.
    await client.put(
        "/api/v1/invoice-settings", headers=owner_headers, json={"starting_number": 1}
    )
    assert (await create(client, owner_headers))["invoice_number"] == "INV-000063"


async def test_issue_snapshot_cancel_and_lifecycle(client, owner_headers, mock_db):
    await configure(client, owner_headers)
    doc = await create(client, owner_headers)
    url = "/api/v1/invoices/" + doc["id"]
    issued = await client.post(
        url + "/status", headers=owner_headers, json={"status": "issued", "version": 1}
    )
    assert issued.status_code == 200, issued.text
    assert issued.json()["data"]["qr_value"] == "Invoice:" + doc["invoice_number"]
    await client.patch(
        "/api/v1/company-settings",
        headers=owner_headers,
        json={"company_name": "Changed company"},
    )
    await client.put(
        "/api/v1/invoice-settings",
        headers=owner_headers,
        json={"bank_name": "Changed bank"},
    )
    original = (await client.get(url, headers=owner_headers)).json()["data"]
    assert original["company"]["name"] == "Ashapura Financial Services"
    assert original["company"]["bank_name"] == "Union Bank of India"
    assert (
        await client.put(url, headers=owner_headers, json=sample())
    ).status_code == 409
    assert (
        await client.post(
            url + "/cancel", headers=owner_headers, json={"reason": "", "version": 2}
        )
    ).status_code == 422
    r = await client.post(
        url + "/cancel",
        headers=owner_headers,
        json={"reason": "Customer requested correction", "version": 2},
    )
    assert r.status_code == 200, r.text
    assert r.json()["data"]["cancelled_by"] and r.json()["data"]["cancelled_at"]
    assert (
        await client.put(url, headers=owner_headers, json=sample())
    ).status_code == 409
    assert await mock_db.invoices.count_documents({}) == 1


async def test_paid_and_partial_status_rules(client, owner_headers):
    await configure(client, owner_headers)
    doc = await create(client, owner_headers)
    url = "/api/v1/invoices/" + doc["id"] + "/status"
    assert (
        await client.post(
            url, headers=owner_headers, json={"status": "paid", "version": 1}
        )
    ).status_code == 409
    for version, status in enumerate(["issued", "partially_paid", "paid"], 1):
        r = await client.post(
            url, headers=owner_headers, json={"status": status, "version": version}
        )
        assert r.status_code == 200, r.text
    assert (
        await client.post(
            url,
            headers=owner_headers,
            json={"status": "cancelled", "version": 4, "reason": "test"},
        )
    ).status_code == 409


async def test_missing_settings_and_invalid_customer(client, owner_headers):
    doc = await create(client, owner_headers)
    assert (
        await client.post(
            "/api/v1/invoices/" + doc["id"] + "/status",
            headers=owner_headers,
            json={"status": "issued", "version": 1},
        )
    ).status_code == 422
    data = sample()
    data["customer_id"] = str(ObjectId())
    assert (
        await client.post("/api/v1/invoices", headers=owner_headers, json=data)
    ).status_code == 404


@pytest.mark.parametrize(
    "field,value",
    [
        ("quantity", "0"),
        ("quantity", "-1"),
        ("quantity", "1.0001"),
        ("rate", "NaN"),
        ("rate", "Infinity"),
        ("rate", "0.001"),
        ("gst_rate", "101"),
        ("gst_rate", "-1"),
        ("hsn", "abc"),
        ("description", ""),
    ],
)
async def test_invalid_item(client, owner_headers, field, value):
    data = sample()
    data["items"][0][field] = value
    assert (
        await client.post("/api/v1/invoices", headers=owner_headers, json=data)
    ).status_code == 422


async def test_reject_totals_empty_items_bad_dates(client, owner_headers):
    for patch in [{"grand_total": "1.00"}, {"items": []}, {"due_date": "2026-10-03"}]:
        assert (
            await client.post(
                "/api/v1/invoices", headers=owner_headers, json=sample() | patch
            )
        ).status_code == 422


async def grant_employee(mock_db, actions):
    user = await mock_db.users.find_one({"role": "employee"})
    emp = await mock_db.employees.insert_one(
        {
            "user_id": str(user["_id"]),
            "employee_code": "AFS-EMP-TEST",
            "first_name": "Test",
            "last_name": "Staff",
            "display_name": "Test Staff",
            "employment_type": "full_time",
            "mobile": user["mobile"],
            "email": "staff@example.com",
            "department_id": str(ObjectId()),
            "designation_id": str(ObjectId()),
            "branch_id": str(ObjectId()),
            "joining_date": "2026-01-01",
            "status": "active",
            "is_deleted": False,
        }
    )
    permission = Permission(
        module="invoices", resource="invoices", actions=["view", "create", "edit"]
    )
    pid = (
        await mock_db.permissions.insert_one(
            permission.model_dump(by_alias=True, exclude={"id"})
        )
    ).inserted_id
    role = Role(name="Invoice staff")
    rid = (
        await mock_db.roles.insert_one(role.model_dump(by_alias=True, exclude={"id"}))
    ).inserted_id
    for collection, model in [
        (
            "employee_roles",
            EmployeeRole(employee_id=str(emp.inserted_id), role_id=str(rid)),
        ),
        (
            "role_permissions",
            RolePermission(
                role_id=str(rid), permission_id=str(pid), granted_actions=actions
            ),
        ),
    ]:
        await mock_db[collection].insert_one(
            model.model_dump(by_alias=True, exclude={"id"})
        )
    return str(emp.inserted_id)


async def test_auth_rbac_record_access_and_sensitive_settings(
    client, owner_headers, employee_headers, mock_db
):
    doc = await create(client, owner_headers)
    url = "/api/v1/invoices/" + doc["id"]
    for suffix in ["", "/pdf", "/pdf?purpose=print"]:
        assert (await client.get(url + suffix)).status_code == 401
        assert (
            await client.get(url + suffix, headers=employee_headers)
        ).status_code == 403
    employee_id = await grant_employee(mock_db, ["view"])
    await mock_db.applications.insert_one(
        {"customer_id": None, "assigned_to": employee_id, "is_deleted": False}
    )
    for suffix in ["", "/pdf"]:
        assert (
            await client.get(url + suffix, headers=employee_headers)
        ).status_code == 404
    assert (await client.get("/api/v1/invoices", headers=employee_headers)).json()[
        "data"
    ]["total"] == 0
    assert (
        await client.post("/api/v1/invoices", headers=employee_headers, json=sample())
    ).status_code == 403
    assert (
        await client.get("/api/v1/invoice-settings", headers=employee_headers)
    ).status_code == 403
    assert (
        await client.put(url, headers=employee_headers, json=sample())
    ).status_code == 403


async def test_assigned_customer_scope_and_revocation(
    client, owner_headers, employee_headers, mock_db
):
    employee_id = await grant_employee(mock_db, ["view", "create", "edit"])
    customer = Customer(
        customer_code="AFS-CUS-TEST",
        user_id=str(ObjectId()),
        full_name="Customer",
        mobile="9999999999",
    )
    cid = str(
        (
            await mock_db.customers.insert_one(
                customer.model_dump(by_alias=True, exclude={"id"})
            )
        ).inserted_id
    )
    data = sample()
    data["customer_id"] = cid
    assert (
        await client.post("/api/v1/invoices", headers=employee_headers, json=data)
    ).status_code == 403
    await mock_db.applications.insert_one(
        {
            "customer_id": cid,
            "assigned_to": employee_id,
            "is_deleted": False,
            "application_code": "AFS-APP-TEST",
            "user_id": customer.user_id,
            "product_category": "loan",
            "product_id": str(ObjectId()),
            "form_definition_id": str(ObjectId()),
        }
    )
    doc = await create(client, employee_headers, data)
    assert (
        await client.get("/api/v1/invoices/" + doc["id"], headers=employee_headers)
    ).status_code == 200
    await mock_db.applications.delete_many({})
    assert (
        await client.get(
            "/api/v1/invoices/" + doc["id"] + "/pdf", headers=employee_headers
        )
    ).status_code == 404
    manual = await create(client, employee_headers)
    assert (
        await client.get("/api/v1/invoices/" + manual["id"], headers=employee_headers)
    ).status_code == 200


def test_decimal_rounding_hsn_and_words():
    rows = sample()["items"]
    rows += [
        dict(rows[0], quantity="1", gst_rate="18.00"),
        dict(rows[0], hsn="9983", quantity="0.125", rate="0.04", gst_rate="5"),
    ]
    result = calculate([InvoiceItem(**row) for row in rows])
    assert len(result["hsn_summary"]) == 2
    assert result["hsn_summary"][0]["taxable"] == "31014.84"
    assert result["items"][2]["taxable"] == "0.01"
    split = calculate(
        [
            InvoiceItem(
                description="Split rounding",
                hsn="9971",
                quantity="1",
                rate="0.06",
                gst_rate="18",
            )
        ],
        "CGST_SGST",
    )
    assert split["gst_total"] == "0.02" and split["items"][0]["cgst"] == "0.01"
    for amount, words in [
        ("0", "Rupees Zero only"),
        ("0.01", "Rupees Zero and Paise One only"),
        ("100000", "Rupees One Lakh only"),
        ("10000000", "Rupees One Crore only"),
        (
            "123456789.12",
            "Rupees Twelve Crore Thirty Four Lakh Fifty Six Thousand Seven Hundred Eighty Nine and Paise Twelve only",
        ),
    ]:
        assert amount_in_words(Decimal(amount)) == words


async def test_real_pdf_a4_preview_audit_and_pagination(client, owner_headers, mock_db):
    await configure(client, owner_headers)
    doc = await create(client, owner_headers)
    r = await client.get(
        "/api/v1/invoices/" + doc["id"] + "/pdf", headers=owner_headers
    )
    assert r.status_code == 200, r.text
    pdf = pymupdf.open(stream=r.content, filetype="pdf")
    assert len(pdf) == 1
    assert (
        abs(pdf[0].rect.width - 595.276) < 0.1
        and abs(pdf[0].rect.height - 841.89) < 0.1
    )
    text = pdf[0].get_text()
    for phrase in [
        "INVOICE",
        "27,448.13",
        "HSN/SAC Code",
        "Bank Details",
        "Authorised Signatory",
        "1/1",
        "₹",
    ]:
        assert phrase in text
    assert (
        await mock_db.audit_logs.count_documents({"event_type": "invoice_downloaded"})
        == 1
    )
    data = sample()
    data["items"] *= 70
    r = await client.post(
        "/api/v1/invoices/preview/pdf", headers=owner_headers, json=data
    )
    assert r.status_code == 200, r.text
    long = pymupdf.open(stream=r.content, filetype="pdf")
    assert len(long) > 1
    for i, page in enumerate(long):
        assert f"{i + 1}/{len(long)}" in page.get_text()
        assert all(
            block[3] < 820
            for block in page.get_text("blocks")
            if block[4].strip() != f"{i + 1}/{len(long)}"
        )


async def test_pdf_error_and_upi_config_validation(client, owner_headers, monkeypatch):
    from app.features.invoices import router

    doc = await create(client, owner_headers)

    def fail(*args, **kwargs):
        raise RuntimeError("private failure")

    monkeypatch.setattr(router, "render_invoice", fail)
    r = await client.get(
        "/api/v1/invoices/" + doc["id"] + "/pdf", headers=owner_headers
    )
    assert r.status_code == 500 and "private failure" not in r.text
    assert (
        await client.put(
            "/api/v1/invoice-settings", headers=owner_headers, json={"qr_type": "upi"}
        )
    ).status_code == 422


async def test_signature_storage_assets_and_historical_replacement(
    client, owner_headers, mock_db, monkeypatch
):
    from app.features.invoices import assets, router

    images = {}

    class Storage:
        def put_object(self, *, Key, Body, **kwargs):
            images[Key] = Body

        def get_object(self, *, Key, **kwargs):
            return {"Body": BytesIO(images[Key])}

        def copy_object(self, *, Key, CopySource, **kwargs):
            images[Key] = images[CopySource["Key"]]

    monkeypatch.setattr(router, "get_s3_client", lambda: Storage())
    monkeypatch.setattr(assets, "get_s3_client", lambda: Storage())
    monkeypatch.setattr(
        router,
        "generate_presigned_download_url",
        lambda key: "https://example.test/" + key,
    )
    image = BytesIO()
    Image.new("RGB", (120, 40), "navy").save(image, format="PNG")
    data = image.getvalue()
    await configure(client, owner_headers)
    upload = await client.post(
        "/api/v1/invoice-settings/signature",
        headers=owner_headers,
        files={"file": ("signature.png", data, "image/png")},
    )
    assert upload.status_code == 200, upload.text
    key = upload.json()["data"]["s3_key"]
    config = (
        await client.get("/api/v1/invoice-settings", headers=owner_headers)
    ).json()["data"]["config"]
    config["signature_s3_key"] = key
    assert (
        await client.put("/api/v1/invoice-settings", headers=owner_headers, json=config)
    ).status_code == 200
    persisted = (
        await client.get("/api/v1/invoice-settings", headers=owner_headers)
    ).json()["data"]
    assert persisted["config"]["signature_s3_key"] == key
    assert persisted["assets"]["signature"] == "https://example.test/" + key
    images["company/logo/sample.png"] = data
    await mock_db.company_settings.update_one(
        {"singleton_key": "default"},
        {"$set": {"logo_s3_key": "company/logo/sample.png"}},
    )
    invoice = await create(client, owner_headers)
    url = "/api/v1/invoices/" + invoice["id"]
    assert (
        await client.post(
            url + "/status",
            headers=owner_headers,
            json={"status": "issued", "version": 1},
        )
    ).status_code == 200
    historical_key = (await client.get(url, headers=owner_headers)).json()["data"][
        "company"
    ]["signature_s3_key"]
    assert historical_key != key and historical_key.startswith("invoice-assets/")
    assert images[historical_key] == data
    pdf = await client.get(url + "/pdf?purpose=print", headers=owner_headers)
    assert pdf.status_code == 200, pdf.text
    assert len(pymupdf.open(stream=pdf.content, filetype="pdf")[0].get_images()) >= 2
    assert "no-store" in pdf.headers["cache-control"]
    assert (
        await mock_db.audit_logs.count_documents(
            {"event_type": "invoice_print_requested"}
        )
        == 1
    )
    replacement = await client.post(
        "/api/v1/invoice-settings/signature",
        headers=owner_headers,
        files={"file": ("new.png", data, "image/png")},
    )
    new_key = replacement.json()["data"]["s3_key"]
    assert new_key != key
    config["signature_s3_key"] = new_key
    await client.put("/api/v1/invoice-settings", headers=owner_headers, json=config)
    original = (await client.get(url, headers=owner_headers)).json()["data"]
    assert original["company"]["signature_s3_key"] == historical_key
    assert (
        await client.post(
            "/api/v1/invoice-settings/signature",
            headers=owner_headers,
            files={"file": ("bad.png", b"not a PNG", "image/png")},
        )
    ).status_code == 422


async def test_backend_upi_qr_uses_stored_total(client, owner_headers):
    await configure(client, owner_headers)
    config = (
        await client.get("/api/v1/invoice-settings", headers=owner_headers)
    ).json()["data"]["config"]
    config.update(qr_type="upi", upi_id="example@bank")
    assert (
        await client.put("/api/v1/invoice-settings", headers=owner_headers, json=config)
    ).status_code == 200
    invoice = await create(client, owner_headers)
    r = await client.post(
        "/api/v1/invoices/" + invoice["id"] + "/status",
        headers=owner_headers,
        json={"status": "issued", "version": 1},
    )
    assert r.status_code == 200, r.text
    uri = urlparse(r.json()["data"]["qr_value"])
    query = parse_qs(uri.query)
    assert (
        uri.scheme == "upi"
        and query["am"] == ["27448.13"]
        and query["pa"] == ["example@bank"]
    )


async def test_catalog_registration_idempotent_without_grants(mock_db):
    await ensure_invoice_indexes(mock_db)
    await ensure_invoice_indexes(mock_db)
    assert await mock_db.permissions.count_documents({"module": "invoices"}) == 1
    assert await mock_db.nav_items.count_documents({"key": "invoices"}) == 1
    assert await mock_db.role_permissions.count_documents({}) == 0


async def test_invalid_signature_reference(client, owner_headers):
    assert (
        await client.put(
            "/api/v1/invoice-settings",
            headers=owner_headers,
            json={"signature_s3_key": "customer-secret.png"},
        )
    ).status_code == 422


async def test_total_quantity_is_derived_and_split_pdf(client, owner_headers, mock_db):
    data = sample()
    data["tax_type"] = "CGST_SGST"
    invoice = await create(client, owner_headers, data)
    stored = await mock_db.invoices.find_one({"_id": ObjectId(invoice["id"])})
    assert "total_quantity" not in stored and invoice["total_quantity"] == "3"
    assert invoice["cgst_total"] == "2093.50" and invoice["sgst_total"] == "2093.50"
    response = await client.get(
        "/api/v1/invoices/" + invoice["id"] + "/pdf", headers=owner_headers
    )
    assert response.status_code == 200, response.text
    text = pymupdf.open(stream=response.content, filetype="pdf")[0].get_text()
    assert "CGST" in text and "SGST" in text and "IGST" not in text


async def test_image_snapshot_failure_does_not_issue(
    client, owner_headers, mock_db, monkeypatch
):
    from app.features.invoices import service

    # Exercise the intentional HTTP 500 response, rather than re-raising the
    # simulated server exception through the in-process test transport.
    client._transport.raise_app_exceptions = False
    await configure(client, owner_headers)
    await mock_db.company_settings.update_one(
        {"singleton_key": "default"}, {"$set": {"logo_s3_key": "company/logo/test.png"}}
    )
    invoice = await create(client, owner_headers)

    def fail(*args):
        raise RuntimeError("S3 unavailable")

    monkeypatch.setattr(service, "snapshot_image", fail)
    url = "/api/v1/invoices/" + invoice["id"]
    response = await client.post(
        url + "/status", headers=owner_headers, json={"status": "issued", "version": 1}
    )
    assert response.status_code == 500
    assert (await client.get(url, headers=owner_headers)).json()["data"][
        "status"
    ] == "draft"


async def test_customer_picker_search_applies_before_limit(
    client, owner_headers, employee_headers, mock_db
):
    employee_id = await grant_employee(mock_db, ["view"])
    records = []
    for index in range(110):
        model = Customer(
            customer_code=f"AFS-CUS-{index:06}",
            user_id=str(ObjectId()),
            full_name=f"Customer {index:03}",
            mobile="9999999999",
        )
        records.append(model.model_dump(by_alias=True, exclude={"id"}))
    result = await mock_db.customers.insert_many(records)
    await mock_db.applications.insert_many(
        [
            {"customer_id": str(cid), "assigned_to": employee_id, "is_deleted": False}
            for cid in result.inserted_ids
        ]
    )
    for headers in (owner_headers, employee_headers):
        response = await client.get(
            "/api/v1/invoices/customers?search=Customer%20109", headers=headers
        )
        assert response.status_code == 200, response.text
        assert [row["name"] for row in response.json()["data"]] == ["Customer 109"]
    assert (
        await client.get(
            "/api/v1/invoices?from_date=2026-10-08&to_date=2026-10-01",
            headers=owner_headers,
        )
    ).status_code == 422


async def test_draft_pdf_uses_current_payment_settings_without_rewriting_history(
    client, owner_headers, mock_db, monkeypatch
):
    from app.features.invoices import assets, router

    await configure(client, owner_headers)
    invoice = await create(client, owner_headers)
    url = "/api/v1/invoices/" + invoice["id"]
    image = BytesIO()
    Image.new("RGB", (120, 40), "navy").save(image, format="PNG")
    data = image.getvalue()
    monkeypatch.setattr(router, "asset_bytes", lambda key: data)
    monkeypatch.setattr(assets, "snapshot_image", lambda key, invoice_id: key)
    from app.features.invoices import service

    monkeypatch.setattr(service, "snapshot_image", lambda key, invoice_id: key)
    config = (
        await client.get("/api/v1/invoice-settings", headers=owner_headers)
    ).json()["data"]["config"]
    config.update(
        signature_s3_key="company/invoice-signature/test.png",
        show_signature=True,
        qr_type="upi",
        upi_id="example@bank",
    )
    await client.put("/api/v1/invoice-settings", headers=owner_headers, json=config)
    saved = await mock_db.invoices.find_one({"_id": ObjectId(invoice["id"])})
    for purpose in ("preview", "download", "print"):
        response = await client.get(
            url + "/pdf?purpose=" + purpose, headers=owner_headers
        )
        assert response.status_code == 200, response.text
        pdf = pymupdf.open(stream=response.content, filetype="pdf")
        assert len(pdf) == 1
        images = pdf[0].get_images()
        assert len(images) == 2
        assert any(img[2:4] == (120, 40) for img in images)
        assert "27,448.13" in pdf[0].get_text()
        for item in pdf[0].get_image_info():
            box = pymupdf.Rect(item["bbox"])
            assert pdf[0].rect.contains(box)
    assert await mock_db.invoices.find_one({"_id": ObjectId(invoice["id"])}) == saved
    config["show_signature"] = False
    await client.put("/api/v1/invoice-settings", headers=owner_headers, json=config)
    response = await client.get(url + "/pdf", headers=owner_headers)
    assert (
        len(pymupdf.open(stream=response.content, filetype="pdf")[0].get_images()) == 1
    )
    config.update(show_signature=True, signature_s3_key=None)
    await client.put("/api/v1/invoice-settings", headers=owner_headers, json=config)
    response = await client.get(url + "/pdf", headers=owner_headers)
    assert (
        len(pymupdf.open(stream=response.content, filetype="pdf")[0].get_images()) == 1
    )
    issued = (
        await client.post(
            url + "/status",
            headers=owner_headers,
            json={"status": "issued", "version": 1},
        )
    ).json()["data"]
    query = parse_qs(urlparse(issued["qr_value"]).query)
    assert query["pa"] == ["example@bank"] and query["am"] == [invoice["grand_total"]]
    assert query["cu"] == ["INR"] and query["tn"] == [invoice["invoice_number"]]
    config.update(qr_type="none", upi_id="")
    await client.put("/api/v1/invoice-settings", headers=owner_headers, json=config)
    response = await client.get(url + "/pdf", headers=owner_headers)
    assert (
        len(pymupdf.open(stream=response.content, filetype="pdf")[0].get_images()) == 1
    )
    assert (await client.get(url, headers=owner_headers)).json()["data"][
        "qr_value"
    ] == issued["qr_value"]


async def test_draft_soft_delete_reserves_number_and_history(
    client, owner_headers, mock_db
):
    doc = await create(client, owner_headers)
    url = "/api/v1/invoices/" + doc["id"]
    response = await client.request(
        "DELETE", url, headers=owner_headers, json={"version": 2}
    )
    assert response.status_code == 409
    response = await client.request(
        "DELETE", url, headers=owner_headers, json={"version": 1}
    )
    assert response.status_code == 200, response.text
    assert (await client.get(url, headers=owner_headers)).status_code == 404
    assert (await client.get("/api/v1/invoices", headers=owner_headers)).json()["data"][
        "total"
    ] == 0
    stored = await mock_db.invoices.find_one({"_id": ObjectId(doc["id"])})
    assert stored["deleted_by"] and stored["deleted_at"]
    assert stored["history"][-1]["action"] == "deleted"
    assert (await create(client, owner_headers))["invoice_number"] != doc[
        "invoice_number"
    ]


async def test_replacement_immutability_idempotency_and_issue_gate(
    client, owner_headers, mock_db
):
    await ensure_invoice_indexes(mock_db)
    await configure(client, owner_headers)
    doc = await create(client, owner_headers)
    url = "/api/v1/invoices/" + doc["id"]
    issued = (
        await client.post(
            url + "/status",
            headers=owner_headers,
            json={"status": "issued", "version": 1},
        )
    ).json()["data"]
    original_pdf = (await client.get(url + "/pdf", headers=owner_headers)).content
    payload = {"request_key": "replacement-request-0001", "reason": "Correct amount"}
    responses = await asyncio.gather(
        *(
            client.post(url + "/replacement", headers=owner_headers, json=payload)
            for _ in range(3)
        )
    )
    assert all(r.status_code == 200 for r in responses), [r.text for r in responses]
    copies = [r.json()["data"] for r in responses]
    assert len({d["id"] for d in copies}) == 1
    copy = copies[0]
    assert (
        copy["replacement_for"] == doc["id"]
        and copy["correction_reason"] == "Correct amount"
    )
    assert copy["invoice_number"] != doc["invoice_number"] and copy["status"] == "draft"
    assert (await client.get(url, headers=owner_headers)).json()["data"] == issued
    after_pdf = (await client.get(url + "/pdf", headers=owner_headers)).content
    assert (
        pymupdf.open(stream=original_pdf, filetype="pdf")[0].get_text()
        == pymupdf.open(stream=after_pdf, filetype="pdf")[0].get_text()
    )
    copy_url = "/api/v1/invoices/" + copy["id"]
    assert (
        await client.post(
            copy_url + "/status",
            headers=owner_headers,
            json={"status": "issued", "version": 1},
        )
    ).status_code == 409
    assert (
        await client.request("DELETE", url, headers=owner_headers, json={"version": 2})
    ).status_code == 409
    assert (
        await client.post(
            url + "/cancel",
            headers=owner_headers,
            json={"version": 2, "reason": "Approved cancellation"},
        )
    ).status_code == 200
    assert (
        await client.post(
            copy_url + "/status",
            headers=owner_headers,
            json={"status": "issued", "version": 1},
        )
    ).status_code == 200
    history = (await client.get(url + "/history", headers=owner_headers)).json()["data"]
    assert {
        "created",
        "issued",
        "replacement_draft_created",
        "cancelled",
        "replacement_invoice_issued",
    } <= {e["action"] for e in history}
    assert b"%PDF" in original_pdf


async def test_duplicate_dependencies_idempotent_create_and_settled_guards(
    client, owner_headers, mock_db
):
    await ensure_invoice_indexes(mock_db)
    await configure(client, owner_headers)
    payload = dict(sample(), request_key="create-invoice-request-0001")
    docs = await asyncio.gather(
        *(create(client, owner_headers, payload) for _ in range(3))
    )
    assert len({doc["id"] for doc in docs}) == 1
    url = "/api/v1/invoices/" + docs[0]["id"]
    copy_request = {"request_key": "duplicate-invoice-request-0001"}
    copies = await asyncio.gather(
        *(
            client.post(url + "/duplicate", headers=owner_headers, json=copy_request)
            for _ in range(3)
        )
    )
    assert len({r.json()["data"]["id"] for r in copies}) == 1
    copy = copies[0].json()["data"]
    assert copy["duplicated_from"] == docs[0]["id"]
    assert copy["source_invoice_number"] == docs[0]["invoice_number"]
    assert (
        await client.request("DELETE", url, headers=owner_headers, json={"version": 1})
    ).status_code == 409
    await configure(client, owner_headers)
    for version, status in enumerate(["issued", "partially_paid"], 1):
        assert (
            await client.post(
                url + "/status",
                headers=owner_headers,
                json={"version": version, "status": status},
            )
        ).status_code == 200
    for action in ["duplicate", "replacement"]:
        assert (
            await client.post(
                url + "/" + action,
                headers=owner_headers,
                json={
                    "request_key": "settled-invoice-request-001",
                    "reason": "Correction",
                },
            )
        ).status_code == 409
    assert (
        await client.post(
            url + "/cancel",
            headers=owner_headers,
            json={"version": 3, "reason": "Correction"},
        )
    ).status_code == 409


async def test_workflow_security(client, owner_headers, employee_headers, mock_db):
    doc = await create(client, owner_headers)
    url = "/api/v1/invoices/" + doc["id"]
    assert (await client.get(url + "/history")).status_code == 401
    assert (
        await client.request(
            "DELETE", url, headers=employee_headers, json={"version": 1}
        )
    ).status_code == 403
    assert (
        await client.post(
            url + "/replacement",
            headers=employee_headers,
            json={"request_key": "unauthorized-request-001", "reason": "Correction"},
        )
    ).status_code == 403
    await grant_employee(mock_db, ["view", "create", "edit"])
    assert (
        await client.get(url + "/history", headers=employee_headers)
    ).status_code == 404
    assert (
        await client.request(
            "DELETE", url, headers=employee_headers, json={"version": 1}
        )
    ).status_code == 404
    assert (
        await client.post(
            url + "/replacement",
            headers=employee_headers,
            json={"request_key": "unassigned-request-00001", "reason": "Correction"},
        )
    ).status_code == 404


async def test_correction_reopens_same_draft_and_repeated_saves(
    client, owner_headers, mock_db
):
    await ensure_invoice_indexes(mock_db)
    await configure(client, owner_headers)
    original = await create(client, owner_headers)
    source = "/api/v1/invoices/" + original["id"]
    assert (
        await client.post(
            source + "/status",
            headers=owner_headers,
            json={"version": 1, "status": "issued"},
        )
    ).status_code == 200
    frozen = (await client.get(source, headers=owner_headers)).json()["data"]
    responses = await asyncio.gather(
        *(
            client.post(
                source + "/replacement",
                headers=owner_headers,
                json={
                    "reason": "Wrong business details",
                    "request_key": f"correction-unique-request-{i:03}",
                },
            )
            for i in range(5)
        )
    )
    assert all(r.status_code == 200 for r in responses), [r.text for r in responses]
    drafts = [r.json()["data"] for r in responses]
    assert len({d["id"] for d in drafts}) == 1
    draft = drafts[0]
    counter_before = await mock_db.counters.find_one({"_id": "INV"})
    for version in range(1, 4):
        payload = sample()
        payload["customer"]["name"] = f"Corrected Customer {version}"
        payload["items"][0].update(quantity="2", rate="100", gst_rate="18")
        payload["version"] = version
        response = await client.put(
            "/api/v1/invoices/" + draft["id"], headers=owner_headers, json=payload
        )
        assert response.status_code == 200, response.text
        saved = response.json()["data"]
        assert (
            saved["id"] == draft["id"]
            and saved["invoice_number"] == draft["invoice_number"]
        )
        assert (
            saved["replacement_for"] == original["id"]
            and saved["grand_total"] == "236.00"
        )
    resumed = (await client.get(source + "/correction", headers=owner_headers)).json()[
        "data"
    ]
    assert (
        resumed["id"] == draft["id"]
        and resumed["customer"]["name"] == "Corrected Customer 3"
    )
    assert resumed["source_status"] == "issued"
    reopened = await client.post(
        source + "/replacement",
        headers=owner_headers,
        json={"reason": "New opening", "request_key": "another-correction-opening-001"},
    )
    assert reopened.status_code == 200 and reopened.json()["data"]["id"] == draft["id"]
    assert (
        await mock_db.invoices.count_documents({"replacement_for": original["id"]}) == 1
    )
    assert (await mock_db.counters.find_one({"_id": "INV"}))["seq"] == counter_before[
        "seq"
    ]
    assert (await client.get(source, headers=owner_headers)).json()["data"] == frozen
    stale = await client.put(
        "/api/v1/invoices/" + draft["id"], headers=owner_headers, json=payload
    )
    assert stale.status_code == 409
    history = (
        await client.get(
            "/api/v1/invoices/" + draft["id"] + "/history", headers=owner_headers
        )
    ).json()["data"]
    assert len([e for e in history if e["action"] == "correction_draft_updated"]) == 3


async def test_latest_deleted_draft_reuse_preserves_tombstone_and_recovers(
    client, owner_headers, mock_db
):
    await ensure_invoice_indexes(mock_db)
    older = await create(client, owner_headers)
    latest = await create(client, owner_headers)
    url = "/api/v1/invoices/" + latest["id"]
    options = (await client.get(url + "/delete-options", headers=owner_headers)).json()[
        "data"
    ]
    assert options["eligible"]
    response = await client.request(
        "DELETE",
        url,
        headers=owner_headers,
        json={"version": 1, "reason": "Unneeded draft"},
    )
    assert response.status_code == 200 and response.json()["data"]["number_reusable"]
    assert (
        await client.request("DELETE", url, headers=owner_headers, json={"version": 1})
    ).status_code == 404
    # Each HTTP request constructs a fresh service: reuse survives in persisted counter state.
    replacement = await create(client, owner_headers)
    assert (
        replacement["invoice_number"] == latest["invoice_number"]
        and replacement["id"] != latest["id"]
    )
    assert replacement["number_reused_from"] == latest["id"]
    tombstone = await mock_db.invoices.find_one({"_id": ObjectId(latest["id"])})
    assert tombstone["is_deleted"] and tombstone["deletion_reason"] == "Unneeded draft"
    assert tombstone["invoice_number"] == latest["invoice_number"]
    assert any(e["action"] == "number_reused" for e in tombstone["history"])
    assert (await create(client, owner_headers))["invoice_number"] == "INV-000003"
    assert (await client.get(url, headers=owner_headers)).status_code == 404
    history = await client.get(url + "/history", headers=owner_headers)
    assert history.status_code == 200
    assert {"deleted", "number_reused"} <= {e["action"] for e in history.json()["data"]}
    assert older["invoice_number"] == "INV-000001"


async def test_old_gaps_and_concurrent_allocations_never_recycled(
    client, owner_headers, mock_db
):
    await ensure_invoice_indexes(mock_db)
    rows = [await create(client, owner_headers) for _ in range(3)]
    old_url = "/api/v1/invoices/" + rows[0]["id"]
    deleted = await client.request(
        "DELETE", old_url, headers=owner_headers, json={"version": 1}
    )
    assert deleted.status_code == 200 and not deleted.json()["data"]["number_reusable"]
    docs = await asyncio.gather(*(create(client, owner_headers) for _ in range(8)))
    assert len({d["invoice_number"] for d in docs}) == 8
    assert all(d["invoice_number"] != rows[0]["invoice_number"] for d in docs)
    latest = max(docs, key=lambda d: d["invoice_number"])
    results = await asyncio.gather(
        client.request(
            "DELETE",
            "/api/v1/invoices/" + latest["id"],
            headers=owner_headers,
            json={"version": 1},
        ),
        client.post("/api/v1/invoices", headers=owner_headers, json=sample()),
        client.post("/api/v1/invoices", headers=owner_headers, json=sample()),
    )
    assert all(r.status_code == 200 for r in results), [r.text for r in results]
    active = await mock_db.invoices.find({"is_deleted": False}).to_list(None)
    assert len({d["invoice_number"] for d in active}) == len(active)
    assert (await create(client, owner_headers))["invoice_number"] != rows[0][
        "invoice_number"
    ]


async def test_reusable_tail_has_only_one_concurrent_claim(
    client, owner_headers, mock_db
):
    await ensure_invoice_indexes(mock_db)
    doc = await create(client, owner_headers)
    assert (
        await client.request(
            "DELETE",
            "/api/v1/invoices/" + doc["id"],
            headers=owner_headers,
            json={"version": 1},
        )
    ).status_code == 200
    results = await asyncio.gather(*(create(client, owner_headers) for _ in range(8)))
    assert len({d["invoice_number"] for d in results}) == 8
    assert sum(d["invoice_number"] == doc["invoice_number"] for d in results) == 1


@pytest.mark.parametrize(
    "final_status", ["issued", "cancelled", "paid", "partially_paid"]
)
async def test_archive_retains_financial_data_pdf_and_number(
    client, owner_headers, mock_db, final_status
):
    await ensure_invoice_indexes(mock_db)
    await configure(client, owner_headers)
    doc = await create(client, owner_headers)
    url = "/api/v1/invoices/" + doc["id"]
    response = await client.post(
        url + "/status", headers=owner_headers, json={"version": 1, "status": "issued"}
    )
    issued = response.json()["data"]
    version = 2
    if final_status != "issued":
        response = await client.post(
            url + "/status",
            headers=owner_headers,
            json={
                "version": 2,
                "status": final_status,
                "reason": "Approved cancellation",
            },
        )
        assert response.status_code == 200, response.text
        version = 3
    before = (await client.get(url, headers=owner_headers)).json()["data"]
    pdf_before = pymupdf.open(
        stream=(await client.get(url + "/pdf", headers=owner_headers)).content,
        filetype="pdf",
    )[0].get_text()
    response = await client.post(
        url + "/archive",
        headers=owner_headers,
        json={"version": version, "reason": "Retain in archive"},
    )
    assert response.status_code == 200, response.text
    archived = response.json()["data"]
    assert archived["status"] == final_status and archived["is_archived"]
    for field in [
        "invoice_number",
        "customer",
        "company",
        "items",
        "grand_total",
        "gst_total",
        "issued_at",
    ]:
        assert archived[field] == before[field]
    assert (await client.get("/api/v1/invoices", headers=owner_headers)).json()["data"][
        "total"
    ] == 0
    assert (
        await client.get("/api/v1/invoices?archived=true", headers=owner_headers)
    ).json()["data"]["total"] == 1
    assert (
        await client.request(
            "DELETE", url, headers=owner_headers, json={"version": archived["version"]}
        )
    ).status_code == 409
    assert (
        await client.post(
            url + "/archive",
            headers=owner_headers,
            json={"version": archived["version"], "reason": "Again"},
        )
    ).status_code == 409
    pdf_after = pymupdf.open(
        stream=(await client.get(url + "/pdf", headers=owner_headers)).content,
        filetype="pdf",
    )[0].get_text()
    assert pdf_before == pdf_after
    assert (await create(client, owner_headers))["invoice_number"] != issued[
        "invoice_number"
    ]
    history = (await client.get(url + "/history", headers=owner_headers)).json()["data"]
    assert any(
        e["action"] == "archived" and e["reason"] == "Retain in archive"
        for e in history
    )


async def test_archive_correction_and_tombstone_permissions(
    client, owner_headers, employee_headers, mock_db
):
    await configure(client, owner_headers)
    doc = await create(client, owner_headers)
    url = "/api/v1/invoices/" + doc["id"]
    assert (
        await client.post(url + "/archive", json={"version": 1, "reason": "Archive"})
    ).status_code == 401
    assert (
        await client.get(url + "/correction", headers=employee_headers)
    ).status_code == 403
    assert (
        await client.post(
            url + "/archive",
            headers=employee_headers,
            json={"version": 1, "reason": "Archive"},
        )
    ).status_code == 403
    await grant_employee(mock_db, ["view", "create", "edit"])
    for suffix in ["/correction", "/delete-options", "/history"]:
        assert (
            await client.get(url + suffix, headers=employee_headers)
        ).status_code == 404
    assert (
        await client.post(
            url + "/archive",
            headers=employee_headers,
            json={"version": 1, "reason": "Archive"},
        )
    ).status_code == 404
    assert (
        await client.request("DELETE", url, headers=owner_headers, json={"version": 1})
    ).status_code == 200
    assert (
        await client.get(url + "/history", headers=employee_headers)
    ).status_code == 404


async def test_invoice_number_migration_dry_run_apply_and_guarded_rollback(mock_db):
    import importlib.util
    from pathlib import Path

    spec = importlib.util.spec_from_file_location(
        "invoice_number_migration",
        Path(__file__).parents[2] / "scripts" / "migrate_invoice_number_reuse.py",
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    await mock_db.invoices.create_index("invoice_number", unique=True)
    await mock_db.invoices.insert_one(
        {"invoice_number": "INV-000001", "is_deleted": False, "status": "draft"}
    )
    before = await mock_db.invoices.find({}).to_list(None)
    await module.migrate(mock_db)
    assert "invoice_number_1" in await mock_db.invoices.index_information()
    await module.migrate(mock_db, apply=True)
    await module.migrate(mock_db, apply=True)
    assert "invoice_number_1" not in await mock_db.invoices.index_information()
    assert await mock_db.invoices.find({}).to_list(None) == before
    await module.migrate(mock_db, apply=True, rollback=True)
    assert "invoice_number_1" in await mock_db.invoices.index_information()
    await module.migrate(mock_db, apply=True)
    await mock_db.invoices.update_one(
        {"invoice_number": "INV-000001"}, {"$set": {"is_deleted": True}}
    )
    await mock_db.invoices.insert_one(
        {"invoice_number": "INV-000001", "is_deleted": False, "status": "draft"}
    )
    with pytest.raises(RuntimeError, match="Duplicate invoice numbers"):
        await module.migrate(mock_db, apply=True, rollback=True)


async def test_deleted_correction_allows_one_new_active_workflow(
    client, owner_headers, mock_db
):
    await ensure_invoice_indexes(mock_db)
    await configure(client, owner_headers)
    original = await create(client, owner_headers)
    url = "/api/v1/invoices/" + original["id"]
    assert (
        await client.post(
            url + "/status",
            headers=owner_headers,
            json={"status": "issued", "version": 1},
        )
    ).status_code == 200
    first = (
        await client.post(
            url + "/replacement",
            headers=owner_headers,
            json={
                "reason": "First attempt",
                "request_key": "first-correction-attempt-001",
            },
        )
    ).json()["data"]
    assert (
        await client.request(
            "DELETE",
            "/api/v1/invoices/" + first["id"],
            headers=owner_headers,
            json={"version": 1, "reason": "Abandoned"},
        )
    ).status_code == 200
    assert (await client.get(url + "/correction", headers=owner_headers)).json()[
        "data"
    ] is None
    response = await client.post(
        url + "/replacement",
        headers=owner_headers,
        json={
            "reason": "Second attempt",
            "request_key": "second-correction-attempt-001",
        },
    )
    assert response.status_code == 200, response.text
    second = response.json()["data"]
    assert second["id"] != first["id"] and second["replacement_for"] == original["id"]
    assert (
        await mock_db.invoices.count_documents(
            {"replacement_for": original["id"], "is_deleted": False}
        )
        == 1
    )
    assert (
        await mock_db.invoices.count_documents({"replacement_for": original["id"]}) == 2
    )
    await client.post(
        url + "/cancel",
        headers=owner_headers,
        json={"version": 2, "reason": "Approved cancellation"},
    )
    assert (
        await client.post(
            "/api/v1/invoices/" + second["id"] + "/status",
            headers=owner_headers,
            json={"version": 1, "status": "issued"},
        )
    ).status_code == 200
    assert (
        await client.post(
            url + "/replacement",
            headers=owner_headers,
            json={
                "reason": "Another attempt",
                "request_key": "third-correction-attempt-001",
            },
        )
    ).status_code == 409


@pytest.mark.parametrize("status", ["draft", "issued", "partially_paid", "paid"])
async def test_smart_copy_preserves_source_and_payment_records(client, owner_headers, mock_db, status):
    from copy import deepcopy
    await ensure_invoice_indexes(mock_db)
    source = await create(client, owner_headers)
    source_id = ObjectId(source["id"])
    await mock_db.invoices.update_one({"_id": source_id}, {"$set": {
        "status": status, "paid_amount": "50.00", "outstanding_balance": "100.00",
        "settlement_reference": "original-settlement",
    }})
    payment_id = (await mock_db.payments.insert_one({"invoice_id": source["id"], "amount": "50.00"})).inserted_id
    original = deepcopy(await mock_db.invoices.find_one({"_id": source_id}))
    payment = deepcopy(await mock_db.payments.find_one({"_id": payment_id}))
    payload = sample() | {"source_invoice_id": source["id"], "invoice_date": "2026-12-02", "due_date": "2026-12-05"}
    payload["items"][0]["quantity"] = "4"
    copied = await create(client, owner_headers, payload)
    assert copied["id"] != source["id"]
    assert copied["invoice_number"] != source["invoice_number"]
    assert copied["status"] == "draft" and copied["issued_at"] is None
    assert copied["duplicated_from"] == source["id"]
    assert copied["replacement_for"] is None
    assert copied["invoice_date"] == "2026-12-02"
    assert copied["due_date"] == "2026-12-05"
    assert copied["subtotal"] == "31014.84"
    for key in ["paid_amount", "outstanding_balance", "settlement_reference"]:
        assert key not in copied
    assert copied["revisions"] == []
    assert copied["history"][0]["action"] == "duplicated"
    assert await mock_db.invoices.find_one({"_id": source_id}) == original
    assert await mock_db.payments.find_one({"_id": payment_id}) == payment
    assert await mock_db.payments.count_documents({"invoice_id": copied["id"]}) == 0
    assert await mock_db.audit_logs.find_one({"metadata.invoice_id": copied["id"], "metadata.source": source["id"]})


async def test_smart_copy_cancelled_and_unassigned_sources_blocked(client, owner_headers, employee_headers, mock_db):
    source = await create(client, owner_headers)
    payload = sample() | {"source_invoice_id": source["id"]}
    await mock_db.invoices.update_one({"_id": ObjectId(source["id"])}, {"$set": {"status": "cancelled"}})
    r = await client.post("/api/v1/invoices", headers=owner_headers, json=payload)
    assert r.status_code == 409
    # Access is checked in the backend even when a caller supplies a source ID.
    from app.core.exceptions import NotFoundError
    from app.features.auth.models import User
    from app.features.invoices.service import InvoiceService
    actor = User(id=str(ObjectId()), mobile="9000000099", role="owner")
    with pytest.raises(NotFoundError):
        await InvoiceService(mock_db, None).get(str(ObjectId()), actor)
    assert (await client.post("/api/v1/invoices", headers=employee_headers, json=payload)).status_code == 403
    assert await mock_db.invoices.count_documents({}) == 1


async def test_manual_number_draft_issue_lock_audit_pdf_and_allocation(client, owner_headers, mock_db):
    await ensure_invoice_indexes(mock_db)
    await configure(client, owner_headers)
    doc = await create(client, owner_headers, sample() | {"invoice_number": "INV-000003"})
    url = "/api/v1/invoices/" + doc["id"]
    assert doc["invoice_number"] == "INV-000003"
    assert (await client.get(url, headers=owner_headers)).json()["data"]["invoice_number"] == "INV-000003"
    duplicate = await client.post("/api/v1/invoices", headers=owner_headers, json=sample() | {"invoice_number": "INV-000003"})
    assert duplicate.status_code == 409 and "already exists" in duplicate.text
    first = await create(client, owner_headers)
    second = await create(client, owner_headers)
    third = await create(client, owner_headers)
    assert [first["invoice_number"], second["invoice_number"], third["invoice_number"]] == ["INV-000001", "INV-000002", "INV-000004"]
    edited = await client.put(url, headers=owner_headers, json=sample() | {"invoice_number": "INV-0000011"})
    assert edited.status_code == 200, edited.text
    changed = edited.json()["data"]
    assert changed["history"][-1]["previous_invoice_number"] == "INV-000003"
    assert changed["history"][-1]["invoice_number"] == "INV-0000011"
    issued = await client.post(url + "/status", headers=owner_headers, json={"status": "issued", "version": changed["version"]})
    assert issued.status_code == 200, issued.text
    assert (await client.put(url, headers=owner_headers, json=sample() | {"invoice_number": "INV-000099", "version": 3})).status_code == 409
    pdf = await client.get(url + "/pdf", headers=owner_headers)
    assert pdf.status_code == 200
    assert "INV-0000011" in "".join(page.get_text() for page in pymupdf.open(stream=pdf.content, filetype="pdf"))
    listing = (await client.get("/api/v1/invoices", headers=owner_headers)).json()["data"]["items"]
    assert next(row for row in listing if row["id"] == doc["id"])["invoice_number"] == "INV-0000011"


@pytest.mark.parametrize("number", ["", " ", "INV-bad", "INV-12", "OTHER-000001", "INV-" + "1" * 50, "INV-000001\nHeader: bad"])
async def test_invalid_custom_invoice_numbers(client, owner_headers, number):
    response = await client.post("/api/v1/invoices", headers=owner_headers, json=sample() | {"invoice_number": number})
    assert response.status_code in {400, 422}, response.text


async def test_manual_number_concurrent_create_update_and_suggestion(client, owner_headers, mock_db):
    await ensure_invoice_indexes(mock_db)
    before = await mock_db.counters.find_one({"_id": "INV"})
    suggested = await client.get("/api/v1/invoices/number-suggestion", headers=owner_headers)
    assert suggested.status_code == 200 and suggested.json()["data"]["invoice_number"] == "INV-000001"
    assert await mock_db.counters.find_one({"_id": "INV"}) == before
    responses = await asyncio.gather(*(client.post("/api/v1/invoices", headers=owner_headers, json=sample() | {"invoice_number": "INV-000001"}) for _ in range(5)))
    assert sorted(r.status_code for r in responses) == [200, 409, 409, 409, 409]
    docs = await asyncio.gather(*(create(client, owner_headers) for _ in range(5)))
    assert len({d["invoice_number"] for d in docs}) == 5
    results = await asyncio.gather(*(client.put("/api/v1/invoices/" + d["id"], headers=owner_headers, json=sample() | {"invoice_number": "INV-000100"}) for d in docs))
    assert sorted(r.status_code for r in results) == [200, 409, 409, 409, 409]


async def test_existing_customer_snapshot_search_filter_and_assignment_copy(client, owner_headers, employee_headers, mock_db):
    from copy import deepcopy
    employee_id = await grant_employee(mock_db, ["view", "create", "edit"])
    customer = Customer(customer_code="AFS-CUS-SMART", user_id=str(ObjectId()), full_name="Smart Company", mobile="9999999911", address={"line1":"Saved street","city":"Pune","state":"Maharashtra","pincode":"411030"})
    cid = str((await mock_db.customers.insert_one(customer.model_dump(by_alias=True, exclude={"id"}))).inserted_id)
    original_customer = deepcopy(await mock_db.customers.find_one({"_id": ObjectId(cid)}))
    source = await create(client, owner_headers, sample() | {"customer_id": cid})
    unrelated = await create(client, owner_headers)
    url = "/api/v1/invoices"
    body = sample() | {"source_invoice_id":source["id"],"customer_id":cid}
    assert (await client.post(url, headers=employee_headers, json=body)).status_code == 404
    assert (await client.get(url + "?customer_id=" + cid, headers=employee_headers)).json()["data"]["items"] == []
    assert (await client.get(url + "/customers?search=Smart", headers=employee_headers)).json()["data"] == []
    await mock_db.applications.insert_one({"customer_id":cid,"assigned_to":employee_id,"is_deleted":False,"application_code":"AFS-APP-SMART","user_id":customer.user_id,"product_category":"loan","product_id":str(ObjectId()),"form_definition_id":str(ObjectId())})
    options = (await client.get(url + "/customers?search=Smart", headers=employee_headers)).json()["data"]
    assert len(options) == 1 and options[0]["id"] == cid
    rows = (await client.get(url + "?customer_id=" + cid, headers=employee_headers)).json()["data"]["items"]
    assert [row["id"] for row in rows] == [source["id"]]
    assert unrelated["id"] not in [row["id"] for row in rows]
    body["customer"]["address"] = "Invoice-only address"
    copied = await create(client, employee_headers, body)
    assert copied["customer"]["address"] == "Invoice-only address"
    assert await mock_db.customers.find_one({"_id": ObjectId(cid)}) == original_customer
    # Existing-customer creation without a source has no inherited item or payment state.
    fresh = await create(client, employee_headers, sample() | {"customer_id":cid})
    assert fresh["duplicated_from"] is None and fresh["status"] == "draft"
    await mock_db.applications.delete_many({})
    assert (await client.post(url, headers=employee_headers, json=body)).status_code == 404


async def test_custom_numbers_cannot_bypass_tombstone_reuse_policy(client, owner_headers, mock_db):
    await ensure_invoice_indexes(mock_db)
    first = await create(client, owner_headers)
    await create(client, owner_headers)
    assert (await client.request("DELETE", "/api/v1/invoices/" + first["id"], headers=owner_headers, json={"version":1})).status_code == 200
    response = await client.post("/api/v1/invoices", headers=owner_headers, json=sample() | {"invoice_number":first["invoice_number"]})
    assert response.status_code == 409


@pytest.mark.parametrize("state,allowed", [("issued",True),("paid",False),("partially_paid",False),("cancelled",False)])
async def test_smart_copy_preserves_reissued_eligibility(client, owner_headers, mock_db, state, allowed):
    source = await create(client, owner_headers)
    await mock_db.invoices.update_one({"_id":ObjectId(source["id"])},{"$set":{"status":state,"reissued_at":source["created_at"]}})
    response = await client.post("/api/v1/invoices", headers=owner_headers, json=sample() | {"source_invoice_id":source["id"]})
    assert response.status_code == (200 if allowed else 409), response.text


async def test_paid_source_copy_can_issue_with_independent_payment_lifecycle(client, owner_headers, mock_db):
    from copy import deepcopy
    await configure(client, owner_headers)
    source = await create(client, owner_headers)
    source_url = "/api/v1/invoices/" + source["id"]
    for version, state in [(1,"issued"),(2,"paid")]:
        assert (await client.post(source_url + "/status", headers=owner_headers, json={"version":version,"status":state})).status_code == 200
    original = deepcopy(await mock_db.invoices.find_one({"_id":ObjectId(source["id"])}))
    copied = await create(client, owner_headers, sample() | {"source_invoice_id":source["id"],"invoice_number":"INV-0000016"})
    new_url = "/api/v1/invoices/" + copied["id"]
    edited = await client.put(new_url, headers=owner_headers, json=sample() | {"invoice_number":"INV-0000016"})
    assert edited.status_code == 200
    issued = await client.post(new_url + "/status", headers=owner_headers, json={"version":2,"status":"issued"})
    assert issued.status_code == 200 and issued.json()["data"]["invoice_number"] == "INV-0000016"
    partial = await client.post(new_url + "/status", headers=owner_headers, json={"version":3,"status":"partially_paid"})
    assert partial.status_code == 200
    assert await mock_db.invoices.find_one({"_id":ObjectId(source["id"])}) == original
