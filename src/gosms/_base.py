"""Shared base logic for sync and async clients."""
from __future__ import annotations

import logging
import platform
from collections.abc import Sequence
from functools import cache
from typing import Any, Union

from gosms.exceptions import GoSmsApiError
from gosms.types import BlacklistEntry

BlacklistEntryLike = Union[str, BlacklistEntry]

BLACKLIST_ENDPOINT = "public/blacklist"
BLACKLIST_CHECK_MAX = 1000
BLACKLIST_ADD_MAX = 1000
BLACKLIST_REMOVE_MAX = 100
BLACKLIST_LIST_LIMIT_MAX = 500

logger = logging.getLogger("gosms")


def _is_sequence(value: Any) -> bool:
    """Any ``collections.abc.Sequence`` except str/bytes-like values."""
    return isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray))


@cache
def _user_agent() -> str:
    """``gosms-python/<sdk version> python/<x.y.z>``.

    The version comes from the installed distribution's metadata (what was
    actually published/installed), falling back to ``gosms.__version__`` when
    the package isn't installed (e.g. running from a source checkout).
    """
    try:
        from importlib.metadata import PackageNotFoundError, version

        try:
            sdk_version = version("gosms-python")
        except PackageNotFoundError:
            from gosms import __version__ as sdk_version
    except ImportError:  # pragma: no cover
        from gosms import __version__ as sdk_version
    return f"gosms-python/{sdk_version} python/{platform.python_version()}"


class _BaseClient:
    """Base class providing validation, URL building, and error parsing."""

    BASE_URL: str = "https://api.gosms.ge/api"

    def __init__(
        self,
        api_key: str,
        *,
        timeout: int = 30,
        retries: int = 1,
        debug: bool = False,
    ) -> None:
        if not api_key:
            raise TypeError("api_key is required")
        if not isinstance(api_key, str):
            raise TypeError("api_key must be a string")

        self._api_key = api_key
        self._timeout = timeout
        self._retries = max(1, retries)
        self._debug = debug

        if debug:
            logging.basicConfig(level=logging.DEBUG)

    def _default_headers(self) -> dict[str, str]:
        return {"Content-Type": "application/json", "User-Agent": _user_agent()}

    def _build_url(self, endpoint: str) -> str:
        return f"{self.BASE_URL}/{endpoint}"

    def _build_payload(self, **kwargs: Any) -> dict[str, Any]:
        payload: dict[str, Any] = {"api_key": self._api_key}
        payload.update(kwargs)
        return payload

    def _parse_response(
        self, data: dict[str, Any], status_code: int, headers: dict[str, str] | None = None
    ) -> dict[str, Any]:
        error_code = data.get("errorCode", 0)
        if status_code >= 400 or error_code:
            retry_after = None
            if headers:
                ra = headers.get("Retry-After")
                if ra:
                    retry_after = int(ra)
            raise GoSmsApiError(
                error_code=error_code,
                message=data.get("message", "Unknown error"),
                retry_after=retry_after,
            )
        return data

    def _validate_phone_number(self, value: Any, param_name: str) -> None:
        if not value or not isinstance(value, str):
            raise TypeError(f"{param_name} is required and must be a string")

    def _validate_string(self, value: Any, param_name: str) -> None:
        if not value or not isinstance(value, str):
            raise TypeError(f"{param_name} is required and must be a string")

    # --- Public Blacklist API helpers -------------------------------------
    # These endpoints authenticate ONLY via the X-Api-Key header; the API key
    # must never be sent in the body or the query string.

    def _blacklist_headers(self) -> dict[str, str]:
        return {"X-Api-Key": self._api_key}

    @staticmethod
    def _validate_optional_string(value: Any, param_name: str) -> None:
        if value is not None and not isinstance(value, str):
            raise TypeError(f"{param_name} must be a string")

    def _build_blacklist_check_payload(
        self, numbers: Sequence[str], destination_addr: str | None
    ) -> dict[str, Any]:
        if not _is_sequence(numbers) or len(numbers) == 0:
            raise TypeError("numbers is required and must be a non-empty list")
        if len(numbers) > BLACKLIST_CHECK_MAX:
            raise ValueError(f"numbers must contain at most {BLACKLIST_CHECK_MAX} items")
        for n in numbers:
            self._validate_string(n, "numbers[]")
        self._validate_optional_string(destination_addr, "destination_addr")

        payload: dict[str, Any] = {"numbers": list(numbers)}
        if destination_addr is not None:
            payload["destinationAddr"] = destination_addr
        return payload

    def _build_blacklist_list_params(
        self,
        destination_addr: str | None,
        number: str | None,
        updated_since: str | None,
        cursor: str | None,
        limit: int | None,
    ) -> dict[str, str]:
        self._validate_optional_string(destination_addr, "destination_addr")
        self._validate_optional_string(number, "number")
        self._validate_optional_string(updated_since, "updated_since")
        self._validate_optional_string(cursor, "cursor")
        if limit is not None:
            if isinstance(limit, bool) or not isinstance(limit, int):
                raise TypeError("limit must be an integer")
            if not 1 <= limit <= BLACKLIST_LIST_LIMIT_MAX:
                raise ValueError(f"limit must be between 1 and {BLACKLIST_LIST_LIMIT_MAX}")

        params: dict[str, str] = {}
        # Tri-state: None -> omit (all entries); "" -> send empty value
        # (only entries WITHOUT a short code); "123" -> that short code.
        if destination_addr is not None:
            params["destinationAddr"] = destination_addr
        if number:
            params["number"] = number
        if updated_since:
            params["updatedSince"] = updated_since
        if cursor:
            params["cursor"] = cursor
        if limit is not None:
            params["limit"] = str(limit)
        return params

    def _build_blacklist_entries_payload(
        self,
        entries: Sequence[BlacklistEntryLike],
        destination_addr: str | None,
        max_items: int,
    ) -> dict[str, Any]:
        if not _is_sequence(entries) or len(entries) == 0:
            raise TypeError("entries is required and must be a non-empty list")
        if len(entries) > max_items:
            raise ValueError(f"entries must contain at most {max_items} items")
        self._validate_optional_string(destination_addr, "destination_addr")

        rows: list[dict[str, Any]] = []
        for entry in entries:
            if isinstance(entry, BlacklistEntry):
                self._validate_string(entry.number, "entries[].number")
                self._validate_optional_string(entry.destination_addr, "entries[].destination_addr")
                rows.append(entry.to_dict())
            elif isinstance(entry, str) and entry:
                rows.append(BlacklistEntry(entry, destination_addr).to_dict())
            else:
                raise TypeError("entries must contain non-empty strings or BlacklistEntry objects")
        return {"entries": rows}

    def _log(self, *args: Any) -> None:
        if self._debug:
            logger.debug("[GOSMS Debug] %s", " ".join(str(a) for a in args))

    def _calculate_delay(self, attempt: int) -> float:
        """Exponential backoff: 1s, 2s, 4s, ..."""
        return float(2 ** (attempt - 1))
