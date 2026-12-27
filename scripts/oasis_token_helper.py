#!/usr/bin/env python3
"""
Old location of the OASIS token helper, kept so existing commands still work.

The helper lives in the package; use it directly:

    python -m graph_analytics_ai.auth.oasis_token_helper [--status|--refresh|--clear|--quiet]
    from graph_analytics_ai.auth import get_or_refresh_token
"""

import sys
from pathlib import Path

# Run from a checkout without the package installed.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from graph_analytics_ai.auth.oasis_token_helper import (  # noqa: E402,F401
    TokenHelper,
    get_or_refresh_token,
    main,
)

if __name__ == "__main__":
    sys.exit(main())
