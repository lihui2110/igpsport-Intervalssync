from __future__ import annotations

import base64
import hashlib
import time
from urllib.parse import parse_qs, urlparse

import pytest

from intervalssync.xoss import oauth


class FakeResponse:
    def __init__(self, status_code: int, data=None, text: str = ""):
        self.status_code = status_code
        self._data = data
        self.text = text

    def json(self):
        if self._data is None:
            raise ValueError("no json")
        return self._data


def test_pkce_challenge_is_s256_without_padding():
    verifier, challenge = oauth.build_pkce()
    expected = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
        .rstrip(b"=")
        .decode()
    )
    assert challenge == expected
    assert "=" not in challenge
    assert len(verifier) >= 43


def test_register_client_uses_public_native_client_without_secret(monkeypatch):
    calls = []

    def fake_post(url, **kwargs):
        calls.append((url, kwargs))
        return FakeResponse(201, {"client_id": "client-123"})

    monkeypatch.setattr(oauth.requests, "post", fake_post)
    client = oauth.register_client("http://127.0.0.1:8765/callback")

    assert client.client_id == "client-123"
    assert client.redirect_uri == "http://127.0.0.1:8765/callback"
    url, kwargs = calls[0]
    assert url == oauth.REGISTRATION_ENDPOINT
    body = kwargs["json"]
    assert body["redirect_uris"] == ["http://127.0.0.1:8765/callback"]
    assert body["token_endpoint_auth_method"] == "none"
    assert body["grant_types"] == ["authorization_code", "refresh_token"]
    assert "client_secret" not in body


def test_authorization_url_has_pkce_and_resource_but_no_secret():
    client = oauth.XossOAuthClient(
        client_id="client-123",
        redirect_uri="http://127.0.0.1:8765/callback",
    )
    verifier, challenge = oauth.build_pkce()
    url = oauth.authorization_url(
        client, state="state-1", code_verifier=verifier
    )
    parsed = urlparse(url)
    query = parse_qs(parsed.query)

    assert parsed.netloc == "www.imxingzhe.com"
    assert query["client_id"] == ["client-123"]
    assert query["response_type"] == ["code"]
    assert query["scope"] == ["mcp:read"]
    assert query["state"] == ["state-1"]
    assert query["code_challenge"] == [challenge]
    assert query["code_challenge_method"] == ["S256"]
    assert query["resource"] == [oauth.MCP_RESOURCE]
    assert "client_secret" not in query


def test_exchange_code_and_refresh_use_pkce_public_client(monkeypatch):
    calls = []

    def fake_post(url, **kwargs):
        calls.append((url, kwargs))
        if kwargs["data"]["grant_type"] == "authorization_code":
            return FakeResponse(
                200,
                {
                    "access_token": "access-1",
                    "refresh_token": "refresh-1",
                    "expires_in": 3600,
                    "token_type": "Bearer",
                    "scope": "mcp:read",
                },
            )
        return FakeResponse(
            200,
            {
                "access_token": "access-2",
                "refresh_token": "refresh-2",
                "expires_in": 7200,
            },
        )

    monkeypatch.setattr(oauth.requests, "post", fake_post)
    client = oauth.XossOAuthClient(
        client_id="client-123",
        redirect_uri="http://127.0.0.1:8765/callback",
    )
    tokens = oauth.exchange_code(
        client, code="code-1", code_verifier="verifier-1"
    )

    assert tokens.access_token == "access-1"
    assert tokens.refresh_token == "refresh-1"
    assert tokens.expires_at is not None
    first_url, first_kwargs = calls[0]
    assert first_url == oauth.TOKEN_ENDPOINT
    assert first_kwargs["data"]["code_verifier"] == "verifier-1"
    assert first_kwargs["data"]["client_id"] == "client-123"
    assert "client_secret" not in first_kwargs["data"]

    refreshed = oauth.refresh_access_token("client-123", "refresh-1")
    assert refreshed.access_token == "access-2"
    assert refreshed.refresh_token == "refresh-2"
    second_url, second_kwargs = calls[1]
    assert second_url == oauth.TOKEN_ENDPOINT
    assert second_kwargs["data"]["grant_type"] == "refresh_token"
    assert second_kwargs["data"]["client_id"] == "client-123"


def test_revoke_token_posts_public_client_request(monkeypatch):
    calls = []

    def fake_post(url, **kwargs):
        calls.append((url, kwargs))
        return FakeResponse(200, {})

    monkeypatch.setattr(oauth.requests, "post", fake_post)
    oauth.revoke_token("client-123", "refresh-1")

    url, kwargs = calls[0]
    assert url == oauth.REVOCATION_ENDPOINT
    assert kwargs["data"]["client_id"] == "client-123"
    assert kwargs["data"]["token"] == "refresh-1"
    assert kwargs["data"]["token_type_hint"] == "refresh_token"


def test_oauth_error_message_is_readable(monkeypatch):
    monkeypatch.setattr(
        oauth.requests,
        "post",
        lambda *args, **kwargs: FakeResponse(
            400,
            {"error": "invalid_grant", "error_description": "expired code"},
        ),
    )
    client = oauth.XossOAuthClient(
        client_id="client-123",
        redirect_uri="http://127.0.0.1:8765/callback",
    )
    with pytest.raises(oauth.XossOAuthError, match="invalid_grant"):
        oauth.exchange_code(client, code="bad", code_verifier="v")


def test_session_refreshes_before_expiry_and_persists_rotated_token(monkeypatch):
    calls = []

    def fake_post(url, **kwargs):
        calls.append(kwargs)
        return FakeResponse(
            200,
            {
                "access_token": "new-access",
                "refresh_token": "new-refresh",
                "expires_in": 3600,
            },
        )

    monkeypatch.setattr(oauth.requests, "post", fake_post)
    seen = []
    session = oauth.XossSession(
        client_id="client-123",
        access_token="old-access",
        refresh_token="old-refresh",
        expires_at=time.time() - 1,
        on_tokens_changed=seen.append,
    )
    assert session.is_expired() is True
    assert session.ensure_access_token() == "new-access"
    assert session.refresh_token == "new-refresh"
    assert seen == [session]
    assert calls[0]["data"]["grant_type"] == "refresh_token"


def test_session_without_refresh_token_fails_instead_of_sending_empty_token():
    session = oauth.XossSession(
        client_id="client-123",
        access_token="",
        refresh_token=None,
    )
    with pytest.raises(oauth.XossOAuthError):
        session.ensure_access_token()


def test_storage_round_trip_contains_only_token_strings():
    session = oauth.XossSession(
        client_id="client-123",
        access_token="access",
        refresh_token="refresh",
        expires_at=1234.5,
    )
    values = oauth.tokens_for_storage(session)
    assert values == {
        "client_id": "client-123",
        "access_token": "access",
        "refresh_token": "refresh",
        "expires_at": "1234.5",
    }
