"""Yahoo Finance transport: plain curl_cffi with chrome TLS on the data
calls the site's own pages make. No browser and no login. One session per
request thread on the exit config.YAHOO_FINANCE_EXIT names (the server's
own IP in production); a retryable failure drops the session, so the retry
rides a fresh connection.

Three upstreams (every surface answered 200 on 2026-12-05):

  the data API     https://query1.finance.yahoo.com
    v7/finance/quote [crumb]            live quotes, up to 2,000 symbols a call
    v10/finance/quoteSummary/<s> [crumb]  one symbol's record, by module
    v8/finance/chart/<s>                price bars, dividends and splits
    v7/finance/options/<s> [crumb]      one expiry of the option chain
    ws/fundamentals-timeseries/...      statement line items by name
    v1/finance/lookup [crumb]           symbol search by type
    v1/finance/search                   the search box's suggestions
    v1/finance/screener/predefined/saved  a ready-made screener
    v1/finance/screener (POST) [crumb]  a screener built from filters
    v1/finance/visualization (POST) [crumb]  the four calendars
    v1/finance/trending/<cc>, v6/finance/quote/marketSummary,
    ws/market-info/v1/finance/markets/ids, v1/finance/sectors[/<key>] [crumb],
    v1/finance/industries/<key> [crumb], ws/insights/v3/finance/insights,
    v2/ratings/, v6/finance/recommendationsbysymbol/<s>
  the site itself   https://finance.yahoo.com/xhr/transcript [crumb]
  two GraphQL services (POST, the operations in yahoo_finance/queries.py)
    the news service       ticker news, the news stream, one article
    the community service  the posts of a symbol's board

A news list past its first page is asked by the service's own cursor,
base64 of {"sessionId": <a ranking session it gave out>, "index": <the
offset>}: 20 stories from any offset come back whole, while one call for
200 stories answers past its ~70th as empty AssetError slots (2026-12-07).
A session id the service did not give out answers no stories; one it did
passes from any address.

The cookie and the crumb. A call marked [crumb] answers 401 without a
Yahoo cookie plus the crumb that belongs to it, sent as the `crumb`
query param. Two plain requests earn both: GET https://fc.yahoo.com/
(it answers 404 on purpose and sets the `A3` cookie for a year), then
GET /v1/test/getcrumb with that cookie (an 11-character text that can
hold "/" and "."). The pair is not tied to an address (minted on one
exit, it passed from four others), so ONE pair serves every request
thread: it lives in an identity_pool.Pool, and a 401 replaces it once
for all threads.

Failure taxonomy (scraper_errors, mapped to HTTP by route_glue):
  YahooFinanceUpstreamError  transport failure / 5xx / unexpected body   retryable
  YahooFinanceBlocked        401 / 403 / 429 / a page where JSON was due  retryable
  YahooFinanceBadRequest     the site rejected the parameters (400, 422)  never retried
  YahooFinanceNotFound       unknown symbol / sector / article            never retried
"""
import base64
import json
import threading

import config
import egress
import identity_pool
from scraper_errors import BadRequest, Blocked, NotFound, UpstreamError
from scraper_utils import retry, sessions
from yahoo_finance import queries
from yahoo_finance.refs import SITE

IMPERSONATE = "chrome"
API_TIMEOUT = 25

API = "https://query1.finance.yahoo.com"
NEWS_SERVICE = "https://nexus-finance-prod.media.yahoo.com/"
COMMUNITY_SERVICE = "https://yfc-server-query.finance.yahoo.com/"
COOKIE_LINK = "https://fc.yahoo.com/"
CRUMB_LINK = API + "/v1/test/getcrumb"
COOKIE_NAMES = ("A1", "A3", "A1S")          # any one of them carries the crumb

LOCALE = {"lang": "en-US", "region": "US"}  # what the US site adds to every call
NEWS_CLIENT_VERSION = "0.1.15396.1796227139"    # the news service answers 401 without the two client headers (2026-12-05)

