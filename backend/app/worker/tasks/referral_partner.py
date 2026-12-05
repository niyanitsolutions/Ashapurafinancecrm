"""Scheduled insurance commissions and an unscheduled legacy loan reconciliation helper.

Never invoke the legacy combined helper against live historical data without separate Owner authorization
and reconciliation. New confirmed disbursements use the atomic event ledger in
LoanCaseService; merely reaching a status is no longer an automatic trigger.

`check_commission_triggers` reads Module 6C's `application_workflows` read-only — the
same "scan an existing, already-written collection" idiom as 6D's `check_re_eligible_
cases` (no live hook into a frozen module). It re-scans every case currently sitting in
a terminal "success" status each run rather than tracking a checkpoint — safe because
`CommissionEntryRepository.find_existing_for_case` (backed by a unique index on
`case_id`) makes entry creation idempotent, the same trade-off `check_re_eligible_cases`
already makes for its own daily rejected-case scan.
"""

from typing import Any

from pymongo.errors import DuplicateKeyError

from app.config.database import get_database
from app.features.referral_partner_management.service import ReferralPartnerManagementService
from app.features.workflow_engine.constants import CaseType, InsuranceStatus, LoanStatus
from app.features.workflow_engine.repository import ApplicationWorkflowRepository


async def check_commission_triggers(_ctx: dict[Any, Any], *_args: Any, **_kwargs: Any) -> Any:
    db = get_database()
    workflows = ApplicationWorkflowRepository(db)
    service = ReferralPartnerManagementService(db)  # no OTP/invite path is exercised by this job, so no Redis client is needed

    for case_type, status in ((CaseType.LOAN, LoanStatus.DISBURSED), (CaseType.INSURANCE, InsuranceStatus.POLICY_ISSUED)):
        cases, _total = await workflows.search_and_filter(
            case_type=case_type, search=None, customer_id=None, assigned_to=None, unassigned_only=False,
            status=status, skip=0, limit=1000, sort=None,
        )
        for case in cases:
            await service.create_commission_entry_if_applicable(case)


async def check_insurance_commission_triggers(_ctx: dict[Any, Any]) -> None:
    """Keep the existing issued-policy rules automatic without scanning old loans.

    Policy issuance remains unchanged. The next scheduled pass calculates the
    eligible referral commission using the existing service and unique case ledger.
    """
    db = get_database()
    cases, _total = await ApplicationWorkflowRepository(db).search_and_filter(
        case_type=CaseType.INSURANCE, search=None, customer_id=None, assigned_to=None,
        unassigned_only=False, status=InsuranceStatus.POLICY_ISSUED,
        skip=0, limit=1000, sort=None,
    )
    service = ReferralPartnerManagementService(db)
    for case in cases:
        try:
            await service.create_commission_entry_if_applicable(case)
        except DuplicateKeyError:
            # Another worker may have committed after the service's precheck.
            # Suppress only a race whose unique case ledger now exists.
            if await db.commission_entries.find_one({"case_id": case.require_id()}) is None:
                raise
