"""
Read claims from a JWT without verifying it.

Used only to decide *when* to renew a token. Nothing here establishes that a
token is genuine: the server that receives the token does that. Never use
these values for an authorisation decision.
"""

import base64
import json
from typing import Any, Dict, Optional


def jwt_claims(token: str) -> Optional[Dict[str, Any]]:
    """Return the payload of *token*, or None when it is not a readable JWT."""
    try:
        payload = token.split(".")[1]
        claims = json.loads(
            base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4))
        )
    except (AttributeError, IndexError, ValueError):
        # ValueError covers binascii.Error, JSONDecodeError and
        # UnicodeDecodeError, all of which a malformed token can raise.
        return None
    return claims if isinstance(claims, dict) else None


def jwt_expires_at(token: str) -> Optional[float]:
    """Return the token's ``exp`` claim in epoch seconds, or None if it has none."""
    exp = (jwt_claims(token) or {}).get("exp")
    if isinstance(exp, bool) or not isinstance(exp, (int, float)):
        return None
    return float(exp)