# One dict per kind of call, as the page sends it (samples/calls/*.request.json).
API_HEADERS = {
    "accept": "*/*",
    "origin": SITE,
    "priority": "u=1, i",
    "referer": SITE + "/",
    "sec-fetch-dest": "empty",
    "sec-fetch-mode": "cors",
    "sec-fetch-site": "same-site",
}
POST_HEADERS = {**API_HEADERS, "content-type": "application/json"}
SITE_HEADERS = {**API_HEADERS, "sec-fetch-site": "same-origin"}
SITE_HEADERS.pop("origin")
GRAPHQL_HEADERS = {
    **POST_HEADERS,
    "accept": "application/graphql-response+json, application/graphql+json, application/json, text/event-stream, multipart/mixed",
}
NEWS_HEADERS = {**GRAPHQL_HEADERS, "x-yahoo-cg-client-name": "finance", "x-yahoo-cg-client-version": NEWS_CLIENT_VERSION}
PAGE_HEADERS = {
    "accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7",
    "priority": "u=0, i",
    "sec-fetch-dest": "document",
    "sec-fetch-mode": "navigate",
    "sec-fetch-site": "none",
    "sec-fetch-user": "?1",
    "upgrade-insecure-requests": "1",
}

# Every module the quote pages ask for (the site answers the ones a symbol has).
SUMMARY_MODULES = (
    "assetProfile", "summaryProfile", "price", "summaryDetail", "defaultKeyStatistics", "financialData",
    "calendarEvents", "quoteType", "attribution", "corporateActions", "equityPerformance",
    "quoteUnadjustedPerformanceOverview", "fundProfile", "fundPerformance", "topHoldings",
    "fundingRounds", "marks", "relatedCompanies",
    "recommendationTrend", "upgradeDowngradeHistory", "earnings", "earningsHistory", "earningsTrend",
    "indexTrend", "industryTrend", "sectorTrend",
    "majorHoldersBreakdown", "institutionOwnership", "fundOwnership", "majorDirectHolders", "insiderHolders",
    "insiderTransactions", "netSharePurchaseActivity",
    "secFilings", "earningsCallTranscriptsLatest",
)


class YahooFinanceUpstreamError(UpstreamError):
    """Transport failure, 5xx or an unexpected payload — retryable."""


class YahooFinanceBlocked(YahooFinanceUpstreamError, Blocked):
    """401 / 403 / 429, or a page where JSON was expected — retryable."""


class YahooFinanceBadRequest(BadRequest):
    """The site rejected the parameters (HTTP 400 / 422) — never retried."""


class YahooFinanceNotFound(NotFound):
    """No such symbol, sector, article or transcript — never retried."""


# ---- sessions ------------------------------------------------------------------------

# One curl session per request thread (a curl handle must not be shared
# across threads). It carries no state: the cookie goes out as a header.
_local = threading.local()


def _new_session():
    return egress.exit_session(config.YAHOO_FINANCE_EXIT, impersonate=IMPERSONATE)


def _session():
    return sessions.thread_session(_local, _new_session)


def _drop_session():
    """Close the thread's session so the retry rides a fresh connection / exit."""
    sessions.drop(_local)


def _retrying(fn):
    """fn() under the shared retry policy: only YahooFinanceUpstreamError
    (Blocked included) is retried; NotFound and BadRequest surface at once."""
    return retry.run(fn, config, YahooFinanceUpstreamError, lambda e: _drop_session())


def _forget_cookies(sess):
    """Empty the session's jar, so the only cookie a call sends is the one
    its header names (the crumb is refused next to another cookie's value)."""
    try:
        sess.cookies.clear()
    except Exception:
        pass


# ---- the cookie and its crumb --------------------------------------------------------

