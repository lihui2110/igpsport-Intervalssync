"""XOSS official MCP OAuth client (public native client + PKCE).

Docs: https://developer.imxingzhe.com/docs/mcp/mcp-user-guide/
Metadata:
  https://www.imxingzhe.com/.well-known/oauth-protected-resource/mcp/v1/
  https://www.imxingzhe.com/.well-known/oauth-authorization-server/mcp/oauth

The authorization server advertises ``token_endpoint_auth_methods_supported:
["none"]`` and ``code_challenge_methods_supported: ["S256"]``. That makes it a
public native client: only the client id (not a secret) and a per-flow PKCE
verifier are needed. The standard REST OAuth client_secret is deliberately not
used or stored.
"""

from __future__ import annotations

import base64
import hashlib
import secrets
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable
from urllib.parse import urlencode

import requests

AUTHORIZATION_ENDPOINT = "https://www.imxingzhe.com/mcp/oauth/authorize/"
TOKEN_ENDPOINT = "https://www.imxingzhe.com/mcp/oauth/token/"
REGISTRATION_ENDPOINT = "https://www.imxingzhe.com/mcp/oauth/register/"
REVOCATION_ENDPOINT = "https://www.imxingzhe.com/mcp/oauth/revoke/"
MCP_RESOURCE = "https://www.imxingzhe.com/mcp/v1/"
MCP_ENDPOINT = "https://www.imxingzhe.com/mcp/v1/"
CLIENT_NAME = "iGPSPORT同步助手"
DEFAULT_SCOPE = "mcp:read"
TOKEN_REFRESH_SKEW_SECONDS = 60


class XossOAuthError(RuntimeError):
    """A user-presentable official OAuth error."""


def _error_message(response: requests.Response) -> str:
    try:
        data = response.json()
    except ValueError:
        data = None
    if isinstance(data, dict):
        error = data.get("error")
        description = data.get("error_description") or data.get("message")
        if error and description:
            return f"{error}: {description}"
        if error:
            return str(error)
        if description:
            return str(description)
    text = (response.text or "").strip()
    return text[:500] or f"HTTP {response.status_code}"


def _parse_expires_at(data: dict[str, Any], now: float) -> float | None:
    raw = data.get("expires_in")
    if raw is not None:
        try:
            return now + float(raw)
        except (TypeError, ValueError):
            pass
    raw = data.get("expires_at")
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        return float(raw)
    if isinstance(raw, str):
        try:
            return datetime.fromisoformat(raw.replace("Z", "+00:00")).timestamp()
        except ValueError:
            return None
    return None


@dataclass(frozen=True)
class XossOAuthClient:
    client_id: str
    redirect_uri: str
    client_name: str = CLIENT_NAME
    scope: str = DEFAULT_SCOPE
    resource: str = MCP_RESOURCE
    authorization_endpoint: str = AUTHORIZATION_ENDPOINT
    token_endpoint: str = TOKEN_ENDPOINT
    revocation_endpoint: str = REVOCATION_ENDPOINT
    registration_endpoint: str = REGISTRATION_ENDPOINT


@dataclass
class XossTokenSet:
    access_token: str
    refresh_token: str | None = None
    token_type: str = "Bearer"
    scope: str = ""
    expires_in: float | None = None
    expires_at: float | None = None

    @classmethod
    def from_response(
        cls,
        data: dict[str, Any],
        *,
        now: float | None = None,
    ) -> "XossTokenSet":
        access = data.get("access_token")
        if not isinstance(access, str) or not access:
            raise XossOAuthError("行者授权服务器未返回 access_token。")
        now = time.time() if now is None else now
        expires = _parse_expires_at(data, now)
        try:
            expires_in = (
                float(data["expires_in"])
                if data.get("expires_in") is not None
                else None
            )
        except (TypeError, ValueError):
            expires_in = None
        return cls(
            access_token=access,
            refresh_token=_str_or_none(data.get("refresh_token")),
            token_type=str(data.get("token_type") or "Bearer"),
            scope=str(data.get("scope") or ""),
            expires_in=expires_in,
            expires_at=expires,
        )


def _str_or_none(value: Any) -> str | None:
    if isinstance(value, str) and value:
        return value
    return None


def build_pkce() -> tuple[str, str]:
    """Return ``(code_verifier, code_challenge)`` using S256."""

    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def register_client(
    redirect_uri: str,
    *,
    client_name: str = CLIENT_NAME,
    scope: str = DEFAULT_SCOPE,
    timeout: float = 30,
) -> XossOAuthClient:
    """Dynamically register a public native OAuth client.

    The redirect URI must be HTTPS or a loopback HTTP URI. The app uses a
    loopback listener bound to 127.0.0.1; no client secret is requested.
    """

    response = requests.post(
        REGISTRATION_ENDPOINT,
        json={
            "client_name": client_name,
            "redirect_uris": [redirect_uri],
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "token_endpoint_auth_method": "none",
            "scope": scope,
        },
        headers={"Accept": "application/json"},
        timeout=timeout,
    )
    if response.status_code not in (200, 201):
        raise XossOAuthError(
            "行者 OAuth 客户端注册失败：" + _error_message(response)
        )
    try:
        data = response.json()
    except ValueError as exc:
        raise XossOAuthError("行者 OAuth 客户端注册返回无效 JSON。") from exc
    client_id = data.get("client_id") if isinstance(data, dict) else None
    if not isinstance(client_id, str) or not client_id:
        raise XossOAuthError("行者 OAuth 客户端注册未返回 client_id。")
    return XossOAuthClient(
        client_id=client_id,
        redirect_uri=redirect_uri,
        client_name=client_name,
        scope=scope,
    )


