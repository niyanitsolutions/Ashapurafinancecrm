"""End-to-end local read latency/query evidence; baseline is optional and read-only."""

import importlib.util
import json
import os
import subprocess
import sys
import time
from datetime import timedelta
from pathlib import Path

from app.features.auth.models import User
from app.features.customer.models import Application, Customer
from app.features.daily_operations.schemas import FollowUpInput
from app.features.daily_operations.service import stored_values
from app.features.leads.models import Lead
from app.features.workflow_engine.models import ApplicationWorkflow, LoanCaseDetails
from app.security.password import hash_password
from app.utils.datetime import utc_now
from bson import ObjectId
from test_customer import _seed_product_and_form, _seed_workflow_definitions
from test_dashboard import _seed_widget
from test_partner_daily_commission_workflow import mock_db as mongo_fixture
from test_partner_daily_commission_workflow import partner_replica_db as replica_fixture
from test_unified_operations import seed_team
from test_workflow import _login

mock_db = mongo_fixture
partner_replica_db = replica_fixture


def baseline_module(path):
    name = "_performance_baseline_" + path.replace("/", "_").replace(".", "_")
    spec = importlib.util.spec_from_loader(name, loader=None)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    source = subprocess.check_output(["git", "show", "HEAD:" + path])
    exec(compile(source, path, "exec"), module.__dict__)  # noqa: S102 - trusted local HEAD, opt-in baseline only
    return module


