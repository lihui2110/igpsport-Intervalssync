from __future__ import annotations

import json

import pytest

from intervalssync.xoss import mcp


class FakeHttpResponse:
    def __init__(self, payload, *, status_code=200, headers=None, sse=False):
        self.status_code = status_code
        self._payload = payload
        self.headers = headers or {}
        if sse:
            body = "event: message\ndata: " + json.dumps(payload) + "\n\n"
            self.text = body
            self.headers["Content-Type"] = "text/event-stream"
            self.content = body.encode()
        else:
            self.text = json.dumps(payload) if payload is not None else ""
            self.headers.setdefault("Content-Type", "application/json")
            self.content = self.text.encode()

    def json(self):
        if self._payload is None:
            raise ValueError("no payload")
        return self._payload


class FakeSession:
    def __init__(self):
        self.token = "token-1"
        self.refresh_calls = 0

    def ensure_access_token(self):
        return self.token

    def refresh(self):
        self.refresh_calls += 1
        self.token = "token-2"
        return self.token


def _tools():
    return [
        {
            "name": "list_my_workouts",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "start_timestamp": {"type": "number"},
                    "end_timestamp": {"type": "number"},
                    "limit": {"type": "number"},
                    "offset": {"type": "number"},
                },
            },
        },
        {
            "name": "get_my_workout",
            "inputSchema": {
                "type": "object",
                "properties": {"id": {"type": "number"}},
            },
        },
        {
            "name": "get_my_workout_stream",
            "inputSchema": {
                "type": "object",
                "properties": {"workout_id": {"type": "number"}},
            },
        },
    ]


def _result(payload, **kwargs):
    return FakeHttpResponse(payload, **kwargs)


def test_initialize_sets_session_header_and_notifies(monkeypatch):
    requests = []

    def fake_post(url, **kwargs):
        payload = kwargs["json"]
        requests.append((url, payload, kwargs["headers"]))
        if payload["method"] == "initialize":
            return _result(
                {
                    "jsonrpc": "2.0",
                    "id": payload["id"],
                    "result": {
                        "protocolVersion": "2025-06-18",
                        "capabilities": {"tools": {}},
                        "serverInfo": {"name": "xoss"},
                    },
                },
                headers={"Mcp-Session-Id": "session-123"},
            )
        if payload["method"] == "notifications/initialized":
            return FakeHttpResponse(None, status_code=202)
        raise AssertionError(payload["method"])

    monkeypatch.setattr(mcp.requests, "post", fake_post)
    client = mcp.XossMcpClient(FakeSession())
    result = client.initialize()

    assert result["protocolVersion"] == "2025-06-18"
    assert client.session_id == "session-123"
    assert [item[1]["method"] for item in requests] == [
        "initialize",
        "notifications/initialized",
    ]
    assert requests[0][2]["Authorization"] == "Bearer token-1"
    assert requests[1][2]["Mcp-Session-Id"] == "session-123"
    assert requests[1][2]["MCP-Protocol-Version"] == "2025-06-18"


def test_list_tools_and_call_tool_use_discovered_argument_names(monkeypatch):
    requests = []

    def fake_post(url, **kwargs):
        payload = kwargs["json"]
        requests.append(payload)
        method = payload["method"]
        if method == "initialize":
            return _result(
                {
                    "jsonrpc": "2.0",
                    "id": payload["id"],
                    "result": {"protocolVersion": "2025-06-18"},
                }
            )
        if method == "notifications/initialized":
            return FakeHttpResponse(None, status_code=202)
        if method == "tools/list":
            return _result(
                {
                    "jsonrpc": "2.0",
                    "id": payload["id"],
                    "result": {"tools": _tools()},
                }
            )
        if method == "tools/call":
            return _result(
                {
                    "jsonrpc": "2.0",
                    "id": payload["id"],
                    "result": {
                        "structuredContent": {"results": []},
                        "isError": False,
                    },
                }
            )
        raise AssertionError(method)

    monkeypatch.setattr(mcp.requests, "post", fake_post)
    client = mcp.XossMcpClient(FakeSession())
    result = client.list_workouts(
        start_timestamp=1000,
        end_timestamp=2000,
        limit=10,
        offset=0,
    )
    assert mcp.extract_payload(result) == {"results": []}
    call = next(item for item in requests if item["method"] == "tools/call")
    assert call["params"]["name"] == "list_my_workouts"
    assert call["params"]["arguments"] == {
        "start_timestamp": 1000,
        "end_timestamp": 2000,
        "limit": 10,
        "offset": 0,
    }

    client.get_workout(7)
    client.get_workout_stream(7)
    calls = [
        item
        for item in requests
        if item["method"] == "tools/call" and item["params"]["name"] != "list_my_workouts"
    ]
    assert calls[-2]["params"]["arguments"] == {"id": 7}
    assert calls[-1]["params"]["arguments"] == {"workout_id": 7}


