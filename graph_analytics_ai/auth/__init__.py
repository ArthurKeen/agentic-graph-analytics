"""
Authentication utilities for ArangoDB Managed Platform (OASIS).
"""

from .oasis_token_helper import (
    TokenError,
    TokenHelper,
    get_or_refresh_token,
    token_expiry,
)

__all__ = [
    "TokenError",
    "TokenHelper",
    "get_or_refresh_token",
    "token_expiry",
]