def _mint(key, hint=None):
    """The pool's mint: two plain requests on a session of their own ->
    {"cookie": "A3=...", "crumb": "..."}."""
    sess = _new_session()
    try:
        sess.get(COOKIE_LINK, headers=PAGE_HEADERS, timeout=API_TIMEOUT, allow_redirects=True)     # 404 on purpose
        jar = sess.cookies.get_dict()
        cookie = "; ".join(f"{name}={jar[name]}" for name in COOKIE_NAMES if jar.get(name))
        if not cookie:
            raise YahooFinanceBlocked("the site set no cookie")
        resp = sess.get(CRUMB_LINK, headers={**API_HEADERS, "accept": "text/plain", "cookie": cookie},
                        timeout=API_TIMEOUT)
        crumb = (resp.text or "").strip()
    except YahooFinanceUpstreamError:
        raise
    except Exception as e:
        raise YahooFinanceUpstreamError(f"crumb request failed: {type(e).__name__}: {e}")
    finally:
        sessions.close_quietly(sess)
    if resp.status_code != 200 or not crumb or len(crumb) > 40 or "<" in crumb or " " in crumb:
        raise YahooFinanceBlocked(f"no crumb: HTTP {resp.status_code} {crumb[:60]!r}")
    return {"cookie": cookie, "crumb": crumb}


# Shared by every thread. max_age: the cookie is set for a year and one
# crumb was alive after 45 minutes (2026-12-05); a day keeps it fresh.
# min_interval: a wave of 401s replaces the pair once, not once a thread.
_crumbs = identity_pool.Pool(
    "yahoo-finance", _mint,
    max_age=lambda: config.YAHOO_FINANCE_CRUMB_MAX_AGE,
    min_interval=lambda: config.YAHOO_FINANCE_CRUMB_MIN_INTERVAL)


# ---- one request ---------------------------------------------------------------------

def _error_text(payload):
    """The message of the API's {"<root>": {"error": {code, description}}}
    body, of {"error": {...}} and of {"message": "..."}."""
    if not isinstance(payload, dict):
        return ""
    if isinstance(payload.get("message"), str):
        return payload["message"]
    for node in [payload, *[v for v in payload.values() if isinstance(v, dict)]]:
        error = node.get("error")
        if isinstance(error, dict):
            return str(error.get("description") or error.get("code") or "")[:300]
    return ""


def _decode(resp):
    try:
        return resp.json()
    except Exception:
        return None


def _classify(resp, payload, label, unknown):
    """A 200 with JSON passes. 404 -> NotFound where the call names a record
    (`unknown` is its message), 400 / 422 -> BadRequest with the site's own
    message, 401 / 403 / 429 -> Blocked, anything else -> upstream error."""
    status = resp.status_code
    if status == 200:
        if payload is None:
            raise YahooFinanceBlocked(f"non-JSON answer for {label}: {resp.text[:120]!r}")
        return
    if status == 404 and unknown:
        raise YahooFinanceNotFound(unknown)
    if status in (400, 422):
        raise YahooFinanceBadRequest(_error_text(payload) or f"the site rejected {label}")
    if status in (401, 403, 429):
        raise YahooFinanceBlocked(f"HTTP {status} for {label}")
    raise YahooFinanceUpstreamError(f"HTTP {status} for {label}: {_error_text(payload)[:120]}")


def _call(method, link, label, params=None, body=None, headers=API_HEADERS, crumb=False, unknown=None):
    """One call -> the decoded JSON. With crumb=True the shared cookie and
    crumb go along, and a 401 replaces the pair before the retry."""
    def once():
        query, sent = dict(params or {}), dict(headers)
        ident = _crumbs.get() if crumb else None
        if ident is not None:
            query["crumb"] = ident.value["crumb"]
            sent["cookie"] = ident.value["cookie"]
        sess = _session()
        _forget_cookies(sess)
        try:
            resp = sess.request(method, link, params=query or None, json=body, headers=sent, timeout=API_TIMEOUT)
        except Exception as e:
            raise YahooFinanceUpstreamError(f"request failed for {label}: {type(e).__name__}: {e}")
        if resp.status_code == 401 and ident is not None:
            _crumbs.get(replace=ident)
            raise YahooFinanceBlocked(f"HTTP 401 for {label}: the crumb was refused")
        payload = _decode(resp)
        _classify(resp, payload, label, unknown)
        return payload
    return _retrying(once)


