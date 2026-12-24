"""XOSS mobile OAuth flow: loopback listener + PKCE + OS-vault tokens.

The app opens the official XOSS authorization page and receives the one-time
code on ``http://127.0.0.1:<port>/callback``. The public client id was obtained
through dynamic client registration; there is no client secret to embed.
"""

from __future__ import annotations

import asyncio
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Awaitable, Callable
from urllib.parse import parse_qs, urlparse

from ..xoss.oauth import (
    XossOAuthClient,
    XossOAuthError,
    XossSession,
    XossTokenSet,
    authorization_url,
    build_pkce,
    exchange_code as oauth_exchange_code,
    new_state,
    register_client,
    revoke_token,
    session_from_storage,
)
from . import secrets as secrets_module


class XossAuthError(RuntimeError):
    """A user-presentable XOSS authorization/connection error."""


class XossOAuthFlow:
    """One browser round-trip with a local loopback callback server."""

    def __init__(
        self,
        *,
        host: str = "127.0.0.1",
        timeout: float = 180,
        register: Callable[[str], XossOAuthClient] | None = None,
    ) -> None:
        self.host = host
        self.timeout = timeout
        self._register = register or register_client
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._event = threading.Event()
        self._lock = threading.Lock()
        self._result: dict[str, str] | None = None
        self._state: str | None = None
        self._verifier: str | None = None
        self.client: XossOAuthClient | None = None
        self.redirect_uri: str | None = None
        self.authorization_url: str | None = None

    def start(self) -> str:
        if self.authorization_url:
            return self.authorization_url
        flow = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802 - http.server API
                flow._handle_request(self)

            def log_message(self, format, *args) -> None:  # noqa: A002
                return None

        self._server = ThreadingHTTPServer((self.host, 0), Handler)
        self._server.daemon_threads = True
        port = self._server.server_address[1]
        self.redirect_uri = f"http://{self.host}:{port}/callback"
        self._thread = threading.Thread(
            target=self._server.serve_forever,
            kwargs={"poll_interval": 0.1},
            name="xoss-oauth-callback",
            daemon=True,
        )
        self._thread.start()
        try:
            self.client = self._register(self.redirect_uri)
            self._state = new_state()
            verifier, _challenge = build_pkce()
            self._verifier = verifier
            self.authorization_url = authorization_url(
                self.client,
                state=self._state,
                code_verifier=verifier,
            )
        except Exception:
            self.close()
            raise
        return self.authorization_url

    def _respond(self, handler: BaseHTTPRequestHandler, status: int, body: str) -> None:
        payload = body.encode("utf-8")
        handler.send_response(status)
        handler.send_header("Content-Type", "text/html; charset=utf-8")
        handler.send_header("Content-Length", str(len(payload)))
        handler.send_header("Cache-Control", "no-store")
        handler.end_headers()
        handler.wfile.write(payload)

    def _handle_request(self, handler: BaseHTTPRequestHandler) -> None:
        parsed = urlparse(handler.path)
        if parsed.path != "/callback":
            self._respond(handler, 404, "Not found")
            return
        query = parse_qs(parsed.query)
        error = (query.get("error") or [""])[0]
        description = (query.get("error_description") or [""])[0]
        state = (query.get("state") or [""])[0]
        code = (query.get("code") or [""])[0]
        with self._lock:
            if self._event.is_set():
                self._respond(handler, 200, "<h1>已处理</h1>")
                return
            if error:
                self._result = {
                    "error": description or error,
                }
                self._event.set()
                self._respond(
                    handler,
                    400,
                    "<h1>行者授权失败</h1><p>请返回应用查看错误信息并重试。</p>",
                )
                return
            if not self._state or state != self._state:
                self._result = {"error": "state 校验失败，请重新发起授权。"}
                self._event.set()
                self._respond(handler, 400, "<h1>授权校验失败</h1>")
                return
            if not code:
                self._result = {"error": "行者未返回授权码。"}
                self._event.set()
                self._respond(handler, 400, "<h1>授权失败</h1>")
                return
            self._result = {"code": code}
            self._event.set()
        self._respond(
            handler,
            200,
            "<!doctype html><meta charset='utf-8'>"
            "<h1>行者授权成功</h1><p>请返回 iGPSPORT同步助手。</p>",
        )

    def wait_for_code(self, timeout: float | None = None) -> str:
        if not self._event.wait(self.timeout if timeout is None else timeout):
            raise XossAuthError("行者授权超时，请重试。")
        result = self._result or {}
        if result.get("error"):
            raise XossAuthError(str(result["error"]))
        code = result.get("code")
        if not code:
            raise XossAuthError("行者未返回授权码。")
        return code

    def exchange_code(self, code: str) -> XossTokenSet:
        if self.client is None or self._verifier is None:
            raise XossAuthError("行者授权流程尚未开始。")
        return oauth_exchange_code(
            self.client,
            code=code,
            code_verifier=self._verifier,
        )

    def close(self) -> None:
        server = self._server
        self._server = None
        if server is not None:
            try:
                server.shutdown()
            finally:
                server.server_close()
        thread = self._thread
        self._thread = None
        if thread is not None and thread.is_alive():
            thread.join(timeout=2)


