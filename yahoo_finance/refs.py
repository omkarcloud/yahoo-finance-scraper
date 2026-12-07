"""Reference resolvers and the slug tables the /yahoo-finance/* schemas need.

ONE param per input: `symbol` accepts a ticker as Yahoo Finance writes it
OR any finance.yahoo.com quote link; `article` a news article link or its
slug; `transcript` an earnings-call transcript link or its slug. Resolvers
raise ValueError with a user-facing message (RefField turns it into a 400).

Symbol forms seen on the site (2026-12-05): AAPL, BRK-B, RELIANCE.NS (an
exchange suffix), ^GSPC (an index), EURUSD=X (a currency pair), GC=F (a
future), BTC-USD (a crypto pair), VFIAX (a fund), ABRI.PVT (a private
company) and AAPL261207C00270000 (an option contract).

The tables below are the values the site's own pages send, each seen in a
saved answer on 2026-12-05.
"""
import re
from urllib.parse import unquote, urlparse

SITE = "https://finance.yahoo.com"

SYMBOL_RE = re.compile(r"^[A-Z0-9^][A-Z0-9.\-=^&]{0,29}$")
_QUOTE_PATH_RE = re.compile(r"^/quote/([^/?#]+)")
_ARTICLE_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{7,300}$")
# .../articles/<slug>.html, /news/<slug>.html, /video/<slug>.html, /m/<id>/<slug>.html and .../article/<slug>
_ARTICLE_PATH_RE = re.compile(r"/([a-z0-9][a-z0-9-]{7,300})(?:\.html)?/?$")
# <SYMBOL>-<period>-<fiscal year>-<event type>-<event id>, e.g. AAPL-Q4-2026-earnings_call-702819
_TRANSCRIPT_RE = re.compile(r"^(?P<symbol>[A-Za-z0-9^.\-=&]+?)-(?P<period>[A-Za-z0-9]+)-(?P<year>\d{4})-(?P<kind>[a-z_]+)-(?P<event>\d+)$")


def _yahoo_host(value):
    """The link's path when it is a finance.yahoo.com link (any country
    host: uk.finance.yahoo.com), else None. Raises for another site's link."""
    if "://" not in value and not value.lower().startswith(("finance.yahoo.com", "www.finance.yahoo.com")):
        if "/" not in value:
            return None
    parsed = urlparse(value if "://" in value else "https://" + value)
    host = (parsed.hostname or "").lower()
    if host != "finance.yahoo.com" and not host.endswith(".finance.yahoo.com"):
        raise ValueError("must be a finance.yahoo.com link")
    return unquote(parsed.path or "")


def resolve_symbol(value):
    """'aapl', 'BRK-B', '^GSPC' or https://finance.yahoo.com/quote/AAPL/history/ -> 'AAPL'."""
    value = (value or "").strip()
    path = _yahoo_host(value)
    if path is not None:
        match = _QUOTE_PATH_RE.match(path)
        if not match:
            raise ValueError("must be a ticker symbol (AAPL, BTC-USD, ^GSPC) or a finance.yahoo.com/quote/<symbol> link")
        value = match.group(1)
    symbol = unquote(value).upper()
    if not SYMBOL_RE.match(symbol):
        raise ValueError("must be a ticker symbol (AAPL, BTC-USD, ^GSPC) or a finance.yahoo.com/quote/<symbol> link")
    return symbol


def quote_link(symbol):
    from urllib.parse import quote
    return f"{SITE}/quote/{quote(symbol, safe='')}/" if symbol else None


def resolve_article(value):
    """An article link (https://finance.yahoo.com/news/<slug>.html, also under
    /markets/.../articles/, /video/, /m/) or its bare slug -> the slug."""
    value = (value or "").strip()
    path = _yahoo_host(value)
    if path is None:
        slug = value[:-5] if value.endswith(".html") else value
        if not _ARTICLE_SLUG_RE.match(slug):
            raise ValueError("must be a finance.yahoo.com article link or its slug (small-cap-cousin-vig-most-092957082)")
        return slug
    match = _ARTICLE_PATH_RE.search(path)
    if not match or path.startswith("/quote/"):
        raise ValueError("must be a finance.yahoo.com article link or its slug (small-cap-cousin-vig-most-092957082)")
    return match.group(1)