def _api(path, label, params=None, **kw):
    return _call("GET", API + path, label, params={**(params or {}), **LOCALE}, **kw)


def _result(payload, root, label):
    """The `result` of {"<root>": {"result": ..., "error": ...}}; an error
    the site reports inside a 200 is an upstream failure."""
    node = payload.get(root) if isinstance(payload, dict) else None
    if not isinstance(node, dict):
        raise YahooFinanceUpstreamError(f"unexpected {label} payload: {str(payload)[:160]!r}")
    if node.get("error"):
        raise YahooFinanceUpstreamError(f"{label} error: {_error_text({root: node})}")
    return node.get("result")


# ---- symbols -------------------------------------------------------------------------

def fetch_quotes(symbols, fields=None):
    """Live quote rows for up to 2,000 symbols; unknown symbols are left out.
    With `fields` the site answers only those (its way to give `quartrId`)."""
    params = {"symbols": ",".join(symbols), "formatted": "false", "enablePrivateCompany": "true",
              "overnightPrice": "true"}
    if fields:
        params["fields"] = ",".join(fields)
    payload = _api("/v7/finance/quote", f"quote {','.join(symbols)[:60]}", params, crumb=True)
    rows = _result(payload, "quoteResponse", "quote")
    return payload if isinstance(rows, list) else {"quoteResponse": {"result": [], "error": None}}


def fetch_summary(symbol, modules=SUMMARY_MODULES):
    """One symbol's record. Unknown symbol -> NotFound."""
    params = {"formatted": "true", "modules": ",".join(modules), "enablePrivateCompany": "true",
              "enableQSPExpandedEarnings": "true", "overnightPrice": "true", "dataVersion": "v2"}
    payload = _api(f"/v10/finance/quoteSummary/{_seg(symbol)}", f"summary {symbol}", params, crumb=True,
                   unknown=f"symbol {symbol} not found")
    rows = _result(payload, "quoteSummary", f"summary {symbol}")
    if not rows:
        raise YahooFinanceNotFound(f"symbol {symbol} not found")
    return payload


def fetch_chart(symbol, interval, range_=None, period1=None, period2=None, prepost=False):
    """Price bars with dividends, splits and capital gains. Unknown symbol -> NotFound."""
    params = {"events": "capitalGain|div|split", "includeAdjustedClose": "true", "interval": interval,
              "includePrePost": "true" if prepost else "false"}
    if period1 is not None:
        params.update({"period1": period1, "period2": period2})
    else:
        params["range"] = range_
    payload = _api(f"/v8/finance/chart/{_seg(symbol)}", f"chart {symbol}", params,
                   unknown=f"symbol {symbol} not found")
    if not _result(payload, "chart", f"chart {symbol}"):
        raise YahooFinanceNotFound(f"symbol {symbol} not found")
    return payload


def fetch_options(symbol, date=None):
    """One expiry of the option chain (the nearest without `date`, an epoch
    of the chain's own list), with every expiry date and strike."""
    params = {"formatted": "false"}
    if date is not None:
        params["date"] = date
    payload = _api(f"/v7/finance/options/{_seg(symbol)}", f"options {symbol}", params, crumb=True,
                   unknown=f"symbol {symbol} not found")
    _result(payload, "optionChain", f"options {symbol}")
    return payload


def fetch_timeseries(symbol, types, period1, period2):
    """Statement line items by name (annualTotalRevenue, ...). A name the
    company does not report comes back without values; so does every name
    of an unknown symbol."""
    params = {"merge": "false", "padTimeSeries": "true", "period1": period1, "period2": period2,
              "type": ",".join(types)}
    payload = _api(f"/ws/fundamentals-timeseries/v1/finance/timeseries/{_seg(symbol)}", f"statements {symbol}", params)
    _result(payload, "timeseries", f"statements {symbol}")
    return payload


