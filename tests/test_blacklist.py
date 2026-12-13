"""Tests for the Public Blacklist API (sync and async clients)."""
import json
from urllib.parse import parse_qs, urlparse

import pytest
import responses

from gosms import SMS, BlacklistEntry, GoSmsApiError, GoSmsErrorCode
from gosms.async_client import AsyncSMS
from gosms.types import (
    BlacklistCheckResponse,
    BlacklistListItem,
    BlacklistListResponse,
    BlacklistUpdateResponse,
)

BASE_URL = "https://api.gosms.ge/api"
BL_URL = f"{BASE_URL}/public/blacklist"

CHECK_RESPONSE = {
    "success": True,
    "results": [
        {"input": "995555123456", "number": "995555123456", "blocked": True},
        {"input": "abc", "blocked": False, "invalid": True},
    ],
}
ADD_RESPONSE = {
    "success": True,
    "results": [
        {"input": "995555123456", "number": "995555123456", "status": "added"},
        {"input": "995555654321", "number": "995555654321", "destinationAddr": "91000", "status": "exists"},
        {"input": "x", "status": "invalid", "error": "invalid number"},
    ],
}
REMOVE_RESPONSE = {
    "success": True,
    "results": [{"input": "995555123456", "number": "995555123456", "status": "removed"}],
}


def _item(n: str, deleted: bool = False, dest=None) -> dict:
    return {
        "number": n,
        "destinationAddr": dest,
        "createdAt": "2026-12-01T10:00:00Z",
        "updatedAt": "2026-12-02T10:00:00Z",
        "deleted": deleted,
    }


def _query(url: str) -> dict:
    return parse_qs(urlparse(url).query, keep_blank_values=True)


# --- Sync client ------------------------------------------------------------


class TestBlacklistCheck:
    @responses.activate
    def test_check_success_and_auth_header(self, api_key):
        responses.add(responses.POST, f"{BL_URL}/check", json=CHECK_RESPONSE, status=200)
        sms = SMS(api_key)

        result = sms.blacklist_check(["995555123456", "abc"])

        assert isinstance(result, BlacklistCheckResponse)
        assert result.results[0].blocked is True
        assert result.results[0].number == "995555123456"
        assert result.results[1].invalid is True
        assert result.results[1].number is None

        req = responses.calls[0].request
        assert req.headers["X-Api-Key"] == api_key
        body = json.loads(req.body)
        assert body == {"numbers": ["995555123456", "abc"]}
        assert "api_key" not in body
        assert _query(req.url) == {}

    @responses.activate
    def test_check_with_destination(self, api_key):
        responses.add(responses.POST, f"{BL_URL}/check", json=CHECK_RESPONSE, status=200)
        SMS(api_key).blacklist_check(["995555123456"], destination_addr="91000")

        body = json.loads(responses.calls[0].request.body)
        assert body["destinationAddr"] == "91000"

    def test_check_validation(self, api_key):
        sms = SMS(api_key)
        with pytest.raises(TypeError):
            sms.blacklist_check([])
        with pytest.raises(TypeError):
            sms.blacklist_check("995555123456")  # type: ignore[arg-type]
        with pytest.raises(TypeError):
            sms.blacklist_check([""])
        with pytest.raises(ValueError, match="at most 1000"):
            sms.blacklist_check(["995555123456"] * 1001)

    @responses.activate
    def test_check_permission_error(self, api_key):
        responses.add(
            responses.POST, f"{BL_URL}/check",
            json={"errorCode": 119, "message": "API key lacks the blacklist read permission"}, status=400,
        )
        with pytest.raises(GoSmsApiError) as exc_info:
            SMS(api_key).blacklist_check(["995555123456"])
        assert exc_info.value.error_code == GoSmsErrorCode.BLACKLIST_PERMISSION_DENIED == 119


