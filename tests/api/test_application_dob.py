"""DOB regressions use in-memory MongoDB and fake Redis only."""

import runpy
from pathlib import Path

import pytest
from app.core.exceptions import ValidationError
from app.features.auth.models import User
from app.features.customer.field_validation import validate_field_value
from app.features.customer.models import (
    Application,
    ApplicationFormDefinition,
    FormFieldDefinition,
)
from app.features.customer.schemas import UpdateApplicationRequest
from app.features.customer.service import CustomerService
from bson import ObjectId
from customer_test_helpers import start_legacy_customer
from test_customer import (
    _seed_product_and_form,
    _seed_workflow_definitions,
    _signup_via_otp,
)

PRODUCTS = runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts/seed_product_schemas.py"))["LOAN_PRODUCTS"]


@pytest.mark.parametrize("product", PRODUCTS, ids=lambda product: product["name"])
async def test_every_loan_schema_dob_round_trip(mock_db, mock_redis, product):
    fields = [field for _, section in product["sections"] for field in section]
    dob_fields = [field for field in fields if "birth" in field.key]
    assert bool(dob_fields) == (product["name"] in {"Personal Loan", "Business Loan"})
    # No new DOB is introduced into products whose authored schema has none.
    schema = ApplicationFormDefinition(product_category="loan", product_id=str(ObjectId()), fields=fields)
    schema_id = (await mock_db.application_form_definitions.insert_one(schema.model_dump(by_alias=True, exclude={"id"}))).inserted_id
    user = User(id=str(ObjectId()), mobile="9000000091", role="customer", status="active")
    answers = {field.key: "2004-05-29" for field in dob_fields}
    answers["historical_answer"] = "unchanged"
    application = Application(application_code="DOB-TEST", user_id=user.require_id(), product_category="loan", product_id=schema.product_id, form_definition_id=str(schema_id), form_data=answers)
    app_id = (await mock_db.applications.insert_one(application.model_dump(by_alias=True, exclude={"id"}))).inserted_id
    service = CustomerService(mock_db, mock_redis)
    saved = await service.update_application(str(app_id), UpdateApplicationRequest(form_data=answers), user)
    assert saved.form_data == answers
    assert (await mock_db.applications.find_one({"_id": app_id}))["form_data"] == answers
    assert (await service.get_own_application(str(app_id), user)).form_data == answers
    for field in dob_fields:
        for invalid in ("2023-02-29", "2000-04-31", "2999-01-01", "29-05-2004", "29/05/2004", "20040529", True):
            with pytest.raises(ValidationError):
                await service.update_application(str(app_id), UpdateApplicationRequest(form_data={**answers, field.key: invalid}), user)
            assert (await mock_db.applications.find_one({"_id": app_id}))["form_data"] == answers


@pytest.mark.parametrize("required", [False, True])
def test_dob_calendar_validation_without_schema_validation_block(required):
    field = FormFieldDefinition(key="dob", label="Date of Birth", field_type="date", required=required)
    assert bool(validate_field_value(field, "")) == required
    assert validate_field_value(field, "2024-02-29") is None
    assert validate_field_value(field, "2000-02-29") is None
    for value in ("1900-02-29", "2023-02-29", "2000-13-01", "2999-01-01", "01/01/2000", "2000-01-01T00:00:00Z"):
        assert validate_field_value(field, value)
    # Future dates in unrelated fields keep their previous behavior.
    other = FormFieldDefinition(key="appointment", label="Appointment", field_type="date", required=False)
    assert validate_field_value(other, "2999-01-01") is None


@pytest.mark.parametrize("product_name", ["Personal Loan", "Business Loan"])
async def test_dob_api_submit_and_response(client, mock_db, owner_headers, product_name):
    await _seed_workflow_definitions(mock_db)
    product = await _seed_product_and_form(mock_db, product_name=product_name)
    await mock_db.application_form_definitions.update_one(
        {"product_id": product["product_id"]},
        {"$set": {"fields": [{"key": "date_of_birth", "label": "Date of Birth", "field_type": "date", "required": True}], "required_documents": [], "repeatable_groups": [{"key": "co_applicants", "label": "Co-applicants", "min_count": 0, "fields": [{"key": "dob", "label": "DOB", "field_type": "date", "required": False}]}]}},
    )
    mobile = "9722222291"
    registration = await start_legacy_customer(client, mobile)
    headers = await _signup_via_otp(client, mobile, registration.json()["data"]["dev_otp"])
    profile = await client.post("/api/v1/customers/me", json={"full_name": "DOB Test Customer"}, headers=headers)
    assert profile.status_code == 200
    response = await client.post("/api/v1/applications", json={"product_category": "loan", "product_id": product["product_id"]}, headers=headers)
    assert response.status_code == 200, response.text
    app_id = response.json()["data"]["id"]
    path = f"/api/v1/applications/{app_id}"
    for value in ("2023-02-29", "2999-01-01", "29/05/2004"):
        response = await client.patch(path, json={"form_data": {"date_of_birth": value}}, headers=headers)
        assert response.status_code == 422, response.text
    response = await client.patch(path, json={"form_data": {"date_of_birth": "2004-05-29", "co_applicants": [{"dob": "2999-01-01"}]}}, headers=headers)
    assert response.status_code == 422, response.text
    answers = {"date_of_birth": "2004-05-29", "co_applicants": [{"dob": "2000-02-29"}]}
    for _ in range(2):
        response = await client.patch(path, json={"form_data": answers}, headers=headers)
        assert response.status_code == 200, response.text
        assert response.json()["data"]["form_data"]["date_of_birth"] == "2004-05-29"
    response = await client.post(path + "/submit", json={}, headers=headers)
    assert response.status_code == 200, response.text
    assert response.json()["data"]["status"] == "submitted"
    assert response.json()["data"]["form_data"]["date_of_birth"] == "2004-05-29"
    assert (await mock_db.applications.find_one({"_id": ObjectId(app_id)}))["form_data"] == answers
