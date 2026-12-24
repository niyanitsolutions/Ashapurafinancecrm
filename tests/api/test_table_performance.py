"""Opt-in real read-path timings; only the owned replica-set fixture is used."""

import json
import os
import time
from datetime import timedelta
from pathlib import Path

import pytest
from app.features.access_control.models import RolePermission
from app.features.auth.models import User
from app.features.customer.models import Application, Customer
from app.features.daily_operations import views as daily_views
from app.features.daily_operations.service import DailyOperationsService
from app.features.employee_transfers import views as transfer_views
from app.features.employee_transfers.indexes import install as transfer_indexes
from app.features.leads import document_collection
from app.utils.datetime import ist_date_to_utc_midnight, to_ist, utc_now
from bson import ObjectId
from pymongo import monitoring
from test_customer import _seed_product_and_form
from test_partner_daily_commission_workflow import mock_db as mongo_fixture
from test_partner_daily_commission_workflow import partner_replica_db as replica_fixture
from test_performance_endpoints import baseline_module
from test_unified_operations import seed_team
from test_workflow import _login

mock_db = mongo_fixture
partner_replica_db = replica_fixture


class ReadTimings(monitoring.CommandListener):
    """Command durations only: never save query values, tokens or connection details."""
    active = None

    def started(self, event):
        pass

    def succeeded(self, event):
        if self.active is not None and event.command_name in {"find", "aggregate", "getMore", "count", "distinct"}:
            self.active.append((event.command_name, event.duration_micros))

    def failed(self, event):
        pass


timings = ReadTimings()
monitoring.register(timings)