class TestBlacklistList:
    @responses.activate
    def test_list_omits_destination_by_default(self, api_key):
        responses.add(responses.GET, BL_URL, json={"success": True, "items": [_item("995555123456")],
                                                   "nextCursor": "abc"})
        result = SMS(api_key).blacklist_list()

        assert isinstance(result, BlacklistListResponse)
        assert result.next_cursor == "abc"
        assert isinstance(result.items[0], BlacklistListItem)
        assert result.items[0].destination_addr is None
        assert result.items[0].updated_at == "2026-12-02T10:00:00Z"

        req = responses.calls[0].request
        assert req.method == "GET"
        assert req.headers["X-Api-Key"] == api_key
        q = _query(req.url)
        assert "destinationAddr" not in q
        assert "api_key" not in q
        assert not req.body

    @responses.activate
    def test_list_empty_destination_is_sent(self, api_key):
        responses.add(responses.GET, BL_URL, json={"success": True, "items": [], "nextCursor": ""})
        SMS(api_key).blacklist_list(destination_addr="")

        q = _query(responses.calls[0].request.url)
        assert q["destinationAddr"] == [""]

    @responses.activate
    def test_list_all_params(self, api_key):
        responses.add(responses.GET, BL_URL, json={"success": True, "items": [], "nextCursor": ""})
        SMS(api_key).blacklist_list(
            destination_addr="91000", number="99555", updated_since="2026-12-01T00:00:00Z",
            cursor="c1", limit=500,
        )
        q = _query(responses.calls[0].request.url)
        assert q == {
            "destinationAddr": ["91000"],
            "number": ["99555"],
            "updatedSince": ["2026-12-01T00:00:00Z"],
            "cursor": ["c1"],
            "limit": ["500"],
        }

    def test_list_limit_validation(self, api_key):
        sms = SMS(api_key)
        with pytest.raises(ValueError):
            sms.blacklist_list(limit=0)
        with pytest.raises(ValueError):
            sms.blacklist_list(limit=501)
        with pytest.raises(TypeError):
            sms.blacklist_list(limit="10")  # type: ignore[arg-type]
        with pytest.raises(TypeError):
            sms.blacklist_list(destination_addr=123)  # type: ignore[arg-type]

    @responses.activate
    def test_iter_follows_cursor(self, api_key):
        responses.add(responses.GET, BL_URL, json={"success": True, "items": [_item("1"), _item("2")],
                                                   "nextCursor": "p2"})
        responses.add(responses.GET, BL_URL, json={"success": True, "items": [_item("3", deleted=True)],
                                                   "nextCursor": ""})

        items = list(SMS(api_key).blacklist_iter(destination_addr="", limit=2))

        assert [i.number for i in items] == ["1", "2", "3"]
        assert items[2].deleted is True
        assert len(responses.calls) == 2
        q1 = _query(responses.calls[0].request.url)
        q2 = _query(responses.calls[1].request.url)
        assert "cursor" not in q1
        assert q2["cursor"] == ["p2"]
        assert q2["destinationAddr"] == [""]
        assert q2["limit"] == ["2"]


class TestBlacklistAdd:
    @responses.activate
    def test_add_success(self, api_key):
        responses.add(responses.POST, BL_URL, json=ADD_RESPONSE)
        result = SMS(api_key).blacklist_add(
            ["995555123456", BlacklistEntry("995555654321", "91000"), "x"]
        )

        assert isinstance(result, BlacklistUpdateResponse)
        assert [r.status for r in result.results] == ["added", "exists", "invalid"]
        assert result.results[1].destination_addr == "91000"
        assert result.results[2].error == "invalid number"

        req = responses.calls[0].request
        assert req.headers["X-Api-Key"] == api_key
        body = json.loads(req.body)
        assert "api_key" not in body
        assert body == {
            "entries": [
                {"number": "995555123456"},
                {"number": "995555654321", "destinationAddr": "91000"},
                {"number": "x"},
            ]
        }

    @responses.activate
    def test_add_default_destination_for_strings(self, api_key):
        responses.add(responses.POST, BL_URL, json=ADD_RESPONSE)
        SMS(api_key).blacklist_add(["995555123456", BlacklistEntry("995555654321")], destination_addr="91000")

        body = json.loads(responses.calls[0].request.body)
        assert body["entries"] == [
            {"number": "995555123456", "destinationAddr": "91000"},
            {"number": "995555654321"},
        ]

    def test_add_validation(self, api_key):
        sms = SMS(api_key)
        with pytest.raises(TypeError):
            sms.blacklist_add([])
        with pytest.raises(TypeError):
            sms.blacklist_add([123])  # type: ignore[list-item]
        with pytest.raises(ValueError, match="at most 1000"):
            sms.blacklist_add(["995555123456"] * 1001)
        sms_ok = sms._build_blacklist_entries_payload(["1"] * 1000, None, 1000)
        assert len(sms_ok["entries"]) == 1000


class TestBlacklistRemove:
    @responses.activate
    def test_remove_sends_json_body_on_delete(self, api_key):
        responses.add(responses.DELETE, BL_URL, json=REMOVE_RESPONSE)
        result = SMS(api_key).blacklist_remove(["995555123456"])

        assert result.results[0].status == "removed"
        req = responses.calls[0].request
        assert req.method == "DELETE"
        assert req.headers["X-Api-Key"] == api_key
        assert req.headers["Content-Type"] == "application/json"
        body = json.loads(req.body)
        assert body == {"entries": [{"number": "995555123456"}]}
        assert "api_key" not in _query(req.url)

    def test_remove_limit(self, api_key):
        with pytest.raises(ValueError, match="at most 100"):
            SMS(api_key).blacklist_remove(["995555123456"] * 101)

    @responses.activate
    def test_remove_daily_limit_error(self, api_key):
        responses.add(
            responses.DELETE, BL_URL,
            json={"errorCode": 117, "message": "Daily blacklist delete limit reached for this API key"},
            status=400,
        )
        with pytest.raises(GoSmsApiError) as exc_info:
            SMS(api_key).blacklist_remove(["995555123456"])
        assert exc_info.value.error_code == GoSmsErrorCode.BLACKLIST_DAILY_DELETE_LIMIT


