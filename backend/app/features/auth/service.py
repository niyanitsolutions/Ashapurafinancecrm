"""Authentication business logic. Router stays thin (HTTP concerns only); every rule
described in docs/AUTHENTICATION.md lives here.
"""

import hashlib
import json
import logging
import secrets
from dataclasses import dataclass
from typing import Any

from motor.motor_asyncio import AsyncIOMotorDatabase
from redis.asyncio import Redis

from app.config.security import get_security_policy
from app.config.settings import get_settings
from app.core.exceptions import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    UnauthorizedError,
    ValidationError,
)
from app.features.auth import lockout_service, otp_service
from app.features.auth.constants import (
    INVITABLE_ROLES,
    INVITER_ROLES_BY_INVITEE_ROLE,
    AuditEvent,
    LoginMethod,
    OtpPurpose,
)
from app.features.auth.exceptions import (
    AccountLockedError,
    AlreadyRegisteredError,
    GeoFenceLoginDeniedError,
    InvalidCredentialsError,
    InvalidRefreshTokenError,
    InvalidRoleForSignupError,
    InvalidTicketError,
)
from app.features.auth.models import (
    ACCOUNT_STATUS_ACTIVE,
    ACCOUNT_STATUS_PENDING_PASSWORD,
    SESSION_STATUS_ACTIVE,
    SESSION_STATUS_LOGGED_OUT,
    SESSION_STATUS_ROTATED,
    Session,
    User,
)
from app.features.auth.repository import SessionRepository, UserRepository
from app.features.auth.schemas import LoginResponse, ProfileResponse, TokenPairResponse
from app.features.communication.adapters import send_sms
from app.features.employee.repository import EmployeeRepository
from app.features.geo_fencing.constants import GeoActivity
from app.features.geo_fencing.enforcement import enforce_geo_fence
from app.features.integrations.constants import IntegrationType
from app.features.owner.repository import OwnerProfileRepository
from app.security.encryption import decrypt, encrypt
from app.security.hashing import hash_value
from app.security.jwt import (
    TokenError,
    TokenType,
    create_access_token,
    create_otp_verified_token,
    create_refresh_token,
    decode_token,
)
from app.security.password import hash_password, verify_password
from app.services.geoip.client import GeoLocation, NotConfiguredGeoIpClient
from app.shared.audit_log import write_audit_log
from app.utils.datetime import utc_now
from app.utils.helpers import to_object_id
from app.utils.user_agent import parse_user_agent


@dataclass(frozen=True)
class RequestContext:
    ip_address: str | None
    user_agent: str | None
    login_request_key: str | None = None


_USED_TICKET_KEY_PREFIX = "used_otp_ticket"

logger = logging.getLogger(__name__)


