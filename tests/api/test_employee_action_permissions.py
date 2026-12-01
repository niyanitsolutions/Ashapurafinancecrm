"""Employee actions use saved grants; Daily Update remains scoped independently."""

import pytest
from app.features.customer.models import Application
from bson import ObjectId
from test_daily_operations import create
from test_daily_simple_entry import follow
from test_daily_simple_entry import (
    staff as staff,  # noqa: PLC0414 -- expose the shared pytest fixture
)
from test_leads import (
    _create_employee,
    _create_lead,
    _grant_leads_actions,
    _lead_master_data,
    _lead_payload,
)
from test_workflow import _login


@pytest.mark.parametrize(
    "actions", [[], ["view"], ["view", "edit"], ["view", "create"]]
)
async def test_saved_lead_grants_enforce_read_create_edit_followup_and_update(
    client, mock_db, owner_headers, master_data, actions
):
    employee = await _create_employee(client, owner_headers, master_data)
    await _grant_leads_actions(
        client, owner_headers, employee["id"], actions, "Action test"
    )
    headers = await _login(client, "9511111111", "InitialPass1!")
    master = await _lead_master_data(mock_db)
    lead = await _create_lead(client, owner_headers, master, assigned_to=employee["id"])
    url = f"/api/v1/leads/{lead['id']}"
    grants = (await client.get("/api/v1/my-permissions", headers=headers)).json()[
        "data"
    ]["grants"]
    assert set(grants.get("leads:leads", [])) == set(actions)
    assert (await client.get(url, headers=headers)).status_code == (
        200 if "view" in actions else 403
    )
    response = await client.post(
        "/api/v1/leads",
        headers=headers,
        json=_lead_payload(master, mobile="9611112222"),
    )
    assert response.status_code == (200 if "create" in actions else 403), response.text
    for method, suffix, payload in [
        ("PATCH", "", {"remarks": "Permitted edit"}),
        (
            "POST",
            "/follow-up",
            {"next_follow_up_date": "2027-01-05", "comment": "Call"},
        ),
        ("POST", "/stage", {"stage": "document_collection"}),
    ]:
        response = await client.request(
            method, url + suffix, headers=headers, json=payload
        )
        assert response.status_code == (200 if "edit" in actions else 403), (
            response.text
        )
    # Ownership remains a separate boundary even for an employee with Edit.
    await mock_db.leads.update_one(
        {"_id": ObjectId(lead["id"])}, {"$set": {"assigned_to": str(ObjectId())}}
    )
    assert (
        await client.patch(url, headers=headers, json={"remarks": "Forbidden"})
    ).status_code == 403
    assert (await client.get(url, headers=owner_headers)).status_code == 200
    assert (
        await client.patch(url, headers=owner_headers, json={"remarks": "Owner"})
    ).status_code == 200


@pytest.mark.parametrize("linked_kind", ["lead", "application"])
async def test_default_daily_access_includes_assigned_linked_entries_only(
    client, mock_db, owner_headers, staff, linked_kind
):
    employee, headers, other, other_headers = staff
    record = await create(client, headers, "follow-ups", follow())
    master = await _lead_master_data(mock_db)
    if linked_kind == "lead":
        lead = await _create_lead(
            client, owner_headers, master, assigned_to=employee["id"]
        )
        linked_id = lead["id"]
        collection = mock_db.leads
        links = {"lead_id": linked_id, "lead_oid": ObjectId(linked_id)}
    else:
        app = Application(
            application_code="AFS-APP-TEST",
            user_id=str(ObjectId()),
            product_category="loan",
            product_id=master["loan_product_id"],
            form_definition_id=str(ObjectId()),
            assigned_to=employee["id"],
        )
        linked_id = str(
            (
                await mock_db.applications.insert_one(app.model_dump(exclude={"id"}))
            ).inserted_id
        )
        collection = mock_db.applications
        links = {"application_id": linked_id, "application_oid": ObjectId(linked_id)}
    await mock_db.daily_follow_ups.update_one(
        {"_id": ObjectId(record["id"])},
        {"$set": {**links, "working_key": f"{linked_kind}:{linked_id}"}},
    )
    url = f"/api/v1/daily-operations/follow-ups/{record['id']}"
    grants = (await client.get("/api/v1/my-permissions", headers=headers)).json()[
        "data"
    ]["grants"]
    assert "leads:leads" not in grants and "customer:customers" not in grants
    for actor_headers, total in [(headers, 1), (other_headers, 0), (owner_headers, 1)]:
        response = await client.get(
            "/api/v1/daily-operations/follow-ups", headers=actor_headers
        )
        assert response.status_code == 200, response.text
        assert response.json()["data"]["total"] == total
    assert (await client.get(url, headers=headers)).status_code == 200
    changed = await client.patch(
        url, headers=headers, json=follow(remarks="Updated daily entry", version=1)
    )
    assert changed.status_code == 200, changed.text
    assert (await client.get(url, headers=other_headers)).status_code == 403
    assert (
        await client.patch(url, headers=other_headers, json=follow(version=2))
    ).status_code == 403
    # Current linked assignment wins over the daily entry's saved assignment.
    await collection.update_one(
        {"_id": ObjectId(linked_id)}, {"$set": {"assigned_to": other["id"]}}
    )
    assert (await client.get(url, headers=headers)).status_code == 403
    assert (await client.get(url, headers=other_headers)).status_code == 200
    assert (await client.get(url, headers=owner_headers)).status_code == 200
