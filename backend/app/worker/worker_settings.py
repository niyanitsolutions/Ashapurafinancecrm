"""Arq worker entrypoint. Run with: arq app.worker.worker_settings.WorkerSettings

Module 6D (Reminder & Notification Engine) is the first to register real jobs, all
scheduled via `cron_jobs` rather than enqueued ad hoc — none of them hardcode timing;
each reads its behavior from the `reminder_rules` collection (an Owner-editable
catalog) or (for `poll_audit_events`) from a fixed, small set of audit-log event types
named explicitly in the brief. See `app/worker/tasks/reminders.py`.
"""

from typing import Any, ClassVar

from arq.connections import RedisSettings
from arq.cron import cron

from app.config.settings import get_settings
from app.logging_config import configure_logging
from app.worker.tasks.bin_cleanup import purge_expired_bin_entries
from app.worker.tasks.communication import (
    poll_business_events,
    process_bulk_message_jobs,
    process_pending_queue,
    process_retry_queue,
)
from app.worker.tasks.daily_operations import check_daily_operations_notifications
from app.worker.tasks.employee_hr import retry_employee_hr_notifications
from app.worker.tasks.lead_capture import retry_capture_failures
from app.worker.tasks.meta_token_refresh import refresh_meta_tokens
from app.worker.tasks.partner_retention import purge_expired_partner_kyc
from app.worker.tasks.partner_notifications import deliver_partner_agreement_notifications
from app.worker.tasks.referral_partner import check_insurance_commission_triggers
from app.worker.tasks.reminders import (
    auto_transition_re_eligible_cases,
    check_re_eligible_cases,
    check_task_reminders,
    poll_audit_events,
)
from app.worker.tasks.voice_assistant import (
    process_voice_campaign_previews,
    reconcile_mock_voice_calls,
    reconcile_voice_recordings,
    review_voice_callbacks,
    verify_local_voice_speech,
)


async def _startup(_ctx: dict[str, Any]) -> None:
    configure_logging(process="worker")


async def _shutdown(_ctx: dict[str, Any]) -> None:
    pass


def _redis_settings() -> RedisSettings:
    return RedisSettings.from_dsn(get_settings().redis_url)


class WorkerSettings:
    functions: ClassVar[list[Any]] = []
    # TIMEZONE NOTE (see docs/TIMEZONE.md): arq's `cron(hour=..., minute=...)` matches
    # against the worker *process's own OS wall-clock* (stdlib `datetime.now()`, no tz
    # parameter) — arq has no tz-aware cron primitive, so this app cannot make these
    # trigger times IST-aware without deeper surgery (e.g. wrapping every job in its own
    # IST-based self-gating). This is a disclosed, low-risk limitation, not an oversight:
    # `check_re_eligible_cases`/`refresh_meta_tokens` are
    # internal daily maintenance batches with no user-facing "must fire at exactly 2am
    # IST" promise, and their own business decisions never do a calendar-day-boundary
    # comparison: `check_re_eligible_cases` compares `now < notify_at` (an absolute
    # instant, duration-based — see `worker/tasks/reminders.py`), and
    # `refresh_meta_tokens` re-scans by status, not by date, each run (see
    # `worker/tasks/meta_token_refresh.py`). Partner commissions now commit with
    # confirmed disbursements; their legacy scanning cron is retired. The hours below
    # assume the deployed worker process's OS clock is UTC (this app's documented
    # default, see docs/TIMEZONE.md) — recorded in docs/KNOWN_LIMITATIONS.md.
    # `check_task_reminders`/`poll_audit_events`/the communication queue jobs poll every
    # 1-15 minutes specifically so their own trigger-hour precision never matters; what
    # they decide is "due" is instant-based for the same reason.
    cron_jobs: ClassVar[list[Any]] = [
        cron(deliver_partner_agreement_notifications, minute=set(range(60))),
        cron(purge_expired_partner_kyc, hour={1}, minute={45}),
        cron(retry_employee_hr_notifications, minute=set(range(60)), unique=True),
        cron(check_daily_operations_notifications, minute=set(range(60)), run_at_startup=True),  # type: ignore[arg-type]
        cron(review_voice_callbacks, second={10, 40}, run_at_startup=True),
        cron(verify_local_voice_speech, second={5, 20, 35, 50}, run_at_startup=True),
        cron(reconcile_mock_voice_calls, second=set(range(0, 60, 5)), run_at_startup=True),
        cron(reconcile_voice_recordings, minute=set(range(0, 60, 5)), run_at_startup=True),
        cron(process_voice_campaign_previews, second={0, 15, 30, 45}, run_at_startup=True),
        # arq's own WorkerCoroutine Protocol doesn't structurally match a plain typed
        # async def under mypy --strict (a known friction point between arq's stubs and
        # strict mode) even though these run correctly at runtime — the signatures match
        # arq's actual calling convention (ctx, *args, **kwargs).
        cron(poll_audit_events, minute=set(range(0, 60, 5)), run_at_startup=True),  # type: ignore[arg-type]  # every 5 minutes
        cron(check_task_reminders, minute=set(range(0, 60, 15)), run_at_startup=True),  # type: ignore[arg-type]  # every 15 minutes
        cron(purge_expired_bin_entries, hour={1}, minute={30}),  # type: ignore[arg-type]  # once daily; instant-based, timezone-safe
        cron(check_re_eligible_cases, hour={2}, minute={0}),  # type: ignore[arg-type]  # once daily, assumes server clock = UTC
        # Per-case due instants need prompt processing and catch-up after downtime.
        cron(auto_transition_re_eligible_cases, minute=set(range(60)), run_at_startup=True),  # type: ignore[arg-type]
        # Partner loan commissions commit with confirmed disbursements. Do not
        # scan old loan statuses; retain automatic insurance issuance processing.
        cron(check_insurance_commission_triggers, hour={3}, minute={0}),
        cron(refresh_meta_tokens, hour={4}, minute={0}),  # type: ignore[arg-type]  # once daily, assumes server clock = UTC
        cron(retry_capture_failures, minute=set(range(0, 60, 15)), run_at_startup=True),  # type: ignore[arg-type]  # every 15 minutes
        cron(poll_business_events, minute=set(range(0, 60, 2)), run_at_startup=True),  # type: ignore[arg-type]  # every 2 minutes
        cron(process_pending_queue, minute=set(range(0, 60, 1)), run_at_startup=True),  # type: ignore[arg-type]  # every minute
        cron(process_retry_queue, minute=set(range(0, 60, 5)), run_at_startup=True),  # type: ignore[arg-type]  # every 5 minutes
        cron(process_bulk_message_jobs, minute=set(range(0, 60, 1)), run_at_startup=True),  # type: ignore[arg-type]  # every minute
    ]
    on_startup = _startup
    on_shutdown = _shutdown
    redis_settings = _redis_settings()