class AuthService:
    def __init__(self, db: AsyncIOMotorDatabase[Any], redis: Redis) -> None:
        self._db = db
        self._redis = redis
        self._users = UserRepository(db)
        self._sessions = SessionRepository(db)
        self._owner_profiles = OwnerProfileRepository(db)
        self._employees = EmployeeRepository(db)

    # ---------------------------------------------------------------- signup / OTP

    async def send_otp(self, *, mobile: str, role: str, inviter: User) -> str | None:
        """Issues a signup OTP for a Customer or Referral Partner. There is no public
        entry point for this — the caller must already be an authenticated Owner/Employee
        (see docs/decisions/DECISIONS.md #011); `inviter` is that authenticated user, not
        the person being invited.
        """
        if role not in INVITABLE_ROLES:
            raise InvalidRoleForSignupError(f"Signup is not available for role '{role}'.")
        if inviter.role not in INVITER_ROLES_BY_INVITEE_ROLE[role]:
            raise ForbiddenError(f"Your role ('{inviter.role}') cannot invite a '{role}' account.")

        existing = await self._users.find_by_mobile(mobile)
        if existing is not None:
            if existing.status == ACCOUNT_STATUS_ACTIVE:
                raise AlreadyRegisteredError("This mobile number is already registered. Please log in.")
            if existing.role != role:
                raise AlreadyRegisteredError("This mobile number is already registered under a different role.")
            # existing pending_password invite — resend is fine, falls through
        else:
            await self._users.insert(
                User(mobile=mobile, role=role, status=ACCOUNT_STATUS_PENDING_PASSWORD, created_by=inviter.require_id())
            )

        otp = await otp_service.issue_otp(self._redis, mobile=mobile, purpose=OtpPurpose.SIGNUP)
        await self._deliver_otp(mobile, otp)
        await write_audit_log(
            self._db,
            event_type=AuditEvent.OTP_SENT,
            mobile=mobile,
            user_id=inviter.require_id(),
            metadata={"purpose": OtpPurpose.SIGNUP, "invited_role": role},
        )
        return otp if self._dev_otp_echo_enabled() else None

    async def forgot_password(self, *, mobile: str) -> str | None:
        user = await self._users.find_by_mobile(mobile)
        from app.features.auth.pin_service import policy
        if user and user.role == "customer" and (user.pin_hash or await policy(self._db) == "pin_only"):
            return None  # PIN recovery uses purpose-bound database challenges.
        if user is None or user.status != ACCOUNT_STATUS_ACTIVE:
            # Deliberately silent — don't reveal account existence.
            return None

        otp = await otp_service.issue_otp(self._redis, mobile=mobile, purpose=OtpPurpose.FORGOT_PASSWORD)
        await self._deliver_otp(mobile, otp)
        await write_audit_log(
            self._db, event_type=AuditEvent.OTP_SENT, mobile=mobile, metadata={"purpose": OtpPurpose.FORGOT_PASSWORD}
        )
        return otp if self._dev_otp_echo_enabled() else None

    async def verify_otp(self, *, mobile: str, otp: str, purpose: str) -> tuple[str, bool]:
        try:
            await otp_service.verify_stored_otp(self._redis, mobile=mobile, purpose=purpose, otp=otp)
        except otp_service.OtpNotFoundError:
            # On FORGOT_PASSWORD, "no OTP was ever stored" only happens for a mobile
            # `forgot_password` silently declined to send one to (no account, or account
            # not active — see forgot_password above). Letting that raise a distinct
            # otp_not_found here, instead of the otp_mismatch a real account's wrong
            # code gets, would tell an attacker which mobile numbers have accounts.
            # Re-raised as the same error a genuine wrong code produces.
            if purpose == OtpPurpose.FORGOT_PASSWORD:
                raise otp_service.OtpMismatchError("Incorrect OTP.") from None
            raise

        user = await self._users.find_by_mobile(mobile)
        is_new_user = (
            purpose == OtpPurpose.SIGNUP and user is not None and user.status == ACCOUNT_STATUS_PENDING_PASSWORD
        )

        if user is not None and not user.is_mobile_verified:
            await self._users.update(user.require_id(), {"is_mobile_verified": True})

        await write_audit_log(self._db, event_type=AuditEvent.OTP_VERIFIED, mobile=mobile, metadata={"purpose": purpose})

        ticket = create_otp_verified_token(mobile, claims={"purpose": purpose, "jti": secrets.token_urlsafe(16)})
        return ticket, is_new_user

    # ---------------------------------------------------------------- password set/reset/change

    async def consume_otp_verified_ticket(self, otp_verified_token: str, *, expected_purposes: tuple[str, ...]) -> str:
        """Decodes an OTP-verified ticket (see `verify_otp`) and marks it single-use via
        Redis, raising `InvalidTicketError` if it's invalid, expired, already spent, or
        was issued for a purpose this caller doesn't accept. `reset_password` (the one
        caller) accepts both SIGNUP and FORGOT_PASSWORD tickets — the frontend and every
        OTP-invite flow route both "complete my first-time signup" and "I forgot my
        password" through this same endpoint (see docs/AUTHENTICATION.md). This is safe:
        a SIGNUP-purpose ticket can only ever exist for a mobile whose account is NOT yet
        active — `send_otp` refuses to issue a signup OTP to an already-active account
        (`AlreadyRegisteredError`), and `verify_otp` checks the presented OTP against the
        Redis key it was actually issued under (`purpose` included), so a purpose can
        never be laundered from one flow into the other at verify time. A SIGNUP ticket
        therefore can never be used to overwrite an existing active account's password.
        Extracted out of `reset_password` so the replay-protection logic has one place to
        live if another caller ever needs the same "prove this OTP was verified" check.
        Returns the verified mobile number."""
        try:
            payload = decode_token(otp_verified_token, TokenType.OTP_VERIFIED)
        except TokenError as exc:
            raise InvalidTicketError("This link/ticket is invalid or has expired.") from exc

        if payload.get("purpose") not in expected_purposes:
            raise InvalidTicketError("This link/ticket is invalid or has expired.")

        jti = payload.get("jti")
        used_key = f"{_USED_TICKET_KEY_PREFIX}:{jti}"
        first_use = await self._redis.set(used_key, 1, nx=True, ex=60 * 60)
        if not first_use:
            raise InvalidTicketError("This link/ticket has already been used.")

        return payload["sub"]

    async def activate_user_with_password(self, *, mobile: str, new_password: str) -> User:
        """Sets a password and marks the account active + mobile-verified — the shared
        "OTP already proven, now finish setting the account up" step behind both
        `reset_password` below and `CustomerService.complete_direct_registration`
        (production Customer self-registration), so this logic exists in one place."""
        user = await self._users.find_by_mobile(mobile)
        if user is None:
            raise InvalidTicketError("Account no longer exists.")

        if user.role == "customer" and user.pin_hash:
            raise ForbiddenError("This account uses a PIN. Use Forgot PIN to recover access.")
        # Permanent customer closure cannot be undone by an earlier OTP ticket.
        # The predicate and activation write are atomic, including closure races.
        result = await self._users.collection.update_one(
            {"_id": to_object_id(user.require_id()), "is_deleted": False, "account_deleted_at": None},
            {"$set": {"password_hash": hash_password(new_password), "status": ACCOUNT_STATUS_ACTIVE,
                      "is_mobile_verified": True, "updated_at": utc_now(), "updated_by": None},
             "$inc": {"version": 1}},
        )
        if not result.matched_count:
            raise InvalidTicketError("Account is no longer available.")
        # A password reset must invalidate every session/refresh token issued under the
        # OLD password — otherwise anyone holding a stolen refresh token (the whole
        # reason a user might reset their password) simply keeps their access. No-op for
        # a brand-new account (no prior sessions exist yet).
        await self._revoke_all_sessions(user.require_id())
        await write_audit_log(self._db, event_type=AuditEvent.PASSWORD_RESET, user_id=user.require_id(), mobile=mobile)
        updated = await self._users.find_by_id(user.require_id())
        assert updated is not None
        return updated

    async def revoke_all_sessions_for_user(self, user_id: str) -> None:
        """Public wrapper around `_revoke_all_sessions` for other services to compose
        (e.g. `CustomerService.reset_customer_password`'s staff-initiated reset) — same
        primitive `activate_user_with_password`/`reset_password` already use internally,
        just exposed for cross-module reuse instead of duplicating the query/update."""
        await self._revoke_all_sessions(user_id)

    async def _revoke_all_sessions(self, user_id: str) -> None:
        sessions = await self._sessions.find_many({"user_id": user_id, "status": SESSION_STATUS_ACTIVE}, limit=200)
        for session in sessions:
            await self._sessions.update(session.require_id(), {"status": SESSION_STATUS_LOGGED_OUT, "logout_at": utc_now(), "end_reason": "session_revoked"})

    async def reset_password(self, *, otp_verified_token: str, new_password: str) -> None:
        """The one endpoint behind both "complete my first-time signup" (SIGNUP-purpose
        ticket) and "I forgot my password" (FORGOT_PASSWORD-purpose ticket) — see
        `consume_otp_verified_ticket`'s docstring for why accepting either is safe."""
        mobile = await self.consume_otp_verified_ticket(otp_verified_token, expected_purposes=OtpPurpose.ALL)
        await self.activate_user_with_password(mobile=mobile, new_password=new_password)

    async def change_password(
        self,
        *,
        user_id: str,
        current_password: str,
        new_password: str,
        active_role: str | None = None,
    ) -> None:
        user = await self._users.find_by_id(user_id)
        membership = bool(user and user.role != "employee" and active_role == "employee")
        if user and membership:
            from app.features.auth.role_context import effective_user

            user = await effective_user(self._db, user, active_role)
        if user and user.role == "customer" and user.pin_hash:
            raise ForbiddenError("This account uses a PIN. Use Forgot PIN to change it.")
        if user is None or user.password_hash is None or not verify_password(current_password, user.password_hash):
            raise InvalidCredentialsError("Current password is incorrect.")
        if verify_password(new_password, user.password_hash):
            raise ValidationError("New password must differ from your current password.")

        changes = (
            {
                "employee_access.password_hash": hash_password(new_password),
                "employee_access.must_change_password": False,
            }
            if membership
            else {"password_hash": hash_password(new_password), "must_change_password": False}
        )
        await self._users.update(user.require_id(), changes)
        await write_audit_log(self._db, event_type=AuditEvent.PASSWORD_CHANGE, user_id=user.require_id(), mobile=user.mobile)

    # ---------------------------------------------------------------- login / logout / refresh

    async def login(
        self,
        *,
        mobile: str,
        password: str,
        ctx: RequestContext,
        latitude: float | None = None,
        longitude: float | None = None,
        login_role: str | None = None,
        login_context: str | None = None,
    ) -> LoginResponse:
        if await lockout_service.is_locked(self._redis, mobile):
            raise AccountLockedError("Account is temporarily locked due to too many failed attempts.")

        user = await self._users.find_by_mobile(mobile)
        if user and login_role:
            from app.features.auth.role_context import effective_user

            try:
                user = await effective_user(self._db, user, login_role)
            except UnauthorizedError:
                user = None  # Generic credential failure; retain normal lockout accounting.
        # Context restricts the authenticated effective role; it never grants membership.
        allowed_contexts = {"customer": {"customer"}, "employee": {"employee", "owner"}, "partner": {"referral_partner"}}
        if user and login_context and user.role not in allowed_contexts.get(login_context, set()):
            user = None
        from app.features.auth.pin_service import policy
        if user and user.role == "customer" and (user.pin_hash or await policy(self._db) == "pin_only"):
            raise InvalidCredentialsError("Use mobile number and PIN to log in.")
        failure_reason = self._login_failure_reason(user, password)

        if failure_reason is not None:
            just_locked = await lockout_service.register_failed_attempt(self._redis, mobile)
            await write_audit_log(
                self._db, event_type=AuditEvent.FAILED_LOGIN, mobile=mobile, metadata={"reason": failure_reason}
            )
            if just_locked:
                await write_audit_log(self._db, event_type=AuditEvent.ACCOUNT_LOCK, mobile=mobile)
            raise InvalidCredentialsError("Invalid mobile number or password.")

        assert user is not None  # narrowed by _login_failure_reason returning None only when valid
        await lockout_service.reset_attempts(self._redis, mobile)

        # Credentials are now fully trusted and `user.role` is known — the only safe
        # place to check Geo-Fenced Login, strictly before any token is minted
        # (issue_session, called next, is also shared with Owner-bootstrap registration
        # and must stay untouched). Deliberately AFTER reset_attempts: a geo-fence denial
        # is a location problem, not a credentials-guessing one, so it must never count
        # toward the failed-login lockout counter. Reuses enforce_geo_fence completely
        # unchanged (Owner bypass, opt-in-per-fence, GeoException check, haversine
        # distance, audit logging) — only re-wrapped for a distinct user-facing message.
        try:
            await enforce_geo_fence(self._db, actor=user, activity=GeoActivity.LOGIN, latitude=latitude, longitude=longitude)
        except ForbiddenError as exc:
            raise GeoFenceLoginDeniedError(
                "Login is restricted to an authorized location. Please move to your permitted location or contact your administrator."
            ) from exc

        return await self.issue_session(user=user, ctx=ctx, login_method=LoginMethod.PASSWORD)

    async def issue_session(
        self, *, user: User, ctx: RequestContext, login_method: str
    ) -> LoginResponse:
        """Mints an access/refresh token pair + `Session` row for an already-trusted
        `user` — the same mechanics `login()` uses after password verification,
        extracted so a caller that has established trust some other way (e.g. Owner
        first-run registration — see OwnerService.register_owner) can reuse it without
        duplicating token/session/audit-log logic. `login_method` is stamped onto the
        `Session` row so the two are always distinguishable in
        Session/audit-log history."""
        from app.features.auth.pin_service import policy
        if login_method != "pin" and user.role == "customer" and (user.pin_hash or await policy(self._db) == "pin_only"):
            raise ForbiddenError("Use PIN authentication to establish a session.")
        if login_method == "pin":
            if user.role != "customer":
                raise InvalidCredentialsError("PIN sign-in is available only for customers.")
            current = await self._users.find_by_id(user.require_id())
            if not current or current.role != "customer" or current.status != "active" or current.pin_hash != user.pin_hash or current.pin_epoch != user.pin_epoch:
                raise InvalidCredentialsError("PIN changed. Please log in again.")
        user_id = user.require_id()
        request_key = (
            hashlib.sha256(f"{user_id}:{user.role}:{ctx.login_request_key}".encode()).hexdigest()
            if ctx.login_request_key
            else None
        )
        if request_key:
            existing = await self._db.sessions.find_one({"login_request_key": request_key})
            if existing:
                return await self._replay_login(existing)
        family_id = secrets.token_urlsafe(16)
        token_id = secrets.token_urlsafe(16)
        access_token = create_access_token(user_id, claims={"role": user.role, "sid": family_id})
        refresh_token = create_refresh_token(user_id, claims={"jti": token_id})
        response = LoginResponse(
            access_token=access_token,
            refresh_token=refresh_token,
            expires_in=self._access_token_ttl_seconds(),
            role=user.role,
            user_id=user_id,
            must_change_password=user.must_change_password,
        )
        ua = parse_user_agent(ctx.user_agent)
        location = await self._lookup_geo(ctx.ip_address)
        now = utc_now()
        from pymongo.errors import DuplicateKeyError

        from app.features.auth.session_lifecycle import ensure_summary

        day_id = await ensure_summary(self._db, user_id, now)
        session = Session(
            user_id=user_id,
            auth_epoch=user.pin_epoch,
            active_role=user.role,
            attendance_day_id=day_id,
            family_id=family_id,
            token_id=token_id,
            refresh_token_hash=hash_value(refresh_token),
            login_method=login_method,
            device=ua.device,
            browser=ua.browser,
            operating_system=ua.operating_system,
            ip_address=ctx.ip_address,
            city=location.city if location else None,
            country=location.country if location else None,
            login_at=now,
            last_activity_at=now,
            status=SESSION_STATUS_ACTIVE,
        )
        document = session.model_dump(by_alias=True, exclude={"id"})
        if request_key:
            # Only encrypted receipts are stored. Password/geofence validation has already run.
            document.update(
                login_request_key=request_key,
                login_response_encrypted=encrypt(response.model_dump_json()),
            )
        try:
            inserted = await self._db.sessions.insert_one(document)
        except DuplicateKeyError:
            existing = await self._db.sessions.find_one({"login_request_key": request_key})
            if not existing:
                raise ConflictError("Login changed. Please retry with a new request key.") from None
            return await self._replay_login(existing)
        await write_audit_log(
            self._db,
            event_type=AuditEvent.LOGIN,
            user_id=user_id,
            mobile=user.mobile,
            ip_address=ctx.ip_address,
            user_agent=ctx.user_agent,
            metadata={"session_id": str(inserted.inserted_id), "login_method": login_method},
        )
        return response

    async def _replay_login(self, existing: dict[str, Any]) -> LoginResponse:
        from datetime import timedelta

        from app.features.auth.session_lifecycle import validate_family
        from app.utils.datetime import ensure_utc

        if existing["status"] != SESSION_STATUS_ACTIVE or utc_now() - ensure_utc(
            existing["login_at"]
        ) > timedelta(minutes=2):
            raise ConflictError("This login request has already completed. Start a new login.")
        await validate_family(self._db, existing["user_id"], existing["family_id"])
        return LoginResponse.model_validate_json(decrypt(existing["login_response_encrypted"]))

    async def logout(self, *, user_id: str, refresh_token: str, reason: str = "manual") -> None:
        session = await self._session_from_refresh_token(refresh_token)
        if session is not None and session.user_id == user_id:
            from app.features.auth.session_lifecycle import IDLE_TIMEOUT
            from app.utils.datetime import ensure_utc

            current = await self._db.sessions.find_one(
                {
                    "family_id": session.family_id,
                    "user_id": user_id,
                    "status": SESSION_STATUS_ACTIVE,
                }
            )
            if not current:
                return
            last_activity = ensure_utc(current["last_activity_at"])
            if reason == "idle_timeout" and utc_now() < last_activity + IDLE_TIMEOUT:
                return  # A stale tab cannot time out another active tab in this family.
            end = min(utc_now(), last_activity + IDLE_TIMEOUT)
            close_query: dict[str, Any] = {"family_id": session.family_id, "user_id": user_id, "status": SESSION_STATUS_ACTIVE}
            if reason == "idle_timeout":
                close_query["last_activity_at"] = current["last_activity_at"]
            await self._db.sessions.update_many(
                close_query,
                {
                    "$set": {
                        "status": SESSION_STATUS_LOGGED_OUT,
                        "logout_at": end,
                        "end_reason": "inactivity_timeout"
                        if reason == "idle_timeout"
                        else "manual_logout",
                        "updated_at": utc_now(),
                    }
                },
            )
        event_type = AuditEvent.AUTO_LOGOUT if reason == "idle_timeout" else AuditEvent.LOGOUT
        await write_audit_log(self._db, event_type=event_type, user_id=user_id)

    # ---------------------------------------------------------------- self-service session management

    async def list_own_sessions(self, user_id: str) -> list[Session]:
        """Every role's own Active Sessions page (Owner/Employee/Referral Partner/
        Customer alike) — the Employee-admin equivalent (viewing an *other* Employee's
        sessions) stays in the employee feature, unchanged, since that's Owner-only
        oversight rather than self-service."""
        return await self._sessions.find_many({"user_id": user_id}, limit=100, sort=[("login_at", -1)])

    async def revoke_own_session(self, *, user_id: str, session_id: str) -> None:
        session = await self._sessions.find_by_id(session_id)
        if session is None or session.user_id != user_id:
            raise NotFoundError("Session not found.")
        if session.status == SESSION_STATUS_ACTIVE:
            await self._sessions.update(session.require_id(), {"status": SESSION_STATUS_LOGGED_OUT, "logout_at": utc_now(), "end_reason": "session_revoked"})
        await write_audit_log(
            self._db, event_type=AuditEvent.LOGOUT, user_id=user_id, metadata={"session_id": session_id, "revoked_via": "sessions_page"}
        )

    async def logout_all_other_sessions(self, *, user_id: str, current_refresh_token: str | None) -> int:
        """"Logout All Other Devices" — revokes every one of the caller's active
        sessions except the one making this request (identified by its own refresh
        token, when provided), so it can't log the calling device itself out."""
        current_session = await self._session_from_refresh_token(current_refresh_token) if current_refresh_token else None
        sessions = await self._sessions.find_many({"user_id": user_id, "status": SESSION_STATUS_ACTIVE}, limit=200)
        revoked_count = 0
        for session in sessions:
            if current_session is not None and session.require_id() == current_session.require_id():
                continue
            await self._sessions.update(session.require_id(), {"status": SESSION_STATUS_LOGGED_OUT, "logout_at": utc_now(), "end_reason": "session_revoked"})
            revoked_count += 1
        await write_audit_log(
            self._db, event_type=AuditEvent.LOGOUT, user_id=user_id, metadata={"logout_all_other_devices": True, "count": revoked_count}
        )
        return revoked_count

    async def refresh(self, *, refresh_token: str, ctx: RequestContext) -> TokenPairResponse:
        """Rotates the refresh token, chaining the new session row into the same
        `family_id`. If the presented token belongs to a row already marked ROTATED
        (i.e. it was valid once but has already been superseded), that's a stolen/replayed
        token — the entire family is revoked rather than just rejecting this one request.
        See docs/decisions/DECISIONS.md #013.
        """
        try:
            payload = decode_token(refresh_token, TokenType.REFRESH)
        except TokenError as exc:
            raise InvalidRefreshTokenError("Invalid or expired refresh token.") from exc

        session = await self._sessions.find_by_token_id(payload.get("jti", ""))
        if session is None:
            raise InvalidRefreshTokenError("Invalid refresh token.")

        if session.status == SESSION_STATUS_ROTATED:
            await self._sessions.revoke_family(session.family_id)
            await write_audit_log(
                self._db,
                event_type=AuditEvent.SUSPICIOUS_REFRESH_REUSE,
                user_id=session.user_id,
                ip_address=ctx.ip_address,
                user_agent=ctx.user_agent,
                metadata={"family_id": session.family_id},
            )
            raise InvalidRefreshTokenError("Invalid refresh token.")

        if session.status != SESSION_STATUS_ACTIVE:
            raise InvalidRefreshTokenError("Session no longer active.")

        user = await self._users.find_by_id(session.user_id)
        if user is None or user.status != ACCOUNT_STATUS_ACTIVE:
            raise InvalidRefreshTokenError("Account no longer active.")

        from app.features.auth.session_lifecycle import validate_family

        await validate_family(self._db, session.user_id, session.family_id)
        from app.features.auth.role_context import effective_user

        user = await effective_user(self._db, user, session.active_role)
        user_id = user.require_id()
        new_token_id = secrets.token_urlsafe(16)
        access_token = create_access_token(user_id, claims={"role": user.role, "sid": session.family_id})
        new_refresh_token = create_refresh_token(user_id, claims={"jti": new_token_id})

        from pymongo import ReturnDocument

        from app.features.auth.session_lifecycle import IDLE_TIMEOUT

        claimed = await self._db.sessions.find_one_and_update(
            {"token_id": session.token_id, "status": SESSION_STATUS_ACTIVE,
             "last_activity_at": {"$gt": utc_now() - IDLE_TIMEOUT}},
            {"$set": {"status": SESSION_STATUS_ROTATED, "updated_at": utc_now()}},
            return_document=ReturnDocument.AFTER,
        )
        if not claimed:
            raise InvalidRefreshTokenError("Refresh token already consumed.")

        ua = parse_user_agent(ctx.user_agent)
        location = await self._lookup_geo(ctx.ip_address)
        await self._sessions.insert(
            Session(
                user_id=user_id,
                family_id=session.family_id,
                auth_epoch=session.auth_epoch,
                active_role=session.active_role,
                attendance_day_id=session.attendance_day_id,
                token_id=new_token_id,
                refresh_token_hash=hash_value(new_refresh_token),
                login_method=session.login_method,
                device=ua.device,
                browser=ua.browser,
                operating_system=ua.operating_system,
                ip_address=ctx.ip_address,
                city=location.city if location else None,
                country=location.country if location else None,
                login_at=session.login_at,
                last_activity_at=claimed["last_activity_at"],
                status=SESSION_STATUS_ACTIVE,
            )
        )
        await validate_family(self._db, user_id, session.family_id)
        await write_audit_log(self._db, event_type=AuditEvent.REFRESH_TOKEN, user_id=user_id)

        return TokenPairResponse(
            access_token=access_token,
            refresh_token=new_refresh_token,
            expires_in=self._access_token_ttl_seconds(),
        )

    # ---------------------------------------------------------------- profile

    async def get_profile(self, *, user_id: str, active_role: str | None = None) -> ProfileResponse:
        user = await self._users.find_by_id(user_id)
        if user is None:
            raise InvalidCredentialsError("Account no longer exists.")

        from app.features.auth.role_context import effective_user

        user = await effective_user(self._db, user, active_role)
        name: str | None = None
        if user.role == "owner":
            owner_profile = await self._owner_profiles.find_by_user_id(user_id)
            name = owner_profile.full_name if owner_profile else None
        elif user.role == "employee":
            employee = await self._employees.find_by_user_id(user_id)
            name = employee.display_name if employee else None

        return ProfileResponse(
            user_id=user.require_id(),
            mobile=user.mobile,
            role=user.role,
            status=user.status,
            is_mobile_verified=user.is_mobile_verified,
            must_change_password=user.must_change_password,
            created_at=user.created_at,
            name=name,
        )

    # ---------------------------------------------------------------- internals

    def _login_failure_reason(self, user: User | None, password: str) -> str | None:
        """Returns None on valid credentials, else a specific reason for the audit log.
        The client-facing error is always the same generic message regardless of which
        reason this returns — only the internal audit trail is detailed (see
        docs/AUTHENTICATION.md's Login History section).
        """
        if user is None:
            return "account_not_found"
        if user.status != ACCOUNT_STATUS_ACTIVE:
            return "account_inactive"
        if user.password_hash is None or not verify_password(password, user.password_hash):
            return "invalid_password"
        return None

    async def _session_from_refresh_token(self, refresh_token: str) -> Session | None:
        try:
            payload = decode_token(refresh_token, TokenType.REFRESH)
        except TokenError:
            return None
        return await self._sessions.find_by_token_id(payload.get("jti", ""))

    async def _deliver_otp(self, mobile: str, otp: str) -> None:
        if get_settings().otp_mode == "development":
            logger.info("[DEV MODE] Generated OTP %s for mobile %s", otp, mobile)
            return
        config = await self._active_sms_config()
        if config is None:
            return  # no SMS provider configured yet — see docs/KNOWN_LIMITATIONS.md
        outcome = await send_sms(
            recipient=mobile,
            subject=None,
            body=f"Your AFS Financial CRM OTP is {otp}. It expires shortly — do not share it with anyone.",
            config=config,
            variables={"otp": otp},
            variable_order=["otp"],
        )
        if not outcome.success:
            # Never log `config` (carries auth_key) or `otp` itself here — only the
            # adapter's own classified, provider-response-derived error string.
            logger.warning("OTP SMS delivery failed for %s: %s", mobile, outcome.error)

    async def _active_sms_config(self) -> dict[str, str] | None:
        """Loads the Owner-configured, active SMS provider from Module 9A's existing
        `IntegrationConfig` store (`communication/service.py:_active_config` uses the
        identical query+decrypt shape) — Auth never gets its own credential storage.
        `otp_flow_id`, if the Owner has set one, overrides `flow_id` for MSG91: OTP text
        is its own DLT-approved template, distinct from whatever template other
        transactional SMS (Message Center) is configured to use.
        """
        doc = await self._db["integration_configs"].find_one(
            {"integration_type": IntegrationType.SMS, "is_active": True, "is_deleted": False}
        )
        if doc is None:
            return None
        config: dict[str, str] = json.loads(decrypt(doc["config_encrypted"])) if doc.get("config_encrypted") else {}
        config["_provider"] = doc.get("provider", "")
        if config.get("_provider") == "msg91" and config.get("otp_flow_id"):
            config["flow_id"] = config["otp_flow_id"]
        return config

    async def _lookup_geo(self, ip_address: str | None) -> GeoLocation | None:
        if not ip_address:
            return None
        try:
            return await NotConfiguredGeoIpClient().lookup(ip_address)
        except NotImplementedError:
            return None  # no GeoIP provider configured yet — see docs/KNOWN_LIMITATIONS.md

    def _dev_otp_echo_enabled(self) -> bool:
        # Single source of truth for every OTP dev-mode behavior — see Settings.otp_mode.
        return get_settings().otp_mode == "development"

    def _access_token_ttl_seconds(self) -> int:
        return get_security_policy().access_token_expire_minutes * 60
