"""Asynchronous SMS client using the httpx library."""
from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Sequence
from dataclasses import replace
from typing import Any

import httpx

from gosms._base import (
    BLACKLIST_ADD_MAX,
    BLACKLIST_ENDPOINT,
    BLACKLIST_REMOVE_MAX,
    BlacklistEntryLike,
    _BaseClient,
)
from gosms.types import (
    BalanceResponse,
    BlacklistCheckResponse,
    BlacklistListItem,
    BlacklistListResponse,
    BlacklistUpdateResponse,
    CheckStatusResponse,
    OtpSendResponse,
    OtpVerifyResponse,
    RateLimitInfo,
    SendBulkSmsResponse,
    SenderCreateResponse,
    SmsSendResponse,
)


class AsyncSMS(_BaseClient):
    """Asynchronous GoSMS.GE API client.

    Can be used as an async context manager::

        async with AsyncSMS('api_key') as sms:
            result = await sms.send('995555123456', 'Hello!', 'GOSMS.GE')

    Or standalone::

        sms = AsyncSMS('api_key')
        result = await sms.send('995555123456', 'Hello!', 'GOSMS.GE')
        await sms.close()
    """

    def __init__(
        self,
        api_key: str,
        *,
        timeout: int = 30,
        retries: int = 1,
        debug: bool = False,
    ) -> None:
        super().__init__(api_key, timeout=timeout, retries=retries, debug=debug)
        self._client: httpx.AsyncClient | None = None

    async def __aenter__(self) -> AsyncSMS:
        self._client = httpx.AsyncClient(
            timeout=self._timeout,
            headers={"Content-Type": "application/json"},
        )
        return self

    async def __aexit__(self, *args: Any) -> None:
        await self.close()

    async def close(self) -> None:
        """Close the underlying HTTP client."""
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                timeout=self._timeout,
                headers={"Content-Type": "application/json"},
            )
        return self._client

    async def _make_request(
        self,
        endpoint: str,
        payload: dict[str, Any] | None = None,
        *,
        method: str = "POST",
        params: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[dict[str, Any], dict[str, str]]:
        url = self._build_url(endpoint)
        client = self._get_client()
        last_error: Exception | None = None

        for attempt in range(1, self._retries + 1):
            try:
                self._log(f"Request attempt {attempt}/{self._retries} to {endpoint}")
                response = await client.request(method, url, json=payload, params=params, headers=headers)
                data: dict[str, Any] = response.json()
                resp_headers = dict(response.headers)
                self._log("Response:", data)
                return self._parse_response(data, response.status_code, resp_headers), resp_headers
            except Exception as exc:
                last_error = exc
                self._log(f"Attempt {attempt} failed:", exc)
                if attempt < self._retries:
                    delay = self._calculate_delay(attempt)
                    self._log(f"Retrying in {delay}s...")
                    await asyncio.sleep(delay)

        raise last_error  # type: ignore[misc]

    async def send(
        self,
        phone_number: str,
        text: str,
        sender_name: str,
        urgent: bool = False,
    ) -> SmsSendResponse:
        """Send an SMS message to a single recipient."""
        self._validate_phone_number(phone_number, "phone_number")
        self._validate_string(text, "text")
        self._validate_string(sender_name, "sender_name")

        payload = self._build_payload(to=phone_number, text=text, urgent=urgent)
        payload["from"] = sender_name

        data, _ = await self._make_request("sendsms", payload)
        return SmsSendResponse.from_dict(data)

    async def send_bulk(
        self,
        sender_name: str,
        phone_numbers: list[str],
        text: str,
        urgent: bool = False,
        no_sms_number: str | None = None,
    ) -> SendBulkSmsResponse:
        """Send an SMS message to multiple recipients (max 1000)."""
        self._validate_string(sender_name, "sender_name")
        if not isinstance(phone_numbers, list) or len(phone_numbers) == 0:
            raise TypeError("phone_numbers is required and must be a non-empty list")
        self._validate_string(text, "text")

        payload = self._build_payload(to=phone_numbers, text=text, urgent=urgent)
        payload["from"] = sender_name
        if no_sms_number is not None:
            payload["noSmsNumber"] = no_sms_number

        data, _ = await self._make_request("sendbulk", payload)
        return SendBulkSmsResponse.from_dict(data)

    async def send_otp(self, phone_number: str) -> OtpSendResponse:
        """Send an OTP (One-Time Password) SMS."""
        self._validate_phone_number(phone_number, "phone_number")

        data, headers = await self._make_request("otp/send", self._build_payload(phone=phone_number))
        resp = OtpSendResponse.from_dict(data)
        rate_limit = RateLimitInfo.from_headers(headers)
        if rate_limit:
            resp = replace(resp, rate_limit=rate_limit)
        return resp

    async def verify_otp(self, phone_number: str, hash: str, code: str) -> OtpVerifyResponse:
        """Verify an OTP code."""
        self._validate_phone_number(phone_number, "phone_number")
        self._validate_string(hash, "hash")
        self._validate_string(code, "code")

        data, headers = await self._make_request(
            "otp/verify",
            self._build_payload(phone=phone_number, hash=hash, code=code),
        )
        resp = OtpVerifyResponse.from_dict(data)
        rate_limit = RateLimitInfo.from_headers(headers)
        if rate_limit:
            resp = replace(resp, rate_limit=rate_limit)
        return resp

    async def status(self, message_id: int) -> CheckStatusResponse:
        """Check the delivery status of a sent SMS message."""
        data, _ = await self._make_request("checksms", self._build_payload(messageId=message_id))
        return CheckStatusResponse.from_dict(data)

    async def balance(self) -> BalanceResponse:
        """Check the current SMS balance of your account."""
        data, _ = await self._make_request("sms-balance", self._build_payload())
        return BalanceResponse.from_dict(data)

    async def create_sender(self, name: str) -> SenderCreateResponse:
        """Register a new sender name."""
        self._validate_string(name, "name")

        data, _ = await self._make_request("sender", self._build_payload(name=name))
        return SenderCreateResponse.from_dict(data)

    # --- Public Blacklist API ---------------------------------------------
    # Auth for these endpoints is the X-Api-Key header only; the client never
    # puts the API key in the body or query string for them.

    async def blacklist_check(
        self,
        numbers: Sequence[str],
        destination_addr: str | None = None,
    ) -> BlacklistCheckResponse:
        """Check which numbers are on your organization's blacklist (opt-out list).

        Requires the API key's blacklist **read** permission.

        Args:
            numbers: 1-1000 phone numbers to check.
            destination_addr: Optional short code (no-SMS number). Without it,
                an opt-out from any short code blocks the number -- the same
                rule ``send`` / ``send_bulk`` apply.

        Example::

            result = await sms.blacklist_check(["995555123456", "995555654321"])
            for r in result.results:
                print(r.input, r.blocked, r.invalid)
        """
        payload = self._build_blacklist_check_payload(numbers, destination_addr)
        data, _ = await self._make_request(
            f"{BLACKLIST_ENDPOINT}/check", payload, headers=self._blacklist_headers()
        )
        return BlacklistCheckResponse.from_dict(data)

    async def blacklist_list(
        self,
        *,
        destination_addr: str | None = None,
        number: str | None = None,
        updated_since: str | None = None,
        cursor: str | None = None,
        limit: int | None = None,
    ) -> BlacklistListResponse:
        """Fetch one page of the blacklist change feed.

        Requires the API key's blacklist **read** permission. Items are ordered
        by ``updated_at``; without ``updated_since`` only current
        entries are returned; with it, entries changed at or after that time,
        including removed ones (``deleted=True``). The bound is inclusive.
        Follow ``next_cursor`` until it is empty (or use :meth:`blacklist_iter`),
        and start the next sync from the last ``updated_at`` you saw.

        Args:
            destination_addr: ``None`` (default) returns all entries; ``""``
                returns only entries WITHOUT a short code; a short code returns
                only entries for that short code.
            number: Number prefix filter.
            updated_since: RFC 3339 timestamp, or an ``updated_at`` value
                returned by this API.
            cursor: ``next_cursor`` from the previous page.
            limit: Page size, 1-500 (server default 100).

        Example::

            page = await sms.blacklist_list(limit=500)
            for item in page.items:
                print(item.number, item.deleted)
            if page.next_cursor:
                page = await sms.blacklist_list(limit=500, cursor=page.next_cursor)
        """
        params = self._build_blacklist_list_params(destination_addr, number, updated_since, cursor, limit)
        data, _ = await self._make_request(
            BLACKLIST_ENDPOINT, None, method="GET", params=params, headers=self._blacklist_headers()
        )
        return BlacklistListResponse.from_dict(data)

    async def blacklist_iter(
        self,
        *,
        destination_addr: str | None = None,
        number: str | None = None,
        updated_since: str | None = None,
        limit: int | None = None,
    ) -> AsyncIterator[BlacklistListItem]:
        """Iterate over every blacklist feed item, following ``next_cursor`` across pages.

        Takes the same filters as :meth:`blacklist_list` (minus ``cursor``).

        Example::

            async for item in sms.blacklist_iter(updated_since=last_sync):
                save(item)
        """
        cursor: str | None = None
        while True:
            page = await self.blacklist_list(
                destination_addr=destination_addr,
                number=number,
                updated_since=updated_since,
                cursor=cursor,
                limit=limit,
            )
            for item in page.items:
                yield item
            if not page.next_cursor:
                return
            cursor = page.next_cursor

    async def blacklist_add(
        self,
        entries: Sequence[BlacklistEntryLike],
        destination_addr: str | None = None,
    ) -> BlacklistUpdateResponse:
        """Add numbers to your organization's blacklist (opt-out list).

        Requires the API key's blacklist **write** permission. Each row's
        ``status`` is ``added``, ``exists`` or ``invalid``.

        Args:
            entries: 1-1000 phone numbers (``str``) or :class:`BlacklistEntry`
                objects (use the latter for a per-entry short code).
            destination_addr: Short code applied to plain-string entries.
                ``None`` (default) means an organization-wide opt-out.

        Example::

            from gosms.types import BlacklistEntry

            result = await sms.blacklist_add(["995555123456", BlacklistEntry("995555654321", "91000")])
            for r in result.results:
                print(r.input, r.status)
        """
        payload = self._build_blacklist_entries_payload(entries, destination_addr, BLACKLIST_ADD_MAX)
        data, _ = await self._make_request(BLACKLIST_ENDPOINT, payload, headers=self._blacklist_headers())
        return BlacklistUpdateResponse.from_dict(data)

    async def blacklist_remove(
        self,
        entries: Sequence[BlacklistEntryLike],
        destination_addr: str | None = None,
    ) -> BlacklistUpdateResponse:
        """Remove numbers from your organization's blacklist.

        **Warning:** removing a number lets advertising SMS reach that person
        again. Only remove numbers that opted back in.

        Requires the API key's blacklist **delete** permission (enabled by a
        GoSMS.GE admin only). Limits: 100 entries per request and 1000 per API
        key per day (Tbilisi time) -- error ``117`` when the daily limit is hit.
        Each row's ``status`` is ``removed``, ``not_found`` or ``invalid``.

        Args:
            entries: 1-100 phone numbers (``str``) or :class:`BlacklistEntry` objects.
            destination_addr: Short code applied to plain-string entries.

        Example::

            result = await sms.blacklist_remove(["995555123456"])
            print(result.results[0].status)  # "removed"
        """
        payload = self._build_blacklist_entries_payload(entries, destination_addr, BLACKLIST_REMOVE_MAX)
        data, _ = await self._make_request(
            BLACKLIST_ENDPOINT, payload, method="DELETE", headers=self._blacklist_headers()
        )
        return BlacklistUpdateResponse.from_dict(data)
