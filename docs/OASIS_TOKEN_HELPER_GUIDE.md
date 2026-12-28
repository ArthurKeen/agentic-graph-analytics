# OASIS Token Helper Guide

On the Arango Managed Platform (AMP), the Graph Analytics Engine API needs an
access token. `GAEManager` gets one for you through the token helper
(`graph_analytics_ai.auth.oasis_token_helper`) and caches it on disk. The
cache exists because `oasisctl`, which mints tokens, fails intermittently on
macOS with certificate errors; with a cache it runs about once a day.

## Where the token comes from

`GAEManager` and the helper use the same sources, in this order:

1. **`ARANGO_GRAPH_TOKEN`**, if set. Its expiry is read from the token's
   `exp` claim when it has one, so an old token is renewed before it fails.
   If the token carries no expiry, it is treated as valid for 24 hours from
   when it was loaded.
2. **The cache**, `~/.cache/oasis/token.json`, if it holds a token for the
   same API key that is not within an hour of expiring.
3. **`oasisctl login`**, using `ARANGO_GRAPH_API_KEY_ID` and
   `ARANGO_GRAPH_API_KEY_SECRET`. The new token is written to the cache.

A token is renewed an hour before it expires, and once more if the API
answers 401. A renewal first checks the cache: if another process (or the
CLI below) already cached a different token, that one is used instead of
calling `oasisctl` again.

### Without an API key

The API key is needed only to mint a token. With `ARANGO_GRAPH_TOKEN` set, or
a token in the cache, `GAEManager` works without one. It cannot renew that
token, so it prints one warning and uses it until it expires. After that,
calls fail with a message asking for a new token or an API key.

So with the API key in `.env` you normally need to do nothing. The CLI is
for the cases where `oasisctl` fails, or where another tool wants the token.

## Command line

```bash
python -m graph_analytics_ai.auth.oasis_token_helper            # get or refresh, and cache
python -m graph_analytics_ai.auth.oasis_token_helper --status   # where the token comes from, when it expires
python -m graph_analytics_ai.auth.oasis_token_helper --refresh  # mint a new one even if one is cached
python -m graph_analytics_ai.auth.oasis_token_helper --clear    # delete the cached token
```

The CLI reads the same `.env` as the library. `python scripts/oasis_token_helper.py`
still works and runs the same code.

### When `oasisctl` fails

Run the helper in a terminal. When `oasisctl` fails it offers to take a token
by hand: answer `y` and paste a token minted on a machine where `oasisctl`
works (`oasisctl login --key-id=<id> --key-secret=<secret>`). The pasted
token is cached, and `GAEManager` uses it until it expires.

Two other fixes for the macOS certificate error:

```bash
brew upgrade arangodb/tap/oasisctl
export SSL_CERT_FILE=$(python -c "import certifi; print(certifi.where())")
```

The helper prompts only when stdin and stderr are both a terminal. Library
code never prompts.

### Giving the token to another tool

`--quiet` prints the token and nothing else on stdout; messages and errors go
to stderr. It exits non-zero, with nothing on stdout, if no token could be
obtained.

```bash
export ARANGO_GRAPH_TOKEN=$(python -m graph_analytics_ai.auth.oasis_token_helper --quiet)
```

## Environment variables

| Variable | Use |
|---|---|
| `ARANGO_GRAPH_API_KEY_ID` | API key ID, to mint tokens |
| `ARANGO_GRAPH_API_KEY_SECRET` | API key secret, to mint tokens |
| `ARANGO_GRAPH_TOKEN` | Use this token before the cache or `oasisctl` |
| `OASIS_TOKEN_CACHE_DIR` | Cache directory (default `~/.cache/oasis`) |

`OASIS_KEY_ID`, `OASIS_KEY_SECRET` and `OASIS_TOKEN` are the names older
versions of the helper used. They are still read when the names above are
unset, with a deprecation warning. Rename them.

## The cache file

`token.json` holds the token, when it was cached, when it expires and a
fingerprint of the API key ID that minted it (a hash, not the ID). A token
cached for a different API key is ignored. The file is created readable only
by you (mode 0600) and is replaced atomically, so concurrent runs never read
a half-written file. It is a credential: do not copy it elsewhere or commit it.

## Python API

```python
from graph_analytics_ai.auth import TokenHelper, TokenError, get_or_refresh_token

token = get_or_refresh_token()          # environment, cache, then oasisctl; None on failure
token = get_or_refresh_token(force_refresh=True)

helper = TokenHelper(cache_dir="/custom/path")   # str or Path
helper.show_status()
helper.clear_cache()

try:
    token = helper.mint_token()          # oasisctl only; raises TokenError saying why
except TokenError as e:
    print(e)
```

`get_or_refresh_token(interactive=True)` offers the paste prompt when
`oasisctl` fails. The default is `False`, so a server or a background run
never waits for input. (Before this change the library prompted by default.)

## CI

Set the API key as secrets and install `oasisctl`, or pass a token in
`ARANGO_GRAPH_TOKEN`. A token expires, so for scheduled jobs prefer the key.

```yaml
env:
  ARANGO_GRAPH_API_KEY_ID: ${{ secrets.ARANGO_GRAPH_API_KEY_ID }}
  ARANGO_GRAPH_API_KEY_SECRET: ${{ secrets.ARANGO_GRAPH_API_KEY_SECRET }}
```

## Troubleshooting

**`ARANGO_GRAPH_API_KEY_ID and ARANGO_GRAPH_API_KEY_SECRET must be set`**, or
**`Required environment variable(s) not set`**: put them in `.env` or export
them, or supply a token in `ARANGO_GRAPH_TOKEN`. If you set `OASIS_KEY_ID` and
`OASIS_KEY_SECRET` before, those still work.

**`oasisctl not found`**: `brew install arangodb/tap/oasisctl`, or download
it from https://github.com/arangodb-managed/oasisctl/releases.

**`x509` or certificate errors**: see [When `oasisctl` fails](#when-oasisctl-fails).

**401 errors after a long run**: the token was renewed once and the new one
was refused too. Check that the API key is still valid with `--refresh`.
