"""Real bounded CSV preview timings; existing import limits are not increased."""

import json
import os
import time
from pathlib import Path

import pytest
from app.features.access_control.models import RolePermission
from test_table_performance import mock_db as mongo_fixture
from test_table_performance import partner_replica_db as replica_fixture
from test_unified_operations import seed_team
from test_workflow import _login

mock_db = mongo_fixture
partner_replica_db = replica_fixture


@pytest.mark.skipif(os.environ.get("AFS_TABLE_PERFORMANCE") != "1", reason="Owned import preview measurements")
async def test_import_preview_supported_sizes_and_existing_limit(client, mock_db, owner_headers):
    _owner, team = await seed_team(mock_db)
    permission = await mock_db.permissions.find_one({"module": "daily_operations", "resource": "issues"})
    for employee, _ in team:
        role = await mock_db.employee_roles.find_one({"employee_id": employee.require_id()})
        await mock_db.role_permissions.insert_one(RolePermission(role_id=role["role_id"], permission_id=str(permission["_id"]), granted_actions=["view", "import"]).model_dump(exclude={"id"}))
    results = []
    for role in range(4):
        headers = owner_headers if not role else await _login(client, team[role-1][1].mobile, "InitialPass1!")
        for size in [100, 500, 501]:
            content = "DATE,INQUIRY OR ISSUE,Priority,Status\n" + "".join(f"2026-12-24,Synthetic preview inquiry {i},medium,OPEN\n" for i in range(size))
            started = time.perf_counter()
            response = await client.post("/api/v1/daily-operations/transfers/issues/preview", headers=headers, files={"file": ("synthetic-preview.csv", content.encode(), "text/csv")}, data={"mapping": "{}", "allow_updates": "false"})
            elapsed = round((time.perf_counter()-started)*1000, 2)
            if size <= 500:
                assert response.status_code == 200, response.text
                assert len(response.json()["data"]["rows"]) == size
                assert all(not row["errors"] for row in response.json()["data"]["rows"])
            else:
                assert response.status_code == 422, response.text
                assert "500" in response.json()["error"]["message"]
            results.append({"role": "owner" if not role else f"employee-{role}", "uploaded_rows": size, "ms": elapsed, "status": response.status_code})
    assert await mock_db.operational_issues.count_documents({}) == 0
    Path("frontend/node_modules/.cache/table-performance/import-preview.json").write_text(json.dumps(results, indent=2))