async def test_read_endpoints_match_baseline_and_measure(client, mock_db, owner_headers, monkeypatch):
    db = mock_db
    _, team = await seed_team(db)
    eid = team[0][0].require_id()
    employee_headers = await _login(client, team[0][1].mobile, "InitialPass1!")
    product = await _seed_product_and_form(db)
    form = await db.application_form_definitions.find_one({"product_id": product["product_id"]})
    insurance = await _seed_product_and_form(db, category="insurance")
    insurance_form = await db.application_form_definitions.find_one({"product_id": insurance["product_id"]})
    await _seed_workflow_definitions(db)
    for key in ["total_leads", "customers_summary", "applications_summary", "monthly_revenue", "revenue_trend_chart"]:
        await _seed_widget(db, key=key)
    users, customers, applications, cases, leads, follows, refs = [], [], [], [], [], [], []
    for index in range(80):
        uid, cid = ObjectId(), ObjectId()
        name, mobile = f"Performance Customer {index}", f"970060{index:04d}"
        users.append({"_id": uid, **User(mobile=mobile, role="customer", password_hash=hash_password("CustomerPass1!") if index == 0 else None).model_dump(by_alias=True, exclude={"id"})})
        customer = Customer(customer_code=f"PERF-CUS-{index}", user_id=str(uid), full_name=name, mobile=mobile, primary_employee_id=eid)
        customers.append({"_id": cid, **customer.model_dump(by_alias=True, exclude={"id"})})
        lead = Lead(lead_code=f"PERF-LEAD-{index}", full_name=name, mobile=mobile, product_category="loan", product_id=product["product_id"], source_id=str(ObjectId()), assigned_to=eid, customer_id=str(cid), user_id=str(uid), stage="fresh")
        leads.append({"_id": ObjectId(), **lead.model_dump(by_alias=True, exclude={"id"})})
        for number in range(3):
            aid = ObjectId()
            category = "insurance" if number == 2 else "loan"
            selected_product, selected_form = (insurance, insurance_form) if category == "insurance" else (product, form)
            app = Application(application_code=f"PERF-APP-{index}-{number}", user_id=str(uid), customer_id=str(cid), product_category=category, product_id=selected_product["product_id"], form_definition_id=str(selected_form["_id"]), assigned_to=eid, status="draft" if number == 1 else "submitted", created_at=utc_now() + timedelta(seconds=index * 3 + number))
            applications.append({"_id": aid, **app.model_dump(by_alias=True, exclude={"id"})})
            if number != 1:
                case = ApplicationWorkflow(case_code=f"PERF-CASE-{index}-{number}", case_type=category, product_category=category, application_id=str(aid), customer_id=str(cid), product_id=selected_product["product_id"], assigned_to=eid, current_status="fresh_lead" if number == 2 else "new_customer", moved_to_loan_management_at=utc_now() if number == 0 else None, created_at=utc_now() + timedelta(seconds=index * 3 + number))
                if number == 0 and index % 4 == 0:
                    case.current_status = "disbursed"
                    case.loan_details = LoanCaseDetails(disbursed_at=utc_now(), disbursed_amount=40000, offered_amount=50000)
                cases.append({"_id": ObjectId(), **case.model_dump(by_alias=True, exclude={"id"})})
            else:
                if len(refs) < 20:
                    refs.append({"entity": "application", "record_id": str(aid)})
            payload = FollowUpInput(date="2026-12-18", remarks_date="2026-12-18", customer_name=name, customer_number=mobile, assigned_to=eid, status="FOLLOW-UP PENDING", remarks="Synthetic preserved history")
            follows.append({"_id": ObjectId(), **stored_values(payload), "is_deleted": False, "version": 1, "created_at": utc_now(), "updated_at": utc_now(), "import_key": f"perf-import:{aid}", "activity_key": f"perf-activity:{aid}", "working_key": f"application:{aid}", "application_id": str(aid), "application_oid": aid, "customer_id": str(cid), "customer_oid": cid, "user_id": str(uid), "history": []})
    for name, rows in [("users", users), ("customers", customers), ("applications", applications), ("application_workflows", cases), ("leads", leads), ("daily_follow_ups", follows)]:
        await db[name].insert_many(rows)
    customer_headers = await _login(client, "9700600000", "CustomerPass1!")
    requests = [("GET", path, owner_headers, None) for path in ["/dashboard", "/dashboard/operations", "/leads/counts", "/leads/document-collection/grouped?page_size=20", "/loan-cases/counts", "/loan-cases?page_size=20&sort_by=created_at&sort_dir=desc", "/insurance-cases?page_size=20&sort_by=created_at&sort_dir=desc", "/daily-operations/follow-ups?customer_view=true&page_size=20"]]
    requests += [("POST", "/leads/employee-transfers/eligibility", employee_headers, {"records": refs})]
    requests += [("GET", path, employee_headers, None) for path in ["/leads/counts", "/loan-cases?page_size=20&sort_by=created_at&sort_dir=desc", "/daily-operations/follow-ups?customer_view=true&page_size=20"]]
    requests += [("GET", "/customers/me/dashboard", customer_headers, None)]
    measurements, expected = [], []
    query_count = 0
    collection_type = type(db.applications)
    for method_name in ["find", "find_one", "aggregate", "count_documents", "distinct"]:
        original = getattr(collection_type, method_name)

        def counted(collection, *args, _original=original, **kwargs):
            nonlocal query_count
            query_count += 1
            return _original(collection, *args, **kwargs)

        monkeypatch.setattr(collection_type, method_name, counted)

    async def measure(label):
        nonlocal query_count
        rows, bodies = [], []
        for method, path, headers, body in requests:
            query_count = 0
            start = time.perf_counter()
            response = await client.request(method, "/api/v1" + path, headers=headers, json=body)
            elapsed = (time.perf_counter() - start) * 1000
            assert response.status_code == 200, (path, response.text)
            data = response.json()["data"]
            bodies.append(data)
            rows.append({"phase": label, "method": method, "path": path, "role": "employee" if headers is employee_headers else "customer" if headers is customer_headers else "owner", "ms": round(elapsed, 2), "read_calls": query_count, "response_bytes": len(response.content)})
        return rows, bodies

    if os.environ.get("AFS_PERFORMANCE_BASELINE") == "1":
        targets = [
            ("app.features.customer.ownership", "CustomerOwnership", ["employee_scope", "pending_user_ids"]),
            ("app.features.customer.ownership", "CustomerOwnedRead", ["find_many", "_ownership_scope"]),
            ("app.features.customer.service", "CustomerService", ["_resolve_primary_application"]),
            ("app.features.customer.repository", "ApplicationRepository", ["search_and_filter"]),
            ("app.features.customer.repository", "CustomerRepository", ["search_and_filter"]),
            ("app.features.workflow_engine.repository", "ApplicationWorkflowRepository", ["search_and_filter"]),
            ("app.features.leads.repository", "LeadRepository", ["search_and_filter", "_find_with_follow_up_priority"]),
            ("app.features.leads.service", "LeadService", ["get_tab_counts"]),
            ("app.features.loan_management.service", "LoanCaseService", ["_sync_new_cases", "get_counts", "resolve_names"]),
            ("app.features.insurance_management.service", "InsuranceCaseService", ["_sync_new_cases", "get_counts", "resolve_names"]),
            ("app.features.employee_transfers.service", "Transfers", ["eligibility"]),
            ("app.features.daily_operations.service", "DailyOperationsService", ["list_records"]),
        ]
        with monkeypatch.context() as patch:
            for module_name, class_name, methods in targets:
                current = __import__(module_name, fromlist=[class_name])
                old = baseline_module("backend/" + module_name.replace(".", "/") + ".py")
                for method in methods:
                    patch.setattr(getattr(current, class_name), method, getattr(getattr(old, class_name), method))
            identity = __import__("app.features.daily_operations.identity", fromlist=["resolve_rows"])
            old_identity = baseline_module("backend/app/features/daily_operations/identity.py")
            patch.setattr(identity, "resolve_rows", old_identity.resolve_rows)
            old_collection = baseline_module("backend/app/features/leads/document_collection.py")
            patched_grouped = 0
            for route in client._transport.app.routes:
                candidates = route.effective_route_contexts() if hasattr(route, "effective_route_contexts") else [route]
                for candidate in candidates:
                    if getattr(candidate, "path", None) == "/api/v1/leads/document-collection/grouped":
                        patch.setattr(candidate.dependant, "call", old_collection.grouped)
                        patched_grouped += 1
            assert patched_grouped == 1
            providers = __import__("app.features.dashboard.widget_providers", fromlist=["compute_widget_data"])
            old_providers = baseline_module("backend/app/features/dashboard/widget_providers.py")
            patch.setattr(providers, "_filtered_disbursed_amount", old_providers._filtered_disbursed_amount)
            patch.setattr(providers, "_filtered_revenue_trend", old_providers._filtered_revenue_trend)
            # Original single-model enrichment is the baseline list path.
            measurements, expected = await measure("before")
    after, actual = await measure("after")
    measurements += after
    directory = Path("frontend/node_modules/.cache/performance-stabilization")
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "endpoints.json").write_text(json.dumps({"customers": 80, "applications": 240, "cases": 160, "followups": 240, "measurements": measurements, "baseline_parity": actual == expected if expected else None}, indent=2))
    if expected:
        if actual != expected:
            (directory / "parity-difference.json").write_text(json.dumps({"before": expected, "after": actual}, indent=2))
        assert actual == expected
