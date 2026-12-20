"""Who is calling a Live Mode API request.

The published host attaches a signed Grok Bot identity header. This module
verifies that caller on every `/api/*` route. Locally, with neither
`CURSOR_APP_ID` nor `VERCEL` set, a request without the header is treated as
the simulated viewer in `cursor/identity.dev.js`, matching the official
helper. Tests attach an explicit viewer override; production never does.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any, Mapping

import jwt
from jwt import PyJWKClient

IDENTITY_HEADER_V2 = "x-cursor-identity-v2"
IDENTITY_HEADER_V1 = "x-cursor-identity"

# Same invented local viewer as cursor/identity.dev.js. Never a real person.
_DEV_VIEWER = {
    "sub": "user:dev",
    "email": "dev@example.com",
    "name": "Dev Viewer",
    "kind": "person",
}

_jwk_client: PyJWKClient | None = None
_jwk_issuer = ""


@dataclass(frozen=True)
class Viewer:
    verified: bool
    reason: str = ""
    sub: str = ""
    name: str = ""
    email: str = ""
    kind: str = ""
    simulated: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {
            "verified": self.verified,
            "reason": self.reason,
            "sub": self.sub,
            "name": self.name,
            "email": self.email,
            "kind": self.kind,
            "simulated": self.simulated,
        }


TEST_VIEWER = Viewer(
    verified=True,
    sub="user:test",
    name="Test Viewer",
    email="test@example.com",
    kind="person",
    simulated=True,
)


def published() -> bool:
    return bool((os.environ.get("CURSOR_APP_ID") or "").strip() or (os.environ.get("VERCEL") or "").strip())


def bind_host() -> str:
    """Local default is loopback. Bind all interfaces only when HOST is set or the app is hosted."""
    explicit = (os.environ.get("HOST") or "").strip()
    if explicit:
        return explicit
    if published():
        return "0.0.0.0"
    return "127.0.0.1"


def use_test_viewer(app: Any, viewer: Viewer | None = None) -> None:
    """Test helper: attach a viewer override. Ignored once the app is published."""
    app.state.viewer_override = viewer or TEST_VIEWER


def current_viewer(request: Any) -> Viewer:
    if not published():
        override = getattr(request.app.state, "viewer_override", None)
        if override is not None:
            return override
    return get_viewer(request.headers)


def get_viewer(headers: Mapping[str, str]) -> Viewer:
    """Return the signed-in viewer, or an unverified result with a reason."""
    token = _header(headers, IDENTITY_HEADER_V2) or _header(headers, IDENTITY_HEADER_V1)
    if not token:
        if published():
            return Viewer(verified=False, reason="missing_header")
        return _from_claims(_DEV_VIEWER, simulated=True)
    if not published():
        return _from_claims(_DEV_VIEWER, simulated=True)
    return _verify_token(token, v2=bool(_header(headers, IDENTITY_HEADER_V2)))


def require_viewer(headers: Mapping[str, str]) -> Viewer:
    return get_viewer(headers)


def _verify_token(token: str, *, v2: bool) -> Viewer:
    app_id = (os.environ.get("CURSOR_APP_ID") or "").strip()
    issuer = (os.environ.get("CURSOR_APP_IDENTITY_ISSUER") or "").strip().rstrip("/")
    if not app_id:
        return Viewer(verified=False, reason="app_id_unset")
    if not issuer:
        return Viewer(verified=False, reason="issuer_unreachable")
    try:
        signing_key = _jwks(issuer).get_signing_key_from_jwt(token)
        claims = jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            audience=app_id,
            issuer=issuer,
            options={"require": ["exp", "iat", "sub", "aud", "iss"]},
        )
    except jwt.exceptions.PyJWKClientConnectionError:
        return Viewer(verified=False, reason="issuer_unreachable")
    except jwt.ExpiredSignatureError:
        return Viewer(verified=False, reason="expired")
    except jwt.InvalidAudienceError:
        return Viewer(verified=False, reason="wrong_audience")
    except jwt.InvalidIssuerError:
        return Viewer(verified=False, reason="wrong_issuer")
    except jwt.InvalidSignatureError:
        return Viewer(verified=False, reason="bad_signature")
    except jwt.PyJWKClientError:
        return Viewer(verified=False, reason="unknown_key")
    except jwt.InvalidTokenError:
        return Viewer(verified=False, reason="malformed_token")
    if not isinstance(claims, dict) or not str(claims.get("sub") or "").strip():
        return Viewer(verified=False, reason="invalid_claims")
    if v2:
        kind = claims.get("kind")
        if kind not in {"person", "key"} or claims.get("ver") != 2:
            return Viewer(verified=False, reason="invalid_claims")
    return _from_claims(claims, simulated=False)


def _from_claims(claims: Mapping[str, Any], *, simulated: bool) -> Viewer:
    kind = str(claims.get("kind") or "person")
    return Viewer(
        verified=True,
        sub=str(claims.get("sub") or ""),
        name=str(claims.get("name") or ""),
        email=str(claims.get("email") or ""),
        kind=kind,
        simulated=simulated,
    )


def _jwks(issuer: str) -> PyJWKClient:
    global _jwk_client, _jwk_issuer
    if _jwk_client is None or _jwk_issuer != issuer:
        _jwk_client = PyJWKClient(issuer + "/keys", cache_keys=True)
        _jwk_issuer = issuer
    return _jwk_client


def _header(headers: Mapping[str, str], name: str) -> str:
    if hasattr(headers, "get"):
        value = headers.get(name) or headers.get(name.title()) or headers.get(name.upper())
        if value:
            return str(value).strip()
    lowered = {str(key).lower(): str(value) for key, value in headers.items()}
    return (lowered.get(name.lower()) or "").strip()