# --- Async client -----------------------------------------------------------


class TestAsyncBlacklist:
    @pytest.mark.asyncio
    async def test_check(self, httpx_mock, api_key):
        httpx_mock.add_response(method="POST", url=f"{BL_URL}/check", json=CHECK_RESPONSE)
        async with AsyncSMS(api_key) as sms:
            result = await sms.blacklist_check(["995555123456", "abc"], destination_addr="91000")

        assert result.results[0].blocked is True
        req = httpx_mock.get_request()
        assert req.headers["X-Api-Key"] == api_key
        body = json.loads(req.content)
        assert body == {"numbers": ["995555123456", "abc"], "destinationAddr": "91000"}
        assert "api_key" not in req.url.params

    @pytest.mark.asyncio
    async def test_list_destination_tristate(self, httpx_mock, api_key):
        httpx_mock.add_response(method="GET", json={"success": True, "items": [], "nextCursor": ""})
        httpx_mock.add_response(method="GET", json={"success": True, "items": [], "nextCursor": ""})
        async with AsyncSMS(api_key) as sms:
            await sms.blacklist_list()
            await sms.blacklist_list(destination_addr="")

        r1, r2 = httpx_mock.get_requests()
        assert "destinationAddr" not in r1.url.params
        assert r2.url.params["destinationAddr"] == ""
        assert "destinationAddr=" in str(r2.url)
        for r in (r1, r2):
            assert r.method == "GET"
            assert r.headers["X-Api-Key"] == api_key
            assert "api_key" not in r.url.params

    @pytest.mark.asyncio
    async def test_iter_pagination(self, httpx_mock, api_key):
        httpx_mock.add_response(method="GET", json={"success": True, "items": [_item("1")], "nextCursor": "p2"})
        httpx_mock.add_response(method="GET", json={"success": True, "items": [_item("2")], "nextCursor": ""})
        async with AsyncSMS(api_key) as sms:
            numbers = [item.number async for item in sms.blacklist_iter(limit=1)]

        assert numbers == ["1", "2"]
        r1, r2 = httpx_mock.get_requests()
        assert "cursor" not in r1.url.params
        assert r2.url.params["cursor"] == "p2"

    @pytest.mark.asyncio
    async def test_add(self, httpx_mock, api_key):
        httpx_mock.add_response(method="POST", url=BL_URL, json=ADD_RESPONSE)
        async with AsyncSMS(api_key) as sms:
            result = await sms.blacklist_add(["995555123456", BlacklistEntry("995555654321", "91000")])

        assert result.results[0].status == "added"
        req = httpx_mock.get_request()
        assert req.headers["X-Api-Key"] == api_key
        body = json.loads(req.content)
        assert "api_key" not in body
        assert body["entries"][1] == {"number": "995555654321", "destinationAddr": "91000"}

    @pytest.mark.asyncio
    async def test_remove_sends_json_body_on_delete(self, httpx_mock, api_key):
        httpx_mock.add_response(method="DELETE", url=BL_URL, json=REMOVE_RESPONSE)
        async with AsyncSMS(api_key) as sms:
            result = await sms.blacklist_remove(["995555123456"])

        assert result.results[0].status == "removed"
        req = httpx_mock.get_request()
        assert req.method == "DELETE"
        assert req.headers["X-Api-Key"] == api_key
        assert json.loads(req.content) == {"entries": [{"number": "995555123456"}]}

    @pytest.mark.asyncio
    async def test_validation(self, api_key):
        async with AsyncSMS(api_key) as sms:
            with pytest.raises(ValueError):
                await sms.blacklist_check(["1"] * 1001)
            with pytest.raises(ValueError):
                await sms.blacklist_remove(["1"] * 101)
            with pytest.raises(ValueError):
                await sms.blacklist_list(limit=501)

    @pytest.mark.asyncio
    async def test_permission_error(self, httpx_mock, api_key):
        httpx_mock.add_response(
            method="POST", url=BL_URL, status_code=400,
            json={"errorCode": 119, "message": "API key lacks the blacklist write permission"},
        )
        async with AsyncSMS(api_key) as sms:
            with pytest.raises(GoSmsApiError) as exc_info:
                await sms.blacklist_add(["995555123456"])
        assert exc_info.value.error_code == 119