def test_sse_response_is_parsed(monkeypatch):
    def fake_post(url, **kwargs):
        payload = kwargs["json"]
        if payload["method"] == "initialize":
            return _result(
                {
                    "jsonrpc": "2.0",
                    "id": payload["id"],
                    "result": {"protocolVersion": "2025-06-18"},
                },
                sse=True,
            )
        return FakeHttpResponse(None, status_code=202)

    monkeypatch.setattr(mcp.requests, "post", fake_post)
    client = mcp.XossMcpClient(FakeSession())
    assert client.initialize()["protocolVersion"] == "2025-06-18"


def test_401_refreshes_once_and_retries(monkeypatch):
    calls = []
    tool_calls = {"count": 0}

    def fake_post(url, **kwargs):
        payload = kwargs["json"]
        calls.append(kwargs["headers"]["Authorization"])
        method = payload["method"]
        if method == "notifications/initialized":
            return FakeHttpResponse(None, status_code=202)
        if method == "initialize":
            return _result(
                {
                    "jsonrpc": "2.0",
                    "id": payload["id"],
                    "result": {"protocolVersion": "2025-06-18"},
                }
            )
        if method == "tools/call":
            tool_calls["count"] += 1
            if tool_calls["count"] == 1:
                return FakeHttpResponse({"error": "expired"}, status_code=401)
            return _result(
                {
                    "jsonrpc": "2.0",
                    "id": payload["id"],
                    "result": {"structuredContent": {"ok": True}},
                }
            )
        raise AssertionError(method)

    monkeypatch.setattr(mcp.requests, "post", fake_post)
    session = FakeSession()
    client = mcp.XossMcpClient(session)
    result = client.call_tool("get_my_athlete_info", {})
    assert result["structuredContent"] == {"ok": True}
    assert session.refresh_calls == 1
    assert calls[0] == "Bearer token-1"
    assert calls[-1] == "Bearer token-2"


def test_tool_error_is_raised(monkeypatch):
    def fake_post(url, **kwargs):
        payload = kwargs["json"]
        if payload["method"] == "notifications/initialized":
            return FakeHttpResponse(None, status_code=202)
        if payload["method"] == "tools/call":
            return _result(
                {
                    "jsonrpc": "2.0",
                    "id": payload["id"],
                    "result": {
                        "content": [{"type": "text", "text": "denied"}],
                        "isError": True,
                    },
                }
            )
        return _result(
            {
                "jsonrpc": "2.0",
                "id": payload["id"],
                "result": {"protocolVersion": "2025-06-18"},
            }
        )

    monkeypatch.setattr(mcp.requests, "post", fake_post)
    client = mcp.XossMcpClient(FakeSession())
    with pytest.raises(mcp.XossMcpError, match="denied"):
        client.call_tool("get_my_athlete_info", {})


def test_extract_payload_prefers_structured_content_and_json_text():
    assert mcp.extract_payload({"structuredContent": {"a": 1}}) == {"a": 1}
    assert mcp.extract_payload(
        {"content": [{"type": "text", "text": json.dumps({"b": 2})}]}
    ) == {"b": 2}
    assert mcp.extract_payload(
        {"content": [{"type": "text", "text": "plain"}]}
    ) == "plain"