def resolve_transcript(value):
    """A transcript link (https://finance.yahoo.com/quote/AAPL/earnings/AAPL-Q4-2026-earnings_call-702819.html)
    or its slug -> the slug 'AAPL-Q4-2026-earnings_call-702819'."""
    value = (value or "").strip()
    path = _yahoo_host(value)
    slug = value if path is None else path.rstrip("/").rsplit("/", 1)[-1]
    if slug.endswith(".html"):
        slug = slug[:-5]
    match = _TRANSCRIPT_RE.match(slug)
    if not match:
        raise ValueError("must be a transcript link from symbols/transcripts, or its slug (AAPL-Q4-2026-earnings_call-702819)")
    return f"{match.group('symbol').upper()}-{match.group('period')}-{match.group('year')}-{match.group('kind')}-{match.group('event')}"


def transcript_parts(slug):
    """'AAPL-Q4-2026-earnings_call-702819' -> ('AAPL', 'earnings_call', '702819')."""
    match = _TRANSCRIPT_RE.match(slug)
    return match.group("symbol").upper(), match.group("kind"), match.group("event")


# ---- symbols/search ------------------------------------------------------------------

# public value -> the lookup call's `type`
LOOKUP_TYPES = {
    "all": "all", "equity": "equity", "etf": "etf", "mutual_fund": "mutualfund", "index": "index",
    "currency": "currency", "future": "future", "cryptocurrency": "cryptocurrency",
    "private_company": "private_company",
}

# ---- symbols/history -----------------------------------------------------------------

RANGES = ["1d", "5d", "1mo", "3mo", "6mo", "1y", "2y", "5y", "10y", "ytd", "max"]
INTERVALS = ["1m", "2m", "5m", "15m", "30m", "60m", "90m", "1h", "4h", "1d", "5d", "1wk", "1mo", "3mo"]
# Intraday bars reach back only so far (measured 2026-12-05: 1m 8 days a
# request, 5m-30m the last 60 days, 1h the last 730); the site answers a
# request past that with its own message, which the caller gets as a 400.
INTRADAY = {"1m", "2m", "5m", "15m", "30m", "60m", "90m", "1h", "4h"}

# ---- symbols/financials --------------------------------------------------------------

STATEMENTS = ["income", "balance_sheet", "cash_flow"]
PERIODS = ["annual", "quarterly", "trailing"]

# ---- screener/list -------------------------------------------------------------------

# public value -> the predefined screener's id (each answered on 2026-12-05)
SCREENER_LISTS = {name.lower(): name for name in (
    "MOST_ACTIVES", "DAY_GAINERS", "DAY_LOSERS", "SMALL_CAP_GAINERS", "UNDERVALUED_LARGE_CAPS",
    "UNDERVALUED_GROWTH_STOCKS", "GROWTH_TECHNOLOGY_STOCKS", "AGGRESSIVE_SMALL_CAPS", "MOST_SHORTED_STOCKS",
    "TOP_ETFS_US", "MOST_ACTIVES_ETFS", "DAY_GAINERS_ETFS", "DAY_LOSERS_ETFS",
    "TOP_MUTUAL_FUNDS", "DAY_GAINERS_MUTUAL_FUNDS", "HIGH_YIELD_BOND", "PORTFOLIO_ANCHORS", "SOLID_LARGE_GROWTH_FUNDS",
    "ALL_CRYPTOCURRENCIES_US", "MOST_ACTIVES_OPTIONS", "HIGHEST_VALUATION_PRIVATE_COMPANY",
)}
SCREENER_PAGE_SIZE = 100       # the site allows 250 a call; 251 answers "size is too large"
SCREENER_MAX_ROWS = 10000      # offsets from 10,000 on are refused