def authorization_url(
    client: XossOAuthClient,
    *,
    state: str,
    code_verifier: str,
) -> str:
    """Build the official authorization URL for the PKCE flow."""

    digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    query = urlencode(
        {
            "response_type": "code",
            "client_id": client.client_id,
            "redirect_uri": client.redirect_uri,
            "scope": client.scope,
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "resource": client.resource,
        }
    )
    return f"{client.authorization_endpoint}?{query}"


def exchange_code(
    client: XossOAuthClient,
    *,
    code: str,
    code_verifier: str,
    timeout: float = 30,
) -> XossTokenSet:
    """Exchange an authorization code using PKCE and the public client id."""

    response = requests.post(
        client.token_endpoint,
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": client.redirect_uri,
            "client_id": client.client_id,
            "code_verifier": code_verifier,
            "resource": client.resource,
        },
        headers={"Accept": "application/json"},
        timeout=timeout,
    )
    if response.status_code not in (200, 201):
        raise XossOAuthError(
            "行者授权码交换失败：" + _error_message(response)
        )
    try:
        data = response.json()
    except ValueError as exc:
        raise XossOAuthError("行者 token 接口返回无效 JSON。") from exc
    if not isinstance(data, dict):
        raise XossOAuthError("行者 token 接口返回格式无效。")
    return XossTokenSet.from_response(data)


def refresh_access_token(
    client_id: str,
    refresh_token: str,
    *,
    resource: str = MCP_RESOURCE,
    timeout: float = 30,
) -> XossTokenSet:
    """Refresh an access token using the public client id."""

    response = requests.post(
        TOKEN_ENDPOINT,
        data={
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
            "client_id": client_id,
            "resource": resource,
        },
        headers={"Accept": "application/json"},
        timeout=timeout,
    )
    if response.status_code not in (200, 201):
        raise XossOAuthError("行者 token 刷新失败：" + _error_message(response))
    try:
        data = response.json()
    except ValueError as exc:
        raise XossOAuthError("行者 token 刷新返回无效 JSON。") from exc
    if not isinstance(data, dict):
        raise XossOAuthError("行者 token 刷新返回格式无效。")
    return XossTokenSet.from_response(data)


def revoke_token(
    client_id: str,
    token: str,
    *,
    token_type_hint: str = "refresh_token",
    timeout: float = 30,
) -> None:
    """Revoke a token at the official revocation endpoint."""

    response = requests.post(
        REVOCATION_ENDPOINT,
        data={
            "token": token,
            "token_type_hint": token_type_hint,
            "client_id": client_id,
        },
        headers={"Accept": "application/json"},
        timeout=timeout,
    )
    if response.status_code >= 400:
        raise XossOAuthError("行者解除授权失败：" + _error_message(response))


@dataclass
class XossSession:
    """Synchronous token session used by the sync worker.

    The callback is invoked immediately after a refresh so a rotated refresh
    token is persisted to the OS vault before further network work.
    """

    client_id: str
    access_token: str = ""
    refresh_token: str | None = None
    expires_at: float | None = None
    token_type: str = "Bearer"
    on_tokens_changed: Callable[["XossSession"], None] | None = None
    _last_refresh: float = field(default=0.0, repr=False)

    def is_expired(self, *, now: float | None = None, skew: float = 0) -> bool:
        if not self.access_token:
            return True
        if self.expires_at is None:
            return False
        current = time.time() if now is None else now
        return current + skew >= self.expires_at

    def ensure_access_token(self) -> str:
        if self.is_expired(skew=TOKEN_REFRESH_SKEW_SECONDS):
            self.refresh()
        return self.access_token

    def refresh(self) -> str:
        if not self.refresh_token:
            raise XossOAuthError("行者授权已过期，请重新连接行者账号。")
        tokens = refresh_access_token(
            self.client_id,
            self.refresh_token,
            resource=MCP_RESOURCE,
        )
        self.access_token = tokens.access_token
        if tokens.refresh_token:
            self.refresh_token = tokens.refresh_token
        self.expires_at = tokens.expires_at
        self.token_type = tokens.token_type or "Bearer"
        self._last_refresh = time.time()
        if self.on_tokens_changed is not None:
            self.on_tokens_changed(self)
        return self.access_token


def session_from_storage(
    *,
    client_id: str,
    access_token: str,
    refresh_token: str | None,
    expires_at: str | None,
) -> XossSession:
    """Build a session from the strings kept in secure storage."""

    expiry: float | None = None
    if expires_at:
        try:
            expiry = float(expires_at)
        except ValueError:
            expiry = None
    return XossSession(
        client_id=client_id,
        access_token=access_token,
        refresh_token=refresh_token,
        expires_at=expiry,
    )


def tokens_for_storage(session: XossSession) -> dict[str, str]:
    """Return only the strings that should be persisted in the OS vault."""

    values = {
        "client_id": session.client_id,
        "access_token": session.access_token,
        "refresh_token": session.refresh_token or "",
        "expires_at": (
            str(session.expires_at) if session.expires_at is not None else ""
        ),
    }
    return {key: value for key, value in values.items() if value}


def new_state() -> str:
    return secrets.token_urlsafe(32)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()
