"""Read-only batched equivalent of ownership.inspect; no assignment writes.

Each resolution works on at most 100 requested identities. Related cursors are
closed between batches. Only narrow ownership fields are read, never credentials.
"""

from collections import defaultdict

from bson import ObjectId

from app.shared.bounded_reads import batches, selected

CUSTOMER_FIELDS = {"user_id": 1, "primary_employee_id": 1, "converted_from_lead_id": 1}
USER_FIELDS = {"role": 1, "registration_primary_employee_id": 1}
APP_FIELDS = {"customer_id": 1, "user_id": 1, "assigned_to": 1, "lead_id": 1}


def object_ids(values):
    return [ObjectId(value) for value in set(values) if ObjectId.is_valid(value)]


class OwnershipReadBatch:
    def __init__(self, db):
        self.db = db
        self.customers = {}
        self.profiles = defaultdict(list)
        self.users = {}
        self.owners = {}
        self.conflicts = set()

    async def load(self, rows):
        cids = {row.get("customer_id") for row in rows if row.get("customer_id")}
        uids = {row.get("user_id") for row in rows if not row.get("customer_id") and row.get("user_id")}
        if not cids and not uids:
            return self
        # Each input page is bounded by callers; scope scans call in chunks too.
        customers = await selected(self.db.customers, {"is_deleted": False, "$or": [{"_id": {"$in": object_ids(cids)}}, {"user_id": {"$in": list(uids)}}]}, CUSTOMER_FIELDS)
        for customer in customers:
            cid = str(customer["_id"])
            self.customers[cid] = customer
            self.profiles[customer.get("user_id")].append(cid)
        all_users = uids | {row.get("user_id") for row in customers}
        self.users = {str(row["_id"]): row for row in await selected(self.db.users, {"_id": {"$in": object_ids(all_users)}, "is_deleted": False}, USER_FIELDS)}
        subjects = [("customer", cid) for cid in self.customers]
        subjects += [("registered_user", uid) for uid in uids if uid not in self.profiles and self.users.get(uid, {}).get("role") == "customer"]
        for offset in range(0, len(subjects), 100):
            await self._resolve(subjects[offset:offset + 100])
        return self

    async def _resolve(self, subjects):
        cid_keys = {sid: (kind, sid) for kind, sid in subjects if kind == "customer"}
        uid_keys = {}
        owners = defaultdict(set)
        fixed = {}
        linked_leads = defaultdict(set)
        for key in subjects:
            kind, sid = key
            customer = self.customers[sid] if kind == "customer" else None
            uid = customer["user_id"] if customer else sid
            uid_keys[uid] = key
            primary = (customer or {}).get("primary_employee_id") or self.users.get(uid, {}).get("registration_primary_employee_id")
            if primary:
                fixed[key] = primary
            if customer and customer.get("converted_from_lead_id"):
                linked_leads[customer["converted_from_lead_id"]].add(key)
        scope = {"is_deleted": False, "$or": [{"customer_id": {"$in": list(cid_keys)}}, {"customer_id": None, "user_id": {"$in": list(uid_keys)}}]}
        app_keys = {}
        async for rows in batches(self.db.applications, scope, APP_FIELDS):
            for app in rows:
                key = cid_keys.get(app.get("customer_id")) if app.get("customer_id") else uid_keys.get(app.get("user_id"))
                if not key:
                    continue
                if key[0] == "customer" and app.get("customer_id") and app.get("user_id") not in {None, self.customers[key[1]]["user_id"]}:
                    self.conflicts.add(key)
                if key in fixed:
                    continue
                app_keys[str(app["_id"])] = key
                if app.get("assigned_to"):
                    owners[key].add(app["assigned_to"])
                if app.get("lead_id"):
                    linked_leads[app["lead_id"]].add(key)
        if len(fixed) == len(subjects):
            self.owners.update(fixed)
            return
        # Direct Customer leads plus exact application/converted lead references.
        lead_scope = {"is_deleted": False, "$or": [{"customer_id": {"$in": list(cid_keys)}}, {"_id": {"$in": object_ids(linked_leads)}}, {"customer_id": None, "user_id": {"$in": [sid for kind, sid in subjects if kind == 'registered_user']}}]}
        async for rows in batches(self.db.leads, lead_scope, APP_FIELDS):
            for lead in rows:
                keys = set(linked_leads.get(str(lead["_id"]), set()))
                direct = cid_keys.get(lead.get("customer_id")) if lead.get("customer_id") else uid_keys.get(lead.get("user_id"))
                if direct:
                    keys.add(direct)
                for key in keys:
                    if key not in fixed and lead.get("assigned_to"):
                        owners[key].add(lead["assigned_to"])
        app_ids = list(app_keys)
        for offset in range(0, len(app_ids), 100):
            async for rows in batches(self.db.application_workflows, {"is_deleted": False, "case_type": "loan", "application_id": {"$in": app_ids[offset:offset + 100]}}, {"application_id": 1, "assigned_to": 1}):
                for case in rows:
                    key = app_keys[case["application_id"]]
                    # Pending registration.inspect historically uses apps/leads only.
                    if key[0] == "customer" and case.get("assigned_to"):
                        owners[key].add(case["assigned_to"])
        for key in subjects:
            if len(owners[key]) > 1 and key not in fixed:
                self.conflicts.add(key)
            self.owners[key] = fixed.get(key) or next(iter(owners[key]), None)

    def project(self, row):
        if not row:
            return row
        cid = row.get("customer_id")
        uid = row.get("user_id")
        if cid:
            key = ("customer", cid)
            customer = self.customers.get(cid)
            invalid = not customer or uid and uid != customer.get("user_id")
        else:
            profiles = self.profiles.get(uid, [])
            if len(profiles) > 1:
                return {**row, "assigned_to": None, "assignment_review_required": True}
            if profiles:
                cid = profiles[0]
                key = ("customer", cid)
            elif self.users.get(uid, {}).get("role") == "customer":
                key = ("registered_user", uid)
            else:
                return {**row, "assignment_review_required": bool(row.get("application_code"))}
            invalid = False
        if invalid or key in self.conflicts:
            return {**row, "assigned_to": None, "assignment_review_required": True}
        transferred = row.get("active_work_transfer_id") and row.get("assignment_origin") == "employee_transfer"
        return {**row, **({"customer_id": cid} if cid else {}), "assigned_to": row.get("assigned_to") if transferred else self.owners.get(key), "assignment_subject_kind": key[0], "assignment_subject_id": key[1], "assignment_review_required": False}