def fetch_insights(symbol):
    params = {"disableRelatedReports": "true", "formatted": "true", "getAllResearchReports": "true",
              "reportsCount": 4, "ssl": "true", "symbols": symbol}
    payload = _api("/ws/insights/v3/finance/insights", f"insights {symbol}", params)
    _result(payload, "finance", f"insights {symbol}")
    return payload


def fetch_ratings(symbol, limit=100):
    """The analysts covering a symbol, best scored first."""
    params = {"symbol": symbol, "limit": limit, "offset": 0, "order_by": "fin_score", "desc": "true",
              "exclude_noncurrent": "true"}
    payload = _api("/v2/ratings/", f"ratings {symbol}", params)
    if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
        raise YahooFinanceUpstreamError(f"unexpected ratings payload: {str(payload)[:160]!r}")
    return payload


def fetch_similar(symbol):
    payload = _api(f"/v6/finance/recommendationsbysymbol/{_seg(symbol)}", f"similar {symbol}", {"fields": ""})
    _result(payload, "finance", f"similar {symbol}")
    return payload


def fetch_transcript(quartr_id, event_type, event_id):
    """One earnings call in full. Unknown event -> NotFound."""
    params = {"eventType": event_type, "quartrId": quartr_id, "eventId": event_id}
    payload = _call("GET", SITE + "/xhr/transcript", f"transcript {event_id}", params=params, headers=SITE_HEADERS,
                    crumb=True, unknown="transcript not found")
    if not isinstance(payload, dict) or "transcriptContent" not in payload:
        raise YahooFinanceUpstreamError(f"unexpected transcript payload: {str(payload)[:160]!r}")
    return payload


# ---- search --------------------------------------------------------------------------

def fetch_lookup(query, type_, start, count):
    """Symbols matching a text, of one type or all; `start` is an offset."""
    params = {"query": query, "formatted": "false", "fetchPricingData": "true", "enablePrivateCompany": "true",
              "enableCb": "false", "type": type_, "start": start, "count": count}
    payload = _api("/v1/finance/lookup", f"lookup {query!r}", params, crumb=True)
    _result(payload, "finance", f"lookup {query!r}")
    return payload


def fetch_suggestions(query):
    """What the search box suggests: a few symbols and the latest stories."""
    params = {"q": query, "enableCb": "false", "enableNavLinks": "false", "enableFuzzyQuery": "false",
              "enableCulturalAssets": "false", "enableResearchReports": "false", "enablePrivateCompany": "true",
              "enableLists": "false", "recommendCount": 0, "quotesCount": 10, "newsCount": 10, "enableNews": "true"}
    payload = _api("/v1/finance/search", f"suggestions {query!r}", params)
    if not isinstance(payload, dict) or "quotes" not in payload:
        raise YahooFinanceUpstreamError(f"unexpected suggestions payload: {str(payload)[:160]!r}")
    return payload


# ---- screeners and calendars ---------------------------------------------------------

def fetch_predefined_screener(screener_id, start, count):
    """A ready-made screener's rows as full quote rows (count <= 250)."""
    params = {"count": count, "formatted": "false", "scrIds": screener_id, "sortField": "", "sortType": "",
              "start": start, "useRecordsResponse": "false", "useFullDay": "true"}
    payload = _api("/v1/finance/screener/predefined/saved", f"screener {screener_id}", params)
    _result(payload, "finance", f"screener {screener_id}")
    return payload


def fetch_screener(body):
    """A screener built from filters -> full quote rows (size <= 250)."""
    params = {"formatted": "false", "useRecordsResponse": "false", **LOCALE}
    payload = _call("POST", API + "/v1/finance/screener", "screener scan", params=params, body=body,
                    headers=POST_HEADERS, crumb=True)
    _result(payload, "finance", "screener scan")
    return payload


def fetch_calendar(body):
    """One page of a calendar (earnings, splits, IPOs, economic events)."""
    payload = _call("POST", API + "/v1/finance/visualization", f"calendar {body.get('entityIdType')}",
                    params=dict(LOCALE), body=body, headers=POST_HEADERS, crumb=True)
    _result(payload, "finance", "calendar")
    return payload


