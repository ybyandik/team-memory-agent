"""Who is calling a published Live Mode request.

Private and team apps already require a Grok Bot sign-in at the host gate.
This module checks the signed identity header on API routes that read or
change the project database. Local runs, with no app id set, use a simulated
viewer so the existing GUI and tests keep working.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any, Mapping

import jwt
from jwt import PyJWKClient

IDENTITY_HEADER_V2 = "x-cursor-identity-v2"
IDENTITY_HEADER_V1 = "x-cursor-identity"

# Invented local viewer. Never a real person's identity.
_DEV_VIEWER = {
    "verified": True,
    "sub": "user:0",
    "email": "dev@example.com",
    "emailVerified": True,
    "name": "Dev Viewer",
    "appVisibility": "private",
    "kind": "person",
    "userId": 0,
    "simulated": True,
    "token": "",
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


def published() -> bool:
    return bool((os.environ.get("CURSOR_APP_ID") or "").strip())


def get_viewer(headers: Mapping[str, str]) -> Viewer:
    """Return the signed-in viewer, or an unverified result with a reason."""
    token = _header(headers, IDENTITY_HEADER_V2) or _header(headers, IDENTITY_HEADER_V1)
    if not token:
        if published():
            return Viewer(verified=False, reason="missing_header")
        return _from_claims(_DEV_VIEWER, simulated=True)
    if not published():
        # A local process never receives a host-signed header. Ignore a pasted
        # token rather than treating it as a verified viewer.
        return _from_claims(_DEV_VIEWER, simulated=True)
    return _verify_token(token, v2=bool(_header(headers, IDENTITY_HEADER_V2)))


def require_viewer(headers: Mapping[str, str]) -> Viewer:
    viewer = get_viewer(headers)
    if not viewer.verified:
        return viewer
    return viewer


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
