"""Attendance is naturally month-bounded; stress historical volume, not fake logins."""

import json
import os
import time
from datetime import timedelta
from pathlib import Path

import pytest
from app.features.access_control.models import RolePermission
from app.utils.datetime import to_ist, utc_now
from test_table_performance import mock_db as mongo_fixture
from test_table_performance import partner_replica_db as replica_fixture
from test_unified_operations import seed_team
from test_workflow import _login

mock_db = mongo_fixture
partner_replica_db = replica_fixture


@pytest.mark.skipif(os.environ.get("AFS_TABLE_PERFORMANCE") != "1", reason="Owned historical attendance benchmark")
@pytest.mark.parametrize("size", [100, 1000, 5000, pytest.param(10000, marks=pytest.mark.skipif(os.environ.get("AFS_TABLE_10000") != "1", reason="Optional future 10,000-record check"))])
async def test_attendance_history_scale(client, mock_db, owner_headers, size):
    _owner, team = await seed_team(mock_db)
    permission = await mock_db.permissions.find_one({"module": "daily_operations", "resource": "sessions"})
    for employee, _ in team:
        role = await mock_db.employee_roles.find_one({"employee_id": employee.require_id()})
        await mock_db.role_permissions.insert_one(RolePermission(role_id=role["role_id"], permission_id=str(permission["_id"]), granted_actions=["view"]).model_dump(exclude={"id"}))
    today = to_ist(utc_now()).date()
    days = []
    for i in range(size):
        user = team[i % 3][1]
        day = today-timedelta(days=i//3)
        days.append({"_id": f"{user.require_id()}:{day.isoformat()}", "date": day.isoformat(), "user_id": user.require_id()})
    await mock_db.attendance_days.insert_many(days)
    measurements = []
    for role in range(4):
        headers = owner_headers if role == 0 else await _login(client, team[role-1][1].mobile, "InitialPass1!")
        for sample in ["first-request", "repeat-request"]:
            started = time.perf_counter()
            response = await client.get("/api/v1/daily-operations/sessions?page_size=20", headers=headers)
            assert response.status_code == 200, response.text
            data = response.json()["data"]
            expected = sum(day["date"][:7] == today.isoformat()[:7] and (role == 0 or day["user_id"] == team[role-1][1].require_id()) for day in days)
            assert data["total"] == expected
            measurements.append({"role": "owner" if role == 0 else f"employee-{role}", "sample": sample, "ms": round((time.perf_counter()-started)*1000, 2), "total": data["total"], "rows": len(data["items"])})
    Path(f"frontend/node_modules/.cache/table-performance/attendance-{size}.json").write_text(json.dumps({"historical_days": size, "measurements": measurements}, indent=2))