class TestExistingEndpointsUnchanged:
    @responses.activate
    def test_send_still_posts_api_key_in_body_without_header(self, api_key, mock_balance_response):
        responses.add(responses.POST, f"{BASE_URL}/sms-balance", json=mock_balance_response)
        SMS(api_key).balance()
        req = responses.calls[0].request
        assert json.loads(req.body)["api_key"] == api_key
        assert "X-Api-Key" not in req.headers


class TestUserAgent:
    UA_RE = r"^gosms-python/\d+\.\d+\.\d+\S* python/\d+\.\d+\.\d+\S*$"

    def _assert_ua(self, ua: str) -> None:
        import platform
        import re

        from gosms._base import _user_agent

        assert re.match(self.UA_RE, ua), ua
        assert ua == _user_agent()
        assert ua.endswith(f" python/{platform.python_version()}")

    @responses.activate
    def test_sync_balance_and_blacklist(self, api_key, mock_balance_response):
        responses.add(responses.POST, f"{BASE_URL}/sms-balance", json=mock_balance_response)
        responses.add(responses.POST, f"{BL_URL}/check", json=CHECK_RESPONSE)
        sms = SMS(api_key)
        sms.balance()
        sms.blacklist_check(["995555123456"])
        for call in responses.calls:
            self._assert_ua(call.request.headers["User-Agent"])

    @pytest.mark.asyncio
    async def test_async_balance_and_blacklist(self, httpx_mock, api_key, mock_balance_response):
        httpx_mock.add_response(url=f"{BASE_URL}/sms-balance", json=mock_balance_response)
        httpx_mock.add_response(method="DELETE", url=BL_URL, json=REMOVE_RESPONSE)
        async with AsyncSMS(api_key) as sms:
            await sms.balance()
            await sms.blacklist_remove(["995555123456"])
        for req in httpx_mock.get_requests():
            self._assert_ua(req.headers["User-Agent"])

    @pytest.mark.asyncio
    async def test_async_lazy_client_has_ua(self, httpx_mock, api_key, mock_balance_response):
        httpx_mock.add_response(url=f"{BASE_URL}/sms-balance", json=mock_balance_response)
        sms = AsyncSMS(api_key)  # no context manager -> _get_client path
        await sms.balance()
        await sms.close()
        self._assert_ua(httpx_mock.get_request().headers["User-Agent"])

    def test_version_matches_package(self):
        import gosms
        from gosms._base import _user_agent

        assert _user_agent().startswith(f"gosms-python/{gosms.__version__} ")


class TestSequenceInputs:
    @responses.activate
    def test_userlist_and_generic_sequences_accepted(self, api_key):
        from collections import UserList

        responses.add(responses.POST, f"{BL_URL}/check", json=CHECK_RESPONSE)
        responses.add(responses.POST, BL_URL, json=ADD_RESPONSE)
        responses.add(responses.DELETE, BL_URL, json=REMOVE_RESPONSE)
        sms = SMS(api_key)

        sms.blacklist_check(UserList(["995555123456"]))
        sms.blacklist_add(UserList(["995555123456", BlacklistEntry("995555654321", "91000")]))
        sms.blacklist_remove(("995555123456",))

        bodies = [json.loads(c.request.body) for c in responses.calls]
        assert bodies[0] == {"numbers": ["995555123456"]}
        assert bodies[1]["entries"][1] == {"number": "995555654321", "destinationAddr": "91000"}
        assert bodies[2] == {"entries": [{"number": "995555123456"}]}

    @pytest.mark.parametrize("bad", ["995555123456", b"995555123456", bytearray(b"1"), {"995555123456"}, None])
    def test_str_bytes_and_non_sequences_rejected(self, api_key, bad):
        sms = SMS(api_key)
        with pytest.raises(TypeError):
            sms.blacklist_check(bad)  # type: ignore[arg-type]
        with pytest.raises(TypeError):
            sms.blacklist_add(bad)  # type: ignore[arg-type]
        with pytest.raises(TypeError):
            sms.blacklist_remove(bad)  # type: ignore[arg-type]

    @pytest.mark.asyncio
    async def test_async_userlist_accepted(self, httpx_mock, api_key):
        from collections import UserList

        httpx_mock.add_response(method="POST", url=f"{BL_URL}/check", json=CHECK_RESPONSE)
        async with AsyncSMS(api_key) as sms:
            await sms.blacklist_check(UserList(["995555123456"]))
            with pytest.raises(TypeError):
                await sms.blacklist_check("995555123456")  # type: ignore[arg-type]
        assert json.loads(httpx_mock.get_request().content) == {"numbers": ["995555123456"]}
