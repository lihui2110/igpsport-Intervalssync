from __future__ import annotations

import asyncio
import threading
import time
from urllib.parse import parse_qs, urlparse

import pytest
import requests

from intervalssync.gui import secrets as secrets_module
from intervalssync.gui import xoss_auth
from intervalssync.xoss.oauth import XossOAuthClient, XossSession, XossTokenSet


class FakeStore:
    def __init__(self, values=None):
        self.values = dict(values or {})

    async def get(self, key):
        return self.values.get(key)

    async def set(self, key, value):
        self.values[key] = value

    async def delete(self, key):
        self.values.pop(key, None)


class FakePage:
    def __init__(self):
        self.urls = []
        self.threads = []

    def launch_url(self, url):
        self.urls.append(url)
        parsed = urlparse(url)
        query = parse_qs(parsed.query)
        redirect_uri = query["redirect_uri"][0]
        state = query["state"][0]
        thread = threading.Thread(
            target=lambda: requests.get(
                redirect_uri,
                params={"code": "code-1", "state": state},
                timeout=5,
            ),
            daemon=True,
        )
        thread.start()
        self.threads.append(thread)


def _fake_register(redirect_uri):
    return XossOAuthClient(
        client_id="client-1",
        redirect_uri=redirect_uri,
    )


def _start_flow():
    return xoss_auth.XossOAuthFlow(
        register=_fake_register,
        timeout=5,
    )


def _state_from_url(url: str) -> str:
    return parse_qs(urlparse(url).query)["state"][0]


def test_flow_receives_code_and_exchanges_with_pkce(monkeypatch):
    flow = _start_flow()
    try:
        url = flow.start()
        callback = requests.get(
            flow.redirect_uri,
            params={"code": "code-1", "state": _state_from_url(url)},
            timeout=5,
        )
        assert callback.status_code == 200
        assert "授权成功" in callback.text
        assert flow.wait_for_code(5) == "code-1"
    finally:
        flow.close()


def test_flow_rejects_wrong_state():
    flow = _start_flow()
    try:
        url = flow.start()
        callback = requests.get(
            flow.redirect_uri,
            params={"code": "code-1", "state": "wrong"},
            timeout=5,
        )
        assert callback.status_code == 400
        with pytest.raises(xoss_auth.XossAuthError, match="state"):
            flow.wait_for_code(5)
    finally:
        flow.close()


def test_flow_reports_authorization_error():
    flow = _start_flow()
    try:
        url = flow.start()
        callback = requests.get(
            flow.redirect_uri,
            params={
                "error": "access_denied",
                "error_description": "用户拒绝授权",
                "state": _state_from_url(url),
            },
            timeout=5,
        )
        assert callback.status_code == 400
        with pytest.raises(xoss_auth.XossAuthError, match="用户拒绝授权"):
            flow.wait_for_code(5)
    finally:
        flow.close()


def test_connect_xoss_opens_url_and_saves_tokens(monkeypatch):
    monkeypatch.setattr(xoss_auth, "register_client", _fake_register)
    monkeypatch.setattr(
        xoss_auth,
        "oauth_exchange_code",
        lambda client, *, code, code_verifier: XossTokenSet(
            access_token="access-1",
            refresh_token="refresh-1",
            expires_at=time.time() + 3600,
        ),
    )
    page = FakePage()
    store = FakeStore()

    asyncio.run(xoss_auth.connect_xoss(page, store, timeout=5))
    for thread in page.threads:
        thread.join(timeout=2)

    assert len(page.urls) == 1
    assert "www.imxingzhe.com/mcp/oauth/authorize" in page.urls[0]
    assert store.values[secrets_module.XOSS_CLIENT_ID] == "client-1"
    assert store.values[secrets_module.XOSS_ACCESS_TOKEN] == "access-1"
    assert store.values[secrets_module.XOSS_REFRESH_TOKEN] == "refresh-1"
    assert secrets_module.XOSS_TOKEN_EXPIRES_AT in store.values


def test_save_load_and_disconnect_removes_local_tokens(monkeypatch):
    store = FakeStore()
    session = XossSession(
        client_id="client-1",
        access_token="access-1",
        refresh_token="refresh-1",
        expires_at=1234.0,
    )
    asyncio.run(xoss_auth.save_xoss_session(store, session))
    loaded = asyncio.run(xoss_auth.load_xoss_session(store))
    assert loaded is not None
    assert loaded.access_token == "access-1"
    assert loaded.refresh_token == "refresh-1"

    revoke_calls = []

    def fake_revoke(client_id, token, **kwargs):
        revoke_calls.append((client_id, token, kwargs))

    monkeypatch.setattr(xoss_auth, "revoke_token", fake_revoke)
    warning = asyncio.run(xoss_auth.disconnect_xoss(store))
    assert warning is None
    assert revoke_calls[0][0] == "client-1"
    assert revoke_calls[0][1] == "refresh-1"
    assert store.values == {}


def test_disconnect_deletes_local_tokens_even_if_revoke_fails(monkeypatch):
    store = FakeStore(
        {
            secrets_module.XOSS_CLIENT_ID: "client-1",
            secrets_module.XOSS_ACCESS_TOKEN: "access-1",
            secrets_module.XOSS_REFRESH_TOKEN: "refresh-1",
        }
    )

    def broken_revoke(*args, **kwargs):
        raise RuntimeError("offline")

    monkeypatch.setattr(xoss_auth, "revoke_token", broken_revoke)
    warning = asyncio.run(xoss_auth.disconnect_xoss(store))
    assert "远程撤销未完成" in warning
    assert store.values == {}


def test_thread_safe_persister_saves_from_worker_thread():
    store = FakeStore()

    async def run():
        loop = asyncio.get_running_loop()
        persist = xoss_auth.thread_safe_persister(store, loop)
        session = XossSession(
            client_id="client-1",
            access_token="access-1",
            refresh_token="refresh-1",
        )
        await asyncio.to_thread(persist, session)

    asyncio.run(run())
    assert store.values[secrets_module.XOSS_ACCESS_TOKEN] == "access-1"
    assert store.values[secrets_module.XOSS_REFRESH_TOKEN] == "refresh-1"