# --------------------------------------------------------------------------- #
# Async bridge used by the settings screen
# --------------------------------------------------------------------------- #
async def save_xoss_session(
    store: secrets_module.SecretStore,
    session: XossSession,
) -> None:
    await store.set(secrets_module.XOSS_CLIENT_ID, session.client_id)
    await store.set(secrets_module.XOSS_ACCESS_TOKEN, session.access_token)
    if session.refresh_token:
        await store.set(secrets_module.XOSS_REFRESH_TOKEN, session.refresh_token)
    else:
        await store.delete(secrets_module.XOSS_REFRESH_TOKEN)
    if session.expires_at is not None:
        await store.set(
            secrets_module.XOSS_TOKEN_EXPIRES_AT,
            str(session.expires_at),
        )
    else:
        await store.delete(secrets_module.XOSS_TOKEN_EXPIRES_AT)


async def load_xoss_session(
    store: secrets_module.SecretStore,
) -> XossSession | None:
    client_id = await store.get(secrets_module.XOSS_CLIENT_ID)
    access = await store.get(secrets_module.XOSS_ACCESS_TOKEN)
    refresh = await store.get(secrets_module.XOSS_REFRESH_TOKEN)
    expires = await store.get(secrets_module.XOSS_TOKEN_EXPIRES_AT)
    if not client_id or not (access or refresh):
        return None
    return session_from_storage(
        client_id=client_id,
        access_token=access or "",
        refresh_token=refresh,
        expires_at=expires,
    )


async def connect_xoss(
    page: Any,
    store: secrets_module.SecretStore,
    *,
    timeout: float = 180,
) -> None:
    flow = XossOAuthFlow(timeout=timeout)
    try:
        url = flow.start()
        try:
            page.launch_url(url)
        except Exception as exc:  # noqa: BLE001 — platform/browser failure
            raise XossAuthError(
                "无法打开行者授权页面，请检查系统浏览器是否可用。"
            ) from exc
        code = await asyncio.to_thread(flow.wait_for_code, timeout)
        tokens = await asyncio.to_thread(flow.exchange_code, code)
        if flow.client is None:
            raise XossAuthError("行者授权客户端丢失。")
        session = XossSession(
            client_id=flow.client.client_id,
            access_token=tokens.access_token,
            refresh_token=tokens.refresh_token,
            expires_at=tokens.expires_at,
            token_type=tokens.token_type,
        )
        await save_xoss_session(store, session)
    finally:
        flow.close()


async def disconnect_xoss(
    store: secrets_module.SecretStore,
) -> str | None:
    client_id = await store.get(secrets_module.XOSS_CLIENT_ID)
    access = await store.get(secrets_module.XOSS_ACCESS_TOKEN)
    refresh = await store.get(secrets_module.XOSS_REFRESH_TOKEN)
    warning: str | None = None
    if client_id and (refresh or access):
        token = refresh or access or ""
        try:
            await asyncio.to_thread(
                revoke_token,
                client_id,
                token,
                token_type_hint=(
                    "refresh_token" if refresh else "access_token"
                ),
            )
        except Exception as exc:  # noqa: BLE001 — local disconnect still wins
            warning = f"远程撤销未完成：{exc}"
    for key in (
        secrets_module.XOSS_ACCESS_TOKEN,
        secrets_module.XOSS_REFRESH_TOKEN,
        secrets_module.XOSS_CLIENT_ID,
        secrets_module.XOSS_TOKEN_EXPIRES_AT,
    ):
        await store.delete(key)
    return warning


def thread_safe_persister(
    store: secrets_module.SecretStore,
    loop: asyncio.AbstractEventLoop,
) -> Callable[[XossSession], None]:
    """Return a callback usable from the synchronous sync worker thread."""

    def persist(session: XossSession) -> None:
        future = asyncio.run_coroutine_threadsafe(
            save_xoss_session(store, session),
            loop,
        )
        future.result(timeout=30)

    return persist
