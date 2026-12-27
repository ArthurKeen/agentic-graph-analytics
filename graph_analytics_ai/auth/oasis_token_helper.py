#!/usr/bin/env python3
"""
OASIS token helper.

Gets an Arango Managed Platform (AMP) access token for the Graph Analytics
Engine and caches it on disk, so ``oasisctl`` (which fails intermittently on
macOS with certificate errors) runs about once a day instead of on every run.

``GAEManager`` gets every token through this module, in this order:
``ARANGO_GRAPH_TOKEN``, then this cache, then ``oasisctl``. A token you cache
here, whether minted by ``oasisctl`` or pasted by hand, is therefore the token
the library uses. You do not need to export anything.

Usage::

    python -m graph_analytics_ai.auth.oasis_token_helper             # get or refresh, and cache
    python -m graph_analytics_ai.auth.oasis_token_helper --status
    export ARANGO_GRAPH_TOKEN=$(python -m graph_analytics_ai.auth.oasis_token_helper --quiet)

    from graph_analytics_ai.auth import get_or_refresh_token
    token = get_or_refresh_token()

Environment variables (the same names ``GAEManager`` reads):
    ARANGO_GRAPH_API_KEY_ID      API key ID used to mint a token
    ARANGO_GRAPH_API_KEY_SECRET  API key secret used to mint a token
    ARANGO_GRAPH_TOKEN           use this token instead of the cache or oasisctl
    OASIS_TOKEN_CACHE_DIR        cache directory (default: ~/.cache/oasis)

The older names ``OASIS_KEY_ID``, ``OASIS_KEY_SECRET`` and ``OASIS_TOKEN`` are
still read when the names above are unset, with a deprecation warning.

Diagnostics go to this module's logger and, when run as a script, to stderr,
never to stdout. ``--quiet`` therefore prints the token and nothing else.
"""

import hashlib
import json
import logging
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from ..constants import TOKEN_LIFETIME_HOURS, TOKEN_REFRESH_THRESHOLD_HOURS
from .jwt_claims import jwt_expires_at

logger = logging.getLogger(__name__)

DEFAULT_CACHE_DIR = Path.home() / ".cache" / "oasis"
TOKEN_CACHE_FILE = "token.json"
# Kept as module names for callers that imported them; both now come from
# ``graph_analytics_ai.constants`` so the helper and GAEManager agree.
REFRESH_THRESHOLD_HOURS = TOKEN_REFRESH_THRESHOLD_HOURS

KEY_ID_ENV = "ARANGO_GRAPH_API_KEY_ID"
KEY_SECRET_ENV = "ARANGO_GRAPH_API_KEY_SECRET"
TOKEN_ENV = "ARANGO_GRAPH_TOKEN"
CACHE_DIR_ENV = "OASIS_TOKEN_CACHE_DIR"

#: Deprecated names, read only when the current name is unset.
LEGACY_ENV = {
    KEY_ID_ENV: "OASIS_KEY_ID",
    KEY_SECRET_ENV: "OASIS_KEY_SECRET",
    TOKEN_ENV: "OASIS_TOKEN",
}

_CLI = "python -m graph_analytics_ai.auth.oasis_token_helper"

_CERT_HINT = (
    "This is a known oasisctl problem on macOS. Either:\n"
    "  1. update oasisctl: brew upgrade arangodb/tap/oasisctl\n"
    "  2. point SSL_CERT_FILE at a CA bundle\n"
    f"  3. paste a token by hand: run `{_CLI}` in a terminal and answer y.\n"
    "     It is cached, and GAEManager uses the cached token."
)

_warned_legacy: Set[str] = set()


class TokenError(RuntimeError):
    """No token could be obtained. The message says why and what to do."""


def read_env(name: str) -> str:
    """Read *name*, falling back to its deprecated ``OASIS_*`` alias."""
    value = os.getenv(name, "")
    if value:
        return value
    legacy = LEGACY_ENV.get(name)
    legacy_value = os.getenv(legacy, "") if legacy else ""
    if legacy and legacy_value:
        if legacy not in _warned_legacy:
            _warned_legacy.add(legacy)
            logger.warning("%s is deprecated: set %s instead", legacy, name)
        return legacy_value
    return ""