async def seed_matrix(db, size):
    owner, team = await seed_team(db)
    await transfer_indexes(db)
    product = await _seed_product_and_form(db)
    form = await db.application_form_definitions.find_one({"product_id": product["product_id"]})
    permissions = await db.permissions.find({"module": "daily_operations"}).to_list(None)
    for employee, _ in team:
        role = await db.employee_roles.find_one({"employee_id": employee.require_id()})
        for permission in permissions:
            await db.role_permissions.update_one(
                {"role_id": role["role_id"], "permission_id": str(permission["_id"])},
                {"$set": RolePermission(role_id=role["role_id"], permission_id=str(permission["_id"]), granted_actions=["view", "import", "export"]).model_dump(exclude={"id"})}, upsert=True,
            )
    now = utc_now()
    day = ist_date_to_utc_midnight(to_ist(now).date())
    rows = {key: [] for key in ["users", "customers", "applications", "daily_follow_ups", "daily_progress_entries", "operational_issues", "employee_work_transfers", "employee_work_transfer_states"]}
    for i in range(size):
        uid, cid, aid, fid, tid, rid = (ObjectId() for _ in range(6))
        employee, user = team[i % 3]
        eid = employee.require_id()
        name, mobile = f"Synthetic Table Customer {i:05d}", f"97009{i:05d}"
        created = now - timedelta(seconds=i)
        rows["users"].append({"_id": uid, **User(role="customer", mobile=mobile).model_dump(exclude={"id"}), "registration_primary_employee_id": eid})
        rows["customers"].append({"_id": cid, **Customer(user_id=str(uid), customer_code=f"TABLE-CUS-{i:05d}", full_name=name, mobile=mobile, primary_employee_id=eid).model_dump(exclude={"id"})})
        rows["applications"].append({"_id": aid, **Application(application_code=f"TABLE-APP-{i:05d}", user_id=str(uid), customer_id=str(cid), product_category="loan", product_id=product["product_id"], form_definition_id=str(form["_id"]), assigned_to=eid, status="draft", created_at=created, form_data={"notes": "synthetic detail " * 100}).model_dump(exclude={"id"})})
        status = ["FOLLOW UP PENDING", "REJECTED WITH REASON", "Re-Eligible", "DISBURSE"][i % 4]
        follow = {"_id": fid, "is_deleted": False, "version": 1, "created_at": created, "updated_at": created, "date": day, "remarks_date": day, "customer_name": name, "customer_number": mobile, "loan_type": "Personal Loan", "bank": "Synthetic Bank", "banks": [{"name": "Synthetic Bank", "option_id": "synthetic"}], "assigned_to": eid, "application_id": str(aid), "application_oid": aid, "customer_id": str(cid), "customer_oid": cid, "user_id": str(uid), "status": status, "reeligible_state": "ready" if i % 4 == 2 else "inactive", "reeligible_date": day, "due_date": day + timedelta(days=1), "remarks": "Synthetic table benchmark", "history": [{"source": "synthetic", "remarks": "preserved " * 100} for _ in range(8)], "working_key": f"application:{aid}", "activity_key": f"table:{aid}", "import_key": f"table:{aid}"}
        if i % 4 == 1:
            follow["rejection_reason"] = "Synthetic rejection reason"
        if i % 4 == 3:
            follow.update(approved_bank_name="Synthetic Bank", approved_amount=100000, disbursed_amount=90000, disbursed_at=day-timedelta(days=100), topup_enabled=True, topup_period="3", topup_eligibility_date=day-timedelta(days=1))
        rows["daily_follow_ups"].append(follow)
        rows["daily_progress_entries"].append({"_id": ObjectId(), "case_id": None, "import_key": f"progress:{i}", "source": "manual", "is_deleted": False, "version": 1, "date": day, "customer_name": name, "customer_number": mobile, "loan_type": "Personal Loan", "bank": "Synthetic Bank", "assigned_to": eid, "status": "Application login", "next_action": "Synthetic review", "created_at": created, "updated_at": created, "history": []})
        rows["operational_issues"].append({"_id": ObjectId(), "is_deleted": False, "version": 1, "date": day, "import_key": f"issue:{i}", "employee_id": eid, "created_by": user.require_id(), "assigned_to": eid, "inquiry": name, "priority": "medium", "status": "OPEN", "created_at": created, "history": []})
        # Independent transferred workspace; no application or identity is overwritten.
        rows["daily_follow_ups"].append({**follow, "_id": rid, "application_id": None, "application_oid": None, "customer_id": None, "customer_oid": None, "user_id": None, "status": "FOLLOW UP PENDING", "reeligible_state": "inactive", "working_key": f"standalone:{rid}", "activity_key": f"standalone:{rid}", "import_key": f"standalone:{rid}", "assignment_origin": "employee_transfer", "active_work_transfer_id": str(tid)})
        rows["employee_work_transfers"].append({"_id": tid, "record_oid": rid, "record_id": str(rid), "record_key": f"daily:{rid}", "entity": "daily", "sender_id": team[(i+1)%3][0].require_id(), "recipient_id": eid, "original_employee_id": team[(i+1)%3][0].require_id(), "sender_name": "Synthetic sender", "recipient_name": employee.display_name, "sequence": 1, "batch_id": str(tid), "created_at": created, "customer_name": name, "code": f"TABLE-TRANSFER-{i:05d}", "source_module": "daily_follow_up"})
        rows["employee_work_transfer_states"].append({"_id": tid, "status": "accepted", "daily_oid": rid})
    for collection, documents in rows.items():
        await db[collection].insert_many(documents)
    # Real attendance projection, with one day per employee rather than fake logins.
    for employee, user in team:
        await db.attendance_days.insert_one({"_id": f"{user.require_id()}:{to_ist(now).date().isoformat()}", "date": to_ist(now).date().isoformat(), "user_id": user.require_id()})
    # Reviewed, non-unique index exists ONLY in this disposable fixture.
    await db.daily_follow_ups.create_index("application_id", name="perf_followup_application_string")
    return owner, team