# ---- screener/scan -------------------------------------------------------------------

# public value -> quoteType of the custom screener
SCAN_TYPES = {"equity": "EQUITY", "etf": "ETF", "mutual_fund": "MUTUALFUND", "cryptocurrency": "CRYPTOCURRENCY",
              "index": "INDEX", "future": "FUTURE"}
# The site's eleven sectors: public key -> the name its filter takes.
SECTORS = {
    "technology": "Technology", "financial-services": "Financial Services", "industrials": "Industrials",
    "healthcare": "Healthcare", "consumer-cyclical": "Consumer Cyclical",
    "communication-services": "Communication Services", "consumer-defensive": "Consumer Defensive",
    "energy": "Energy", "basic-materials": "Basic Materials", "real-estate": "Real Estate", "utilities": "Utilities",
}
# public sort -> the screener's sort field (a field it does not know answers 400)
SCAN_SORTS = {"market_cap": "intradaymarketcap", "net_assets": "fundnetassets", "change_percent": "percentchange",
              "volume": "dayvolume", "price": "intradayprice"}
# min_/max_ params -> the screener's filter field
SCAN_RANGES = {
    "market_cap": "intradaymarketcap", "net_assets": "fundnetassets", "price": "intradayprice",
    "change_percent": "percentchange", "volume": "dayvolume", "pe_ratio": "peratio.lasttwelvemonths",
    "dividend_yield": "forward_dividend_yield", "beta": "beta",
}
# What each type's screener takes (measured 2026-12-05): a sort it does not
# have answers 400, a filter it does not have is ignored without a word, so
# both are refused here. The first sort is the type's default. A screener
# with no filter at all answers 400, so every scan carries its region
# (default US); cryptocurrencies have no region and carry currency = USD.
_PRICED = ("price", "change_percent")
SCAN_RULES = {
    "EQUITY": {"sorts": ("market_cap", "change_percent", "volume", "price"),
               "ranges": ("market_cap", *_PRICED, "volume", "pe_ratio", "dividend_yield", "beta"),
               "filters": ("region", "sector", "industry", "exchange")},
    "ETF": {"sorts": ("net_assets", "change_percent", "volume", "price"),
            "ranges": ("net_assets", *_PRICED, "volume"), "filters": ("region", "exchange")},
    "MUTUALFUND": {"sorts": ("net_assets", "change_percent", "price"),
                   "ranges": ("net_assets", *_PRICED), "filters": ("region", "exchange")},
    "CRYPTOCURRENCY": {"sorts": ("market_cap", "change_percent", "volume", "price"),
                       "ranges": ("market_cap", *_PRICED, "volume"), "filters": ()},
    "INDEX": {"sorts": ("volume", "change_percent", "price"), "ranges": (*_PRICED, "volume"),
              "filters": ("region", "exchange")},
    "FUTURE": {"sorts": ("volume", "change_percent", "price"), "ranges": (*_PRICED, "volume"),
               "filters": ("region", "exchange")},
}
SCAN_DEFAULT_REGION = "us"
SCAN_CRYPTO_CURRENCY = "USD"

# ---- markets/list --------------------------------------------------------------------

# public value -> the module of the site's markets call ("summary" is its own call)
MARKET_KINDS = {"summary": None, "world-indices": "world_indices", "currencies": "currencies",
                "commodities": "commodities", "bonds": "bonds"}

# ---- posts/list ----------------------------------------------------------------------

POST_SORTS = {"newest": "TIME_DESC", "top": "VOTE_DESC"}


def slug(value):
    """A sector / industry key as the site writes it: 'Consumer Electronics' -> 'consumer-electronics'."""
    text = re.sub(r"[^a-z0-9]+", "-", str(value or "").lower()).strip("-")
    if not text or len(text) > 80:
        raise ValueError("must be a key such as technology or consumer-electronics")
    return text