# ---- markets -------------------------------------------------------------------------

def fetch_trending(country, count=25):
    params = {"count": count, "useQuotes": "true", "quoteType": "ALL"}
    payload = _api(f"/v1/finance/trending/{country}", f"trending {country}", params)
    _result(payload, "finance", f"trending {country}")
    return payload


def fetch_market_summary():
    payload = _api("/v6/finance/quote/marketSummary", "market summary", {"formatted": "false"})
    _result(payload, "marketSummaryResponse", "market summary")
    return payload


def fetch_market_symbols(module):
    """The tickers of one market list (world_indices, currencies, ...)."""
    params = {"modules": module, "enableFtseStepStoneIndices": "true"}
    payload = _api("/ws/market-info/v1/finance/markets/ids", f"market {module}", params)
    _result(payload, "finance", f"market {module}")
    return payload


def fetch_sectors():
    return _data(_api("/v1/finance/sectors", "sectors", {"withReturns": "true"}, crumb=True), "sectors", "sectors")


def fetch_sector(key):
    return _data(_api(f"/v1/finance/sectors/{_seg(key)}", f"sector {key}", {"withReturns": "true"}, crumb=True,
                      unknown=f"sector {key} not found"), "data", f"sector {key}")


def fetch_industry(key):
    return _data(_api(f"/v1/finance/industries/{_seg(key)}", f"industry {key}", {"withReturns": "true"}, crumb=True,
                      unknown=f"industry {key} not found"), "data", f"industry {key}")


def _data(payload, root, label):
    if not isinstance(payload, dict) or not isinstance(payload.get(root), dict):
        raise YahooFinanceUpstreamError(f"unexpected {label} payload: {str(payload)[:160]!r}")
    return payload


def _seg(value):
    """A symbol or key as one path segment (^GSPC -> %5EGSPC)."""
    from urllib.parse import quote
    return quote(str(value), safe="")


# ---- the GraphQL services ------------------------------------------------------------

def _graphql(link, headers, operation, query, variables):
    body = {"operationName": operation, "query": query, "variables": variables}
    payload = _call("POST", link, operation, body=body, headers=headers)
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), dict):
        errors = payload.get("errors") if isinstance(payload, dict) else None
        raise YahooFinanceUpstreamError(f"{operation} answered no data: {str(errors or payload)[:200]!r}")
    return payload


def news_cursor(session, index):
    """The news service's cursor: the stories from `index` on, in the ranking of `session`."""
    raw = json.dumps({"sessionId": session, "index": index}, separators=(",", ":"))
    return base64.b64encode(raw.encode()).decode()


def fetch_ticker_news(symbol, first, after=None):
    """`first` stories about a symbol in the service's ranking, from the start or from the cursor `after`."""
    return _graphql(NEWS_SERVICE, NEWS_HEADERS, queries.TICKER_NEWS_OPERATION, queries.TICKER_NEWS_QUERY,
                    queries.ticker_news_variables(symbol, first, after))


def fetch_home_news(first, after=None):
    """`first` stories of the market news stream, from the start or from the cursor `after`."""
    return _graphql(NEWS_SERVICE, NEWS_HEADERS, queries.HOME_NEWS_OPERATION, queries.HOME_NEWS_QUERY,
                    queries.home_news_variables(first, after))


def fetch_article(slug):
    """One article; an unknown slug answers statusCode 404 inside a 200."""
    return _graphql(NEWS_SERVICE, NEWS_HEADERS, queries.ARTICLE_OPERATION, queries.ARTICLE_QUERY,
                    queries.article_variables(slug))


def fetch_posts(board_id, first, sort_order):
    """The first `first` posts of a community board (500 answered in one call)."""
    return _graphql(COMMUNITY_SERVICE, GRAPHQL_HEADERS, queries.COMMUNITY_OPERATION, queries.COMMUNITY_QUERY,
                    queries.community_variables(board_id, first, sort_order))