def token_expiry(token: str) -> Optional[datetime]:
    """When *token* expires, from its ``exp`` claim, or None if it has none.

    The claim is read without verifying the token. It decides only when to
    renew; the server still decides whether the token is valid.
    """
    exp = jwt_expires_at(token)
    if exp is None:
        return None
    try:
        return datetime.fromtimestamp(exp, tz=timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(moment: datetime) -> datetime:
    # Caches written before this change hold naive local times.
    return moment if moment.tzinfo else moment.astimezone()


def _refresh_due(expires_at: datetime) -> datetime:
    return expires_at - timedelta(hours=TOKEN_REFRESH_THRESHOLD_HOURS)


class TokenHelper:
    """Gets, caches and renews OASIS tokens."""

    def __init__(
        self,
        cache_dir: Optional[Path] = None,
        key_id: Optional[str] = None,
        key_secret: Optional[str] = None,
    ):
        """
        Args:
            cache_dir: token cache directory (default: ``OASIS_TOKEN_CACHE_DIR``,
                else ``~/.cache/oasis``)
            key_id: API key ID (default: ``ARANGO_GRAPH_API_KEY_ID``)
            key_secret: API key secret (default: ``ARANGO_GRAPH_API_KEY_SECRET``)
        """
        self.cache_dir = Path(
            cache_dir or os.getenv(CACHE_DIR_ENV) or str(DEFAULT_CACHE_DIR)
        )
        self.cache_file = self.cache_dir / TOKEN_CACHE_FILE
        self.key_id = key_id if key_id is not None else read_env(KEY_ID_ENV)
        self.key_secret = (
            key_secret if key_secret is not None else read_env(KEY_SECRET_ENV)
        )

    # --- cache ---------------------------------------------------------------

    def _key_fingerprint(self) -> Optional[str]:
        # Ties a cached token to the key that minted it, without storing the ID.
        if not self.key_id:
            return None
        return hashlib.sha256(self.key_id.encode()).hexdigest()[:16]

    def _read_cache_file(self) -> Optional[Dict[str, Any]]:
        if not self.cache_file.exists():
            return None
        try:
            data = json.loads(self.cache_file.read_text())
            token = data["token"]
            if not isinstance(token, str) or not token:
                raise ValueError("no token in cache")
            expires = token_expiry(token)
            if expires is None:
                if data.get("expires_at"):
                    expires = _aware(datetime.fromisoformat(data["expires_at"]))
                else:
                    created = _aware(datetime.fromisoformat(data["created_at"]))
                    expires = created + timedelta(hours=TOKEN_LIFETIME_HOURS)
        except (OSError, ValueError, KeyError, TypeError) as e:
            logger.warning("Ignoring unreadable token cache %s: %s", self.cache_file, e)
            return None
        return {
            "token": token,
            "expires_at": expires,
            "key_fingerprint": data.get("key_fingerprint"),
        }

    def read_cache(self) -> Optional[Dict[str, Any]]:
        """Return ``{"token", "expires_at"}`` if the cache holds a usable token.

        A token is usable if its refresh time has not passed and it was not
        minted for a different API key.
        """
        entry = self._read_cache_file()
        if entry is None:
            return None
        cached_for, mine = entry["key_fingerprint"], self._key_fingerprint()
        if cached_for and mine and cached_for != mine:
            logger.info("Cached token belongs to a different API key; ignoring it")
            return None
        remaining = _refresh_due(entry["expires_at"]) - _now()
        if remaining <= timedelta(0):
            logger.info("Cached token has expired or is about to")
            return None
        logger.info(
            "Using cached token (refresh due in %.1f hours)",
            remaining.total_seconds() / 3600,
        )
        return {"token": entry["token"], "expires_at": entry["expires_at"]}

    def get_cached_token(self) -> Optional[str]:
        """Return the cached token if it is usable, else None."""
        entry = self.read_cache()
        return entry["token"] if entry else None

    def cache_token(self, token: str) -> datetime:
        """Cache *token* and return when it expires.

        The file is written atomically and is readable only by its owner.
        Failing to write it is logged, not raised: the token is still good.
        """
        expires = token_expiry(token) or _now() + timedelta(hours=TOKEN_LIFETIME_HOURS)
        data = {
            "token": token,
            "created_at": _now().isoformat(),
            "expires_at": expires.isoformat(),
            "key_fingerprint": self._key_fingerprint(),
        }
        try:
            self.cache_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
            # mkstemp creates the file 0600, so the token is never world-readable.
            fd, tmp = tempfile.mkstemp(
                dir=self.cache_dir, prefix=".token-", suffix=".json"
            )
            try:
                with os.fdopen(fd, "w") as f:
                    json.dump(data, f, indent=2)
                os.replace(tmp, self.cache_file)
            except BaseException:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
                raise
        except OSError as e:
            logger.warning("Could not cache token in %s: %s", self.cache_dir, e)
            return expires
        logger.info("Token cached at %s", self.cache_file)
        return expires

    def clear_cache(self) -> None:
        """Delete the cached token."""
        if self.cache_file.exists():
            self.cache_file.unlink()
            print(f"Cleared token cache at {self.cache_file}")
        else:
            print("No cached token to clear")

    # --- minting ---------------------------------------------------------------

    def mint_token(self) -> str:
        """Mint a new token with ``oasisctl login``.

        Raises:
            TokenError: with the reason, and what to do about it.
        """
        if not self.key_id or not self.key_secret:
            raise TokenError(
                f"{KEY_ID_ENV} and {KEY_SECRET_ENV} must be set to generate a token"
            )
        logger.info("Generating a token with oasisctl...")
        try:
            result = subprocess.run(
                [
                    "oasisctl",
                    "login",
                    "--key-id",
                    self.key_id,
                    "--key-secret",
                    self.key_secret,
                ],
                capture_output=True,
                text=True,
                check=True,
                shell=False,
            )
        except FileNotFoundError as e:
            raise TokenError(
                "oasisctl not found. Please install it:\n"
                "  macOS: brew install arangodb/tap/oasisctl\n"
                "  Other: https://github.com/arangodb-managed/oasisctl/releases"
            ) from e
        except subprocess.CalledProcessError as e:
            stderr = (e.stderr or "").strip()
            message = f"Failed to generate token: {stderr}"
            if "certificate" in stderr.lower() or "x509" in stderr.lower():
                message += "\n" + _CERT_HINT
            raise TokenError(message) from e

        token = result.stdout.strip()
        if not token:
            raise TokenError("oasisctl returned empty token")
        return token

    def generate_token_with_oasisctl(self) -> Optional[str]:
        """Mint a token with ``oasisctl``; log the reason and return None on failure."""
        try:
            return self.mint_token()
        except TokenError as e:
            logger.error("%s", e)
            return None

    def get_token_manual(self) -> Optional[str]:
        """Ask for a token on the terminal. The prompt goes to stderr."""
        _say(
            "\n"
            + "=" * 60
            + "\nManual token input\n"
            + "=" * 60
            + "\nGet a token on a machine where oasisctl works:\n"
            "  oasisctl login --key-id=<id> --key-secret=<secret>\n"
            "and paste it below. It is cached, and GAEManager will use it.\n" + "=" * 60
        )
        try:
            token = _ask("\nPaste your token (or press Ctrl+C to cancel): ").strip()
        except (KeyboardInterrupt, EOFError):
            _say("\nCancelled")
            return None
        if not token:
            _say("No token provided")
            return None
        return token

    # --- the whole flow ----------------------------------------------------------

    def get_or_refresh_token(
        self, force_refresh: bool = False, interactive: bool = False
    ) -> Optional[str]:
        """Return a usable token: environment, then cache, then ``oasisctl``.

        Args:
            force_refresh: skip the environment and the cache, and mint a new token
            interactive: if ``oasisctl`` fails, offer to paste a token on the
                terminal. Off by default, so library code never waits for input.

        Returns:
            The token, or None if every source failed (the reason is logged).
        """
        if not force_refresh:
            env_token = read_env(TOKEN_ENV)
            expiry = token_expiry(env_token) if env_token else None
            if env_token and expiry is not None and expiry <= _now():
                logger.warning("%s has expired; ignoring it", TOKEN_ENV)
            elif env_token:
                logger.info("Using token from %s", TOKEN_ENV)
                return env_token
            cached = self.get_cached_token()
            if cached:
                return cached

        token = self.generate_token_with_oasisctl()
        if not token and interactive:
            try:
                answer = _ask("Enter a token by hand instead? [y/N]: ")
            except (KeyboardInterrupt, EOFError):
                answer = ""
            if answer.strip().lower() == "y":
                token = self.get_token_manual()

        if token:
            self.cache_token(token)
            return token

        logger.error("Failed to obtain a token")
        return None

    def show_status(self) -> None:
        """Print where a token would come from, and when the cached one expires."""
        print("\nOASIS Token Status")
        print("=" * 60)

        env_token = read_env(TOKEN_ENV)
        if env_token:
            print(f"{TOKEN_ENV}: set (used before the cache)")
            expiry = token_expiry(env_token)
            if expiry:
                print(f"  Expires: {expiry.astimezone():%Y-%m-%d %H:%M:%S %Z}")
        else:
            print(f"{TOKEN_ENV}: not set")

        print(f"API key: {'set' if self.key_id and self.key_secret else 'not set'}")

        entry = self._read_cache_file()
        if entry is None:
            print(f"Cached token: not found ({self.cache_file})")
        else:
            hours_left = (entry["expires_at"] - _now()).total_seconds() / 3600
            print(f"Cached token: {self.cache_file}")
            print(f"  Expires: {entry['expires_at'].astimezone():%Y-%m-%d %H:%M:%S %Z}")
            print(f"  Expires in: {hours_left:.1f} hours")
            print(f"  Usable: {'yes' if self.read_cache() else 'no'}")

        print("=" * 60)


def _say(text: str) -> None:
    print(text, file=sys.stderr)


def _ask(prompt: str) -> str:
    # input() writes its prompt to stdout, which `$(...)` would capture.
    sys.stderr.write(prompt)
    sys.stderr.flush()
    line = sys.stdin.readline()
    if not line:
        raise EOFError
    return line.rstrip("\n")


def get_or_refresh_token(
    force_refresh: bool = False, interactive: bool = False
) -> Optional[str]:
    """Return a usable token, or None. See :meth:`TokenHelper.get_or_refresh_token`."""
    return TokenHelper().get_or_refresh_token(
        force_refresh=force_refresh, interactive=interactive
    )


def _configure_cli_logging(quiet: bool) -> None:
    for handler in list(logger.handlers):
        if getattr(handler, "_oasis_cli", False):
            logger.removeHandler(handler)
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter("%(message)s"))
    handler._oasis_cli = True  # type: ignore[attr-defined]
    logger.addHandler(handler)
    logger.setLevel(logging.WARNING if quiet else logging.INFO)
    logger.propagate = False


