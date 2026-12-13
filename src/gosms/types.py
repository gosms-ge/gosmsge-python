"""Response type definitions matching the GoSMS.GE API."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class RateLimitInfo:
    """Rate limit information from OTP endpoint response headers."""

    limit: int | None = None
    remaining: int | None = None
    retry_after: int | None = None

    @classmethod
    def from_headers(cls, headers: dict[str, str]) -> RateLimitInfo | None:
        limit = headers.get("X-RateLimit-Limit")
        remaining = headers.get("X-RateLimit-Remaining")
        retry_after = headers.get("Retry-After")
        if limit is None and remaining is None and retry_after is None:
            return None
        return cls(
            limit=int(limit) if limit else None,
            remaining=int(remaining) if remaining else None,
            retry_after=int(retry_after) if retry_after else None,
        )


@dataclass(frozen=True)
class SmsSendResponse:
    success: bool
    message_id: int
    sender: str
    to: str
    text: str
    send_at: str
    balance: int
    encode: str
    segment: int
    sms_characters: int

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SmsSendResponse:
        return cls(
            success=data.get("success", False),
            message_id=data.get("messageId", 0),
            sender=data.get("from", ""),
            to=data.get("to", ""),
            text=data.get("text", ""),
            send_at=data.get("sendAt", ""),
            balance=data.get("balance", 0),
            encode=data.get("encode", ""),
            segment=data.get("segment", 0),
            sms_characters=data.get("smsCharacters", 0),
        )


@dataclass(frozen=True)
class BulkSmsResult:
    message_id: int
    to: str
    success: bool
    error: str | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> BulkSmsResult:
        return cls(
            message_id=data.get("messageId", 0),
            to=data.get("to", ""),
            success=data.get("success", False),
            error=data.get("error"),
        )


@dataclass(frozen=True)
class SendBulkSmsResponse:
    success: bool
    total_count: int
    success_count: int
    failed_count: int
    balance: int
    sender: str
    text: str
    encode: str
    segment: int
    sms_characters: int
    messages: list[BulkSmsResult] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SendBulkSmsResponse:
        return cls(
            success=data.get("success", False),
            total_count=data.get("totalCount", 0),
            success_count=data.get("successCount", 0),
            failed_count=data.get("failedCount", 0),
            balance=data.get("balance", 0),
            sender=data.get("from", ""),
            text=data.get("text", ""),
            encode=data.get("encode", ""),
            segment=data.get("segment", 0),
            sms_characters=data.get("smsCharacters", 0),
            messages=[BulkSmsResult.from_dict(m) for m in data.get("messages", [])],
        )


@dataclass(frozen=True)
class CheckStatusResponse:
    success: bool
    message_id: int
    sender: str
    to: str
    text: str
    send_at: str
    encode: str
    segment: int
    sms_characters: int
    status: str

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CheckStatusResponse:
        return cls(
            success=data.get("success", False),
            message_id=data.get("messageId", 0),
            sender=data.get("from", ""),
            to=data.get("to", ""),
            text=data.get("text", ""),
            send_at=data.get("sendAt", ""),
            encode=data.get("encode", ""),
            segment=data.get("segment", 0),
            sms_characters=data.get("smsCharacters", 0),
            status=data.get("status", ""),
        )


@dataclass(frozen=True)
class BalanceResponse:
    success: bool
    balance: int

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> BalanceResponse:
        return cls(
            success=data.get("success", False),
            balance=data.get("balance", 0),
        )


@dataclass(frozen=True)
class OtpSendResponse:
    success: bool
    hash: str
    balance: int
    to: str
    send_at: str
    encode: str
    segment: int
    sms_characters: int
    rate_limit: RateLimitInfo | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> OtpSendResponse:
        return cls(
            success=data.get("success", False),
            hash=data.get("hash", ""),
            balance=data.get("balance", 0),
            to=data.get("to", ""),
            send_at=data.get("sendAt", ""),
            encode=data.get("encode", ""),
            segment=data.get("segment", 0),
            sms_characters=data.get("smsCharacters", 0),
        )


@dataclass(frozen=True)
class OtpVerifyResponse:
    success: bool
    verify: bool
    rate_limit: RateLimitInfo | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> OtpVerifyResponse:
        return cls(
            success=data.get("success", False),
            verify=data.get("verify", False),
        )


@dataclass(frozen=True)
class SenderCreateResponse:
    success: bool

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SenderCreateResponse:
        return cls(
            success=data.get("success", False),
        )


# --- Public Blacklist API ----------------------------------------------------


@dataclass(frozen=True)
class BlacklistEntry:
    """A number to add to / remove from the blacklist.

    ``destination_addr`` is the short code (no-SMS number) the opt-out applies
    to. Leave it ``None`` for an organization-wide opt-out.
    """

    number: str
    destination_addr: str | None = None

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {"number": self.number}
        if self.destination_addr is not None:
            data["destinationAddr"] = self.destination_addr
        return data


@dataclass(frozen=True)
class BlacklistCheckResult:
    input: str
    blocked: bool
    number: str | None = None
    invalid: bool = False

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> BlacklistCheckResult:
        return cls(
            input=data.get("input", ""),
            blocked=data.get("blocked", False),
            number=data.get("number"),
            invalid=data.get("invalid", False),
        )


@dataclass(frozen=True)
class BlacklistCheckResponse:
    success: bool
    results: list[BlacklistCheckResult] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> BlacklistCheckResponse:
        return cls(
            success=data.get("success", False),
            results=[BlacklistCheckResult.from_dict(r) for r in data.get("results") or []],
        )


@dataclass(frozen=True)
class BlacklistListItem:
    number: str
    destination_addr: str | None
    created_at: str
    updated_at: str
    deleted: bool

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> BlacklistListItem:
        return cls(
            number=data.get("number", ""),
            destination_addr=data.get("destinationAddr"),
            created_at=data.get("createdAt", ""),
            updated_at=data.get("updatedAt", ""),
            deleted=data.get("deleted", False),
        )


@dataclass(frozen=True)
class BlacklistListResponse:
    success: bool
    items: list[BlacklistListItem] = field(default_factory=list)
    next_cursor: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> BlacklistListResponse:
        return cls(
            success=data.get("success", False),
            items=[BlacklistListItem.from_dict(i) for i in data.get("items") or []],
            next_cursor=data.get("nextCursor") or "",
        )


@dataclass(frozen=True)
class BlacklistRowResult:
    """Per-entry outcome of ``blacklist_add`` / ``blacklist_remove``.

    ``status`` is ``added`` / ``exists`` / ``invalid`` for add and
    ``removed`` / ``not_found`` / ``invalid`` for remove.
    """

    input: str
    status: str
    number: str | None = None
    destination_addr: str | None = None
    error: str | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> BlacklistRowResult:
        return cls(
            input=data.get("input", ""),
            status=data.get("status", ""),
            number=data.get("number"),
            destination_addr=data.get("destinationAddr"),
            error=data.get("error"),
        )


@dataclass(frozen=True)
class BlacklistUpdateResponse:
    """Response of ``blacklist_add`` and ``blacklist_remove``."""

    success: bool
    results: list[BlacklistRowResult] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> BlacklistUpdateResponse:
        return cls(
            success=data.get("success", False),
            results=[BlacklistRowResult.from_dict(r) for r in data.get("results") or []],
        )
