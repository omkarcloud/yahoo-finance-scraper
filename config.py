"""Configuration for the Yahoo Finance Scraper. Everything can be set with an environment
variable; the defaults work out of the box.

    PORT                  port the API listens on (default 8000)
    YAHOO_FINANCE_PROXY   proxy URL for every request, e.g. http://user:pass@host:port
                          (default: none, requests go out from your own connection)

No proxy needed: Yahoo Finance answers your own connection.
    CACHE                 0 fetches anew on every call (default 1: an answer is kept in memory for
                          a while)

Everything else below is a plain constant with a working default.
"""
import os

PORT = int(os.environ.get("PORT", "8000"))

YAHOO_FINANCE_PROXY = os.environ.get("YAHOO_FINANCE_PROXY") or None


# ---- what the code reads off config: defaults for a direct run ----
CACHE_ENABLED = os.environ.get("CACHE", "1").lower() not in ("0", "false", "no", "off")   # answers kept in memory for a while (cache.py)
MAX_RETRIES = 3
RETRY_BACKOFF = 2
YAHOO_FINANCE_CRUMB_MAX_AGE = 24 * 3600
YAHOO_FINANCE_CRUMB_MIN_INTERVAL = 30
YAHOO_FINANCE_EXIT = YAHOO_FINANCE_PROXY      # the exit every session leaves through: your proxy, or direct
YAHOO_FINANCE_MAX_SYMBOLS = 500
