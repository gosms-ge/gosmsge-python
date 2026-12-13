"""Live smoke test for the INSTALLED gosms-python package.

Makes one real request to production with a deliberately invalid API key,
through the SDK's public API (``SMS(...).balance()`` and
``AsyncSMS(...).balance()``), and passes only if the SDK raises
``GoSmsApiError`` with errorCode 100. That proves URL, HTTP method, request
encoding, response parsing and error mapping work end to end. No real key is
used and no SMS is sent.

Usage (runs against whatever ``gosms`` is installed in the interpreter)::

    python scripts/smoke.py

Env: ``GOSMS_SMOKE_BASE_URL`` overrides the client's ``BASE_URL`` (default:
production) -- only used to demonstrate failures.
Exit code 0 = PASS, 1 = FAIL.
"""
from __future__ import annotations

import asyncio
import os
import sys
import time
from typing import Any, Callable

API_KEY = "invalid-smoke-test-key"
EXPECTED_ERROR_CODE = 100
ATTEMPTS = 3
RETRY_DELAY_S = 10


class Retryable(Exception):
    """Network error or HTTP 5xx: worth retrying."""


class Failed(Exception):
    """Anything else that isn't errorCode 100: never retried."""


def _classify(exc: BaseException | None, status: int | None) -> None:
    """Raise Retryable/Failed for an outcome; return normally on PASS."""
    from gosms import GoSmsApiError

    if exc is None:
        raise Failed(f"call SUCCEEDED with an invalid key (HTTP {status}) -- expected errorCode {EXPECTED_ERROR_CODE}")
    if isinstance(exc, GoSmsApiError):
        if exc.error_code == EXPECTED_ERROR_CODE:
            return
        if status is not None and status >= 500:
            raise Retryable(f"HTTP {status}: {exc!r}")
        raise Failed(f"wrong API error (HTTP {status}): {exc!r}")
    if status is not None and status >= 500:
        raise Retryable(f"HTTP {status}: {type(exc).__name__}: {exc}")
    if status is None and _is_network_error(exc):
        raise Retryable(f"network error: {type(exc).__name__}: {exc}")
    raise Failed(f"HTTP {status}: {type(exc).__name__}: {exc}")


def _is_network_error(exc: BaseException) -> bool:
    import requests

    if isinstance(exc, (requests.ConnectionError, requests.Timeout)):
        return True
    try:
        import httpx
    except ImportError:
        return False
    return isinstance(exc, httpx.TransportError)


def _with_retries(name: str, attempt_fn: Callable[[], tuple[BaseException | None, int | None]]) -> bool:
    for attempt in range(1, ATTEMPTS + 1):
        exc, status = attempt_fn()
        try:
            _classify(exc, status)
        except Retryable as r:
            print(f"[{name}] attempt {attempt}/{ATTEMPTS}: {r}")
            if attempt < ATTEMPTS:
                time.sleep(RETRY_DELAY_S)
                continue
            print(f"[{name}] FAIL: still failing after {ATTEMPTS} attempts")
            return False
        except Failed as f:
            print(f"[{name}] FAIL: {f}")
            return False
        print(f"[{name}] PASS: GoSmsApiError errorCode {EXPECTED_ERROR_CODE} ({exc}) HTTP {status}")
        return True
    return False


def _sync_attempt() -> tuple[BaseException | None, int | None]:
    from gosms import SMS

    sms = SMS(API_KEY)
    if os.environ.get("GOSMS_SMOKE_BASE_URL"):
        sms.BASE_URL = os.environ["GOSMS_SMOKE_BASE_URL"]
    seen: dict[str, Any] = {}
    # Observe the HTTP status only (the SDK doesn't expose it on errors).
    sms._session.hooks["response"].append(lambda r, *a, **k: seen.update(status=r.status_code))
    try:
        sms.balance()
    except Exception as exc:
        return exc, seen.get("status")
    return None, seen.get("status")


def _async_attempt() -> tuple[BaseException | None, int | None]:
    from gosms import AsyncSMS

    async def run() -> tuple[BaseException | None, int | None]:
        sms = AsyncSMS(API_KEY)
        if os.environ.get("GOSMS_SMOKE_BASE_URL"):
            sms.BASE_URL = os.environ["GOSMS_SMOKE_BASE_URL"]
        seen: dict[str, Any] = {}

        async def hook(response: Any) -> None:
            seen["status"] = response.status_code

        client = sms._get_client()
        client.event_hooks["response"] = [*client.event_hooks["response"], hook]
        try:
            await sms.balance()
        except Exception as exc:
            return exc, seen.get("status")
        finally:
            await sms.close()
        return None, seen.get("status")

    return asyncio.run(run())


def main() -> int:
    try:
        import gosms
    except ImportError as exc:
        print(f"FAIL: gosms is not installed: {exc}")
        return 1
    print(f"gosms {getattr(gosms, '__version__', '?')} from {gosms.__file__}")
    print(f"base URL: {os.environ.get('GOSMS_SMOKE_BASE_URL') or gosms.SMS.BASE_URL}")

    ok = _with_retries("sync", _sync_attempt)
    if not hasattr(gosms, "AsyncSMS"):
        print("[async] FAIL: AsyncSMS unavailable -- install with the [async] extra (httpx)")
        ok = False
    else:
        ok = _with_retries("async", _async_attempt) and ok

    print("SMOKE PASS" if ok else "SMOKE FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