@pytest.mark.skipif(os.environ.get("AFS_TABLE_PERFORMANCE") != "1", reason="Owned database performance matrix is opt-in")
@pytest.mark.parametrize("size", [100, 1000, 5000, pytest.param(10000, marks=pytest.mark.skipif(os.environ.get("AFS_TABLE_10000") != "1", reason="10,000-record testing deferred; set AFS_TABLE_10000=1 to opt in"))])
async def test_table_performance(client, mock_db, owner_headers, monkeypatch, size):
    _owner, team = await seed_matrix(mock_db, size)
    roles = [("owner", None)]
    for i, (_, user) in enumerate(team):
        roles.append((f"employee-{i+1}", user.mobile))
    selected_roles = os.environ.get("AFS_TABLE_ROLES", "").split(",")
    if selected_roles != [""]:
        roles = [row for row in roles if row[0] in selected_roles]
    paths = [("collection", "/leads/document-collection/grouped", {"page_size": 200}), ("transferred", "/leads/employee-transfers", {"active_only": "true", "page_size": 25})]
    paths += [(workflow, "/daily-operations/follow-ups", {"workflow": workflow, "customer_view": "true", "page_size": 200}) for workflow in ["normal", "reeligible", "disburse", "topup", "rejected"]]
    paths += [(area, f"/daily-operations/{area}", {"page_size": 20}) for area in ["progress", "sessions", "issues"]]
    selected_pages = os.environ.get("AFS_TABLE_PAGES", "").split(",")
    if selected_pages != [""]:
        paths = [row for row in paths if row[0] in selected_pages]
    result = {"size": size, "records_per_source": size, "followups_including_transfer_workspaces": size*2, "measurements": []}
    output = Path("frontend/node_modules/.cache/table-performance/matrix")
    output.mkdir(parents=True, exist_ok=True)
    # Baseline uses trusted HEAD source in memory, never a checkout or production connection.
    phase = os.environ.get("AFS_TABLE_PHASE", "after")
    if phase == "before":
        old_daily = baseline_module("backend/app/features/daily_operations/service.py")
        old_collection = baseline_module("backend/app/features/leads/document_collection.py")
        old_views = baseline_module("backend/app/features/daily_operations/views.py")
        old_transfers = baseline_module("backend/app/features/employee_transfers/views.py")
        monkeypatch.setattr(DailyOperationsService, "list_records", old_daily.DailyOperationsService.list_records)
        monkeypatch.setattr(document_collection, "pipeline", old_collection.pipeline)
        monkeypatch.setattr(daily_views, "progress", old_views.progress)
        monkeypatch.setattr(transfer_views, "listing", old_transfers.listing)
    result["phase"] = phase
    for role, mobile in roles:
        # Authenticate when the actor's samples start, not 15+ minutes earlier.
        # Do not extend production token/session lifetimes for a benchmark.
        headers = await _login(client, mobile, "InitialPass1!") if mobile else owner_headers
        for name, path, params in paths:
            for journey, changes in [("first-request", {}), ("repeat-request", {}), ("search", {"employee_name": team[0][0].display_name} if name == "sessions" else {"search": "Synthetic"}), ("filter", {"employee_name": team[0][0].display_name} if name != "collection" else {"application_status": "draft"}), ("pagination", {"page": 2})]:
                started = time.perf_counter()
                timings.active = []
                try:
                    response = await client.get("/api/v1"+path, params={**params, **changes}, headers=headers)
                    commands = timings.active
                finally:
                    timings.active = None
                elapsed = round((time.perf_counter()-started)*1000, 2)
                assert response.status_code == 200, (role, name, response.text)
                data = response.json()["data"]
                ids = [str(row.get("id")) for row in data["items"]]
                assert len(ids) == len(set(ids)), (role, name, journey)
                if role != "owner":
                    employee = team[int(role.rsplit("-", 1)[1])-1][0].require_id()
                    for item in data["items"]:
                        scoped = item.get("primary") if name == "collection" else item
                        if name == "transferred":
                            assert scoped["recipient_id"] == employee
                        elif scoped and scoped.get("assigned_to"):
                            assert scoped["assigned_to"] == employee
                entry = {"role": role, "page": name, "journey": journey, "ms": elapsed, "db_read_command_ms": round(sum(us for _, us in commands)/1000, 2), "db_read_commands": len(commands), "total": data["total"], "rows": len(ids), "bytes": len(response.content), "ids": ids, "within_3s": elapsed <= 3000}
                result["measurements"].append(entry)
                (output/f"{phase}-{size}{os.environ.get('AFS_TABLE_SUFFIX', '')}.json").write_text(json.dumps(result, indent=2, default=str))
    for name, _, _ in paths:
        first = [r for r in result["measurements"] if r["page"] == name and r["journey"] == "first-request"]
        if len(roles) == 4:
            assert first[0]["total"] == sum(r["total"] for r in first[1:]), (name, first)
    if os.environ.get("AFS_TABLE_BROWSER") == "1":
        from table_browser_support import measure_browser
        result["browser"] = await measure_browser(client, size, team)
        (output/f"{phase}-{size}.json").write_text(json.dumps(result, indent=2, default=str))


@pytest.mark.skipif(os.environ.get("AFS_TABLE_BROWSER") != "1", reason="Real browser matrix is opt-in")
@pytest.mark.parametrize("size", [100, 1000, 5000, pytest.param(10000, marks=pytest.mark.skipif(os.environ.get("AFS_TABLE_10000") != "1", reason="10,000-record testing deferred; set AFS_TABLE_10000=1 to opt in"))])
async def test_table_browser(client, mock_db, owner_headers, size):
    from table_browser_support import measure_browser

    _owner, team = await seed_matrix(mock_db, size)
    assert owner_headers
    await measure_browser(client, size, team)
