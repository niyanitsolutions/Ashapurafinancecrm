# ruff: noqa: F811
"""Real disposable MongoDB persistence for the new duration metadata."""
from bson import ObjectId
from test_daily_simple_entry import follow, staff  # noqa: F401
from test_partner_daily_commission_workflow import (  # noqa: F401
    mock_db,
    partner_replica_db,
)


async def test_duration_roundtrip_no_clear_history_and_employee_isolation(client, mock_db, staff):
    _, headers, _, other_headers = staff
    path = "/api/v1/daily-operations/follow-ups"
    created = await client.post(path, headers=headers, json=follow())
    assert created.status_code == 200, created.text
    row = created.json()["data"]
    for period, date in [("3", "2027-03-24"), ("6", "2027-06-22"), ("9", "2027-09-20"), ("12", "2027-12-24"), ("custom", "2028-02-29"), ("no", None)]:
        payload = follow(status="Re-Eligible", due_date=None, reeligible_period=period,
                         reeligible_date=date, version=row["version"], remarks="Confirmed review " + period)
        response = await client.patch(path + "/" + row["id"], headers=headers, json=payload)
        assert response.status_code == 200, response.text
        row = response.json()["data"]
        assert row["reeligible_period"] == period and row["reeligible_date"] == date
        fetched = await client.get(path + "/" + row["id"], headers=headers)
        assert fetched.status_code == 200
        assert fetched.json()["data"]["reeligible_date"] == date
        raw = await mock_db.daily_follow_ups.find_one({"_id": ObjectId(row["id"])})
        assert raw["reeligible_period"] == period
        assert raw["reeligible_state"] == ("inactive" if period == "no" else "waiting")
    assert len(raw["history"]) >= 6
    denied = await client.get(path + "/" + row["id"], headers=other_headers)
    assert denied.status_code in (403, 404)
    invalid = follow(status="Re-Eligible", due_date=None, reeligible_period="custom", reeligible_date="2027-02-30")
    assert (await client.post(path, headers=headers, json=invalid)).status_code == 422
    invalid.update(reeligible_date="2027-03-24", remarks=" ")
    assert (await client.post(path, headers=headers, json=invalid)).status_code == 422
    raw_after = await mock_db.daily_follow_ups.find_one({"_id": ObjectId(row["id"])})
    assert raw_after["version"] == raw["version"]
