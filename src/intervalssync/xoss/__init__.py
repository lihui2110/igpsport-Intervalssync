"""Official XOSS (行者) integration.

The mobile-safe path uses XOSS's official MCP OAuth server: dynamic client
registration, PKCE S256 and a loopback redirect. No client secret is shipped
in the APK and episode passwords are never stored.
"""

from .oauth import (
    XossOAuthClient,
    XossOAuthError,
    XossSession,
    XossTokenSet,
    authorization_url,
    build_pkce,
    refresh_access_token,
    register_client,
    revoke_token,
)

__all__ = [
    "XossOAuthClient",
    "XossOAuthError",
    "XossSession",
    "XossTokenSet",
    "authorization_url",
    "build_pkce",
    "refresh_access_token",
    "register_client",
    "revoke_token",
]
