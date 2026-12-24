"""Minimal official XOSS MCP client (Streamable HTTP + JSON-RPC 2.0).

Endpoint: https://www.imxingzhe.com/mcp/v1/
The client uses the official OAuth bearer token and discovers tools through
``tools/list``. It deliberately does not call undocumented web endpoints.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

import requests

from .oauth import MCP_ENDPOINT, XossOAuthError, XossSession

PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
CLIENT_NAME = "iGPSPORT同步助手"
CLIENT_VERSION = "1.2.0"


class XossMcpError(RuntimeError):
    """An official MCP transport/tool error."""


@dataclass
class _McpResponse:
    data: Any
    headers: dict[str, str]
    status_code: int


def _error_text(data: Any) -> str:
    if isinstance(data, dict):
        error = data.get("error")
        if isinstance(error, dict):
            message = error.get("message") or error.get("code")
            if message is not None:
                return str(message)
        message = data.get("message")
        if message:
            return str(message)
    return "未知错误"


class XossMcpClient:
    def __init__(
        self,
        session: XossSession,
        *,
        endpoint: str = MCP_ENDPOINT,
        timeout: float = 45,
    ) -> None:
        self.session = session
        self.endpoint = endpoint
        self.timeout = timeout
        self.session_id: str | None = None
        self.protocol_version: str = PROTOCOL_VERSIONS[0]
        self._request_id = 0
        self._initialized = False
        self._tools: list[dict[str, Any]] | None = None

    # ------------------------------------------------------------------ #
    # JSON-RPC transport
    # ------------------------------------------------------------------ #
    def _next_id(self) -> int:
        self._request_id += 1
        return self._request_id

    def _headers(self) -> dict[str, str]:
        token = self.session.ensure_access_token()
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        if self.session_id:
            headers["Mcp-Session-Id"] = self.session_id
        if self._initialized:
            headers["MCP-Protocol-Version"] = self.protocol_version
        return headers

    def _post(
        self,
        payload: dict[str, Any],
        *,
        expect_response: bool = True,
        allow_retry: bool = True,
    ) -> _McpResponse:
        headers = self._headers()
        response = requests.post(
            self.endpoint,
            headers=headers,
            json=payload,
            timeout=self.timeout,
        )
        if response.status_code == 401 and allow_retry:
            try:
                self.session.refresh()
            except XossOAuthError as exc:
                raise XossMcpError(str(exc)) from exc
            return self._post(
                payload,
                expect_response=expect_response,
                allow_retry=False,
            )
        if response.status_code >= 400:
            text = (response.text or "").strip()
            raise XossMcpError(
                f"行者 MCP HTTP {response.status_code}: {text[:500]}"
            )
        session_id = response.headers.get("Mcp-Session-Id")
        if session_id:
            self.session_id = session_id
        if not expect_response:
            return _McpResponse(None, dict(response.headers), response.status_code)
        content_type = (response.headers.get("Content-Type") or "").lower()
        try:
            if "text/event-stream" in content_type:
                data = self._parse_sse(response.text)
            else:
                data = response.json() if response.content else None
        except ValueError as exc:
            raise XossMcpError("行者 MCP 返回了无效的 JSON/SSE。") from exc
        if not isinstance(data, dict):
            raise XossMcpError("行者 MCP 返回格式无效。")
        return _McpResponse(data, dict(response.headers), response.status_code)

    @staticmethod
    def _parse_sse(text: str) -> Any:
        """Return the last JSON-RPC message in a Streamable HTTP SSE body."""

        messages: list[Any] = []
        data_lines: list[str] = []
        for line in text.splitlines():
            if line.startswith("data:"):
                data_lines.append(line[5:].lstrip())
            elif line.strip() == "":
                if data_lines:
                    raw = "\n".join(data_lines)
                    data_lines.clear()
                    try:
                        messages.append(json.loads(raw))
                    except ValueError:
                        continue
        if data_lines:
            try:
                messages.append(json.loads("\n".join(data_lines)))
            except ValueError:
                pass
        responses = [
            message
            for message in messages
            if isinstance(message, dict)
            and ("result" in message or "error" in message)
            and "id" in message
        ]
        if responses:
            return responses[-1]
        if messages:
            return messages[-1]
        raise ValueError("empty SSE response")

    def _request(
        self,
        method: str,
        params: dict[str, Any] | None = None,
        *,
        allow_retry: bool = True,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "jsonrpc": "2.0",
            "id": self._next_id(),
            "method": method,
        }
        if params is not None:
            payload["params"] = params
        response = self._post(payload, allow_retry=allow_retry)
        data = response.data
        if "error" in data:
            raise XossMcpError(
                f"行者 MCP {method} 失败：{_error_text(data)}"
            )
        result = data.get("result")
        if not isinstance(result, dict):
            raise XossMcpError(f"行者 MCP {method} 返回缺少 result。")
        return result

    def _notify(self, method: str, params: dict[str, Any] | None = None) -> None:
        payload: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            payload["params"] = params
        self._post(payload, expect_response=False)

    # ------------------------------------------------------------------ #
    # MCP lifecycle
    # ------------------------------------------------------------------ #
    def initialize(self) -> dict[str, Any]:
        if self._initialized:
            return {"protocolVersion": self.protocol_version}
        last_error: Exception | None = None
        for version in PROTOCOL_VERSIONS:
            self.protocol_version = version
            try:
                result = self._request(
                    "initialize",
                    {
                        "protocolVersion": version,
                        "capabilities": {},
                        "clientInfo": {
                            "name": CLIENT_NAME,
                            "version": CLIENT_VERSION,
                        },
                    },
                    allow_retry=False,
                )
            except XossMcpError as exc:
                last_error = exc
                # An unsupported protocol version is the only error we retry.
                if "protocol" not in str(exc).lower() and "version" not in str(exc).lower():
                    raise
                continue
            self._initialized = True
            self._notify("notifications/initialized")
            return result
        raise XossMcpError(
            "行者 MCP 协议版本协商失败：" + (str(last_error) if last_error else "未知错误")
        )

    def _ensure_initialized(self) -> None:
        if not self._initialized:
            self.initialize()

    def list_tools(self) -> list[dict[str, Any]]:
        self._ensure_initialized()
        if self._tools is not None:
            return self._tools
        result = self._request("tools/list", {})
        tools = result.get("tools")
        if not isinstance(tools, list):
            raise XossMcpError("行者 MCP tools/list 未返回工具列表。")
        self._tools = [tool for tool in tools if isinstance(tool, dict)]
        return self._tools

    def tool_schema(self, name: str) -> dict[str, Any] | None:
        for tool in self.list_tools():
            if tool.get("name") == name:
                schema = tool.get("inputSchema")
                return schema if isinstance(schema, dict) else {}
        return None

    def _schema_properties(self, name: str) -> set[str]:
        schema = self.tool_schema(name) or {}
        properties = schema.get("properties")
        if isinstance(properties, dict):
            return set(properties)
        return set()

    def _pick(self, name: str, candidates: tuple[str, ...]) -> str | None:
        properties = self._schema_properties(name)
        for candidate in candidates:
            if candidate in properties:
                return candidate
        return None

    def _workout_id_args(self, name: str, workout_id: Any) -> dict[str, Any]:
        key = self._pick(
            name,
            ("workout_id", "workoutId", "id", "workout"),
        )
        return {key or "workout_id": workout_id}

    def list_workouts(
        self,
        *,
        start_timestamp: int,
        end_timestamp: int,
        limit: int = 10,
        offset: int = 0,
    ) -> Any:
        """Call the official ``list_my_workouts`` tool (timestamps in ms)."""

        name = "list_my_workouts"
        args: dict[str, Any] = {
            self._pick(name, ("start_timestamp", "startTimestamp", "start")) or "start_timestamp": start_timestamp,
            self._pick(name, ("end_timestamp", "endTimestamp", "end")) or "end_timestamp": end_timestamp,
            self._pick(name, ("limit", "page_size")) or "limit": limit,
            self._pick(name, ("offset", "skip")) or "offset": offset,
        }
        return self.call_tool(name, args)

    def get_workout(self, workout_id: Any) -> Any:
        name = "get_my_workout"
        return self.call_tool(name, self._workout_id_args(name, workout_id))

    def get_workout_stream(self, workout_id: Any) -> Any:
        name = "get_my_workout_stream"
        return self.call_tool(name, self._workout_id_args(name, workout_id))

    def get_athlete_info(self) -> Any:
        return self.call_tool("get_my_athlete_info", {})

    def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        self._ensure_initialized()
        result = self._request(
            "tools/call",
            {"name": name, "arguments": arguments},
        )
        if result.get("isError"):
            raise XossMcpError(
                f"行者 MCP 工具 {name} 失败：{payload_text(result)}"
            )
        return result


def extract_payload(result: Any) -> Any:
    """Extract JSON or text from an MCP tool result.

    MCP servers may return ``structuredContent``, a JSON string in a text
    content item, or plain text. We prefer structured data and fall back to
    the text without inventing fields.
    """

    if isinstance(result, dict):
        structured = result.get("structuredContent")
        if isinstance(structured, (dict, list)):
            return structured
        content = result.get("content")
        if isinstance(content, list):
            texts: list[str] = []
            for item in content:
                if isinstance(item, dict) and item.get("type") == "text":
                    value = item.get("text")
                    if isinstance(value, str):
                        texts.append(value)
            if texts:
                text = "\n".join(texts).strip()
                try:
                    return json.loads(text)
                except ValueError:
                    return text
        if "data" in result and isinstance(result["data"], (dict, list)):
            return result["data"]
        return result
    if isinstance(result, list):
        return result
    if isinstance(result, str):
        try:
            return json.loads(result)
        except ValueError:
            return result
    return result


def payload_text(result: Any) -> str:
    payload = extract_payload(result)
    if isinstance(payload, str):
        return payload
    try:
        return json.dumps(payload, ensure_ascii=False)
    except (TypeError, ValueError):
        return str(payload)
