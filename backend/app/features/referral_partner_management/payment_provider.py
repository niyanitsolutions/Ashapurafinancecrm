"""Provider-independent contract; no payment or verification provider is enabled."""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


class PaymentProviderUnavailable(Exception):
    """Adapters wrap transport/provider failures without sensitive error details."""


@dataclass(frozen=True)
class VerifiedUpiPayee:
    upi_id: str
    display_name: str
    verified_at: datetime


class PaymentQrProvider(Protocol):
    async def verify_upi(self, upi_id: str) -> VerifiedUpiPayee | None:
        """Return actual fresh ownership-verification evidence, never syntax alone."""
        ...

    async def bank_transfer_qr(
        self, bank_details: dict, amount_minor: int | None, reference: str
    ) -> str | None:
        """Return an interoperable payment payload supported by the approved provider.

        A plain-text account summary is not an acceptable payment payload.
        This call must not initiate or record a payment.
        """
        ...


def get_payment_qr_provider() -> PaymentQrProvider | None:
    """Connect a separately approved server-side adapter here when available."""
    return None