def main(argv: Optional[List[str]] = None) -> int:
    """CLI entry point."""
    import argparse

    parser = argparse.ArgumentParser(
        description="OASIS Token Helper - Manage ArangoDB AMP tokens",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=f"""
GAEManager reads the same cache, so a token obtained here is used by the
library without exporting anything.

Examples:
  {_CLI}              # get or refresh, and cache
  {_CLI} --refresh    # mint a new token even if one is cached
  {_CLI} --status
  {_CLI} --clear
  export {TOKEN_ENV}=$({_CLI} --quiet)
        """,
    )
    parser.add_argument(
        "--refresh", "-r", action="store_true", help="Force token refresh"
    )
    parser.add_argument("--status", "-s", action="store_true", help="Show token status")
    parser.add_argument("--clear", "-c", action="store_true", help="Clear cached token")
    parser.add_argument(
        "--quiet",
        "-q",
        action="store_true",
        help="Print only the token on stdout (errors still go to stderr)",
    )
    args = parser.parse_args(argv)

    _configure_cli_logging(quiet=args.quiet)

    # Read the same .env that GAEManager reads.
    from ..config import load_env_vars

    load_env_vars()

    helper = TokenHelper()

    if args.status:
        helper.show_status()
        return 0
    if args.clear:
        helper.clear_cache()
        return 0

    interactive = sys.stdin.isatty() and sys.stderr.isatty()
    token = helper.get_or_refresh_token(
        force_refresh=args.refresh, interactive=interactive
    )
    if not token:
        return 1
    if args.quiet:
        print(token)
    else:
        print("Token ready.")
        print(
            f"GAEManager reads {TOKEN_ENV} and the cache at {helper.cache_file},"
            " so there is nothing to export."
        )
        print("To hand it to another tool:")
        print(f"  export {TOKEN_ENV}=$({_CLI} --quiet)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
