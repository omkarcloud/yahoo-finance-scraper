"""The 30 Yahoo Finance endpoints. Every path is served with and without the
`/yahoo-finance` prefix, so code written against the hosted API runs unchanged
against this server.

Params are validated by the same marshmallow schemas the hosted API uses
(yahoo_finance/schemas.py): the same defaults, allowed values and error messages,
and an unknown param is refused. A list endpoint pages with `page` and
answers count / per_page / current_page / total_pages / next / previous
first, like the hosted API.
"""
from urllib.parse import urlencode

from bottle import request, response, route

import fastjson
from schema_fields import load_query
from scraper_errors import BadRequest, Blocked, NotFound, Unavailable, UpstreamError
from yahoo_finance import api, schemas

SITE = "yahoo-finance"
PREFIX = "/yahoo-finance"
# Params only the hosted API acts on. They are accepted and ignored here, so a call copied from the hosted
# API's playground runs unchanged (the answer simply has no `website_contacts`).
HOSTED_ONLY = {"website_contacts_crawl_mode"}


def json_response(data, status=200):
    response.status = status
    response.content_type = "application/json"
    return fastjson.dumps(data)      # compact, non-ASCII as it is


def query_dict():
    """The request query as unicode strings (bottle 0.12's .get() hands back
    latin-1 decoded bytes, so a UTF-8 "Amélie" would arrive garbled)."""
    return {key: request.query.getunicode(key) for key in request.query.keys()}


def _page_link(params, page):
    if not page:
        return None
    query = {k: v for k, v in params.items() if v not in (None, "", False)}
    query["page"] = page
    return f"{request.urlparts.scheme}://{request.urlparts.netloc}{request.path}?{urlencode(query, doseq=True)}"


def _as_int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def paginate(result, params):
    """Lift the scraper's `pagination` block into the flat shape the hosted
    API answers: count / per_page / current_page / total_pages / next /
    previous first, then the data. A listing whose total the site does not
    publish says `has_next` instead: total_pages is null then and the next
    link follows `has_next`."""
    pagination = result.pop("pagination", None) or {}
    result.pop("count", None)   # the page's own count; `count` is the total
    page = _as_int(pagination.get("page")) or _as_int(params.get("page")) or 1
    if "has_next" in pagination:
        has_next = bool(pagination["has_next"])
        total_pages = pagination.get("total_pages")
        if total_pages is not None:
            total_pages = _as_int(total_pages, None)
    else:
        total_pages = max(_as_int(pagination.get("total_pages")), 0)
        has_next = page < total_pages
    out = {
        "count": pagination.get("total_count"),
        "per_page": pagination.get("items_per_page"),
        "current_page": page,
        "total_pages": total_pages,
        "next": _page_link(params, page + 1 if has_next else None),
        "previous": _page_link(params, page - 1 if page > 1 else None),
    }
    out.update(result)
    return out


def _error_body(message, exc):
    """{"error": message} plus the exception's machine-readable `reason` and
    its details when the module sets them."""
    body = {"error": message}
    reason = getattr(exc, "reason", None)
    if reason:
        body["reason"] = reason
        for key, value in (getattr(exc, "details", None) or {}).items():
            body.setdefault(key, value)
    return body


def call(path, schema, impl, paginated=False):
    """Validate the query with the endpoint's schema, run it, and answer every
    failure the way the hosted API does: bad params 400, a record that does
    not exist 404, a pause 503 with Retry-After, the site blocking or failing
    502, anything else 500."""
    label = f"{SITE} {path.strip('/')}"
    params = {key: value for key, value in query_dict().items() if key not in HOSTED_ONLY}
    data, error = load_query(schema, params)
    if error:
        return json_response(error, 400)
    if getattr(schema, "CACHE_REFRESH", False):
        data.pop("refresh", None)   # the hosted response cache's switch; nothing is kept between calls here
    try:
        result = impl(**data)
    except ValueError as e:
        return json_response({"error": str(e)}, 400)
    except BadRequest as e:
        return json_response(_error_body(f"{SITE} rejected the request: {e}", e), 400)
    except NotFound as e:
        return json_response(_error_body(str(e) or "not found", e), 404)
    except Unavailable as e:
        response.set_header("Retry-After", str(e.retry_after))
        return json_response({"error": str(e)}, 503)
    except Blocked as e:
        print(f"{SITE} {path}: upstream failure: {type(e).__name__}: {e}")
        return json_response({"error": f"{SITE} blocked the request, retry later: {e}"}, 502)
    except UpstreamError as e:
        print(f"{SITE} {path}: upstream failure: {type(e).__name__}: {e}")
        return json_response({"error": f"{label} failed: {e}"}, 502)
    except Exception as e:
        print(f"{SITE} {path}: {type(e).__name__}: {e}")
        return json_response({"error": f"{label} failed: {type(e).__name__}: {e}"}, 500)
    return json_response(paginate(result, params) if paginated else result)


# (public path, request schema, endpoint function, pages with `page`), in the order of the docs.
ENDPOINTS = [
    ("/symbols/details", schemas.SymbolSchema, api.symbol_details, False),
    ("/symbols/suggestions", schemas.SuggestionsSchema, api.symbols_suggestions, False),
    ("/symbols/search", schemas.SearchSchema, api.symbols_search, True),
    ("/symbols/quote", schemas.QuoteSchema, api.symbols_quote, False),
    ("/symbols/history", schemas.HistorySchema, api.symbol_history, False),
    ("/symbols/financials", schemas.FinancialsSchema, api.symbol_financials, False),
    ("/symbols/analysis", schemas.SymbolSchema, api.symbol_analysis, False),
    ("/symbols/holders", schemas.SymbolSchema, api.symbol_holders, False),
    ("/symbols/holdings", schemas.SymbolSchema, api.symbol_holdings, False),
    ("/symbols/options", schemas.OptionsSchema, api.symbol_options, False),
    ("/symbols/sec-filings", schemas.SymbolSchema, api.symbol_sec_filings, False),
    ("/symbols/insights", schemas.SymbolSchema, api.symbol_insights, False),
    ("/symbols/similar", schemas.SymbolSchema, api.symbol_similar, False),
    ("/symbols/news", schemas.SymbolNewsSchema, api.symbol_news, True),
    ("/symbols/transcripts", schemas.SymbolSchema, api.symbol_transcripts, False),
    ("/transcripts/details", schemas.TranscriptSchema, api.transcript_details, False),
    ("/posts/list", schemas.PostsSchema, api.posts_list, True),
    ("/screener/list", schemas.ScreenerListSchema, api.screener_list, True),
    ("/screener/scan", schemas.ScreenerScanSchema, api.screener_scan, True),
    ("/markets/trending", schemas.TrendingSchema, api.markets_trending, False),
    ("/markets/list", schemas.MarketsListSchema, api.markets_list, False),
    ("/sectors/list", schemas.EmptySchema, api.sectors_list, False),
    ("/sectors/details", schemas.SectorSchema, api.sectors_details, False),
    ("/industries/details", schemas.IndustrySchema, api.industries_details, False),
    ("/calendar/earnings", schemas.EarningsCalendarSchema, api.calendar_earnings, True),
    ("/calendar/splits", schemas.SplitsCalendarSchema, api.calendar_splits, True),
    ("/calendar/ipo", schemas.IpoCalendarSchema, api.calendar_ipo, True),
    ("/calendar/economic", schemas.EconomicCalendarSchema, api.calendar_economic, True),
    ("/news/list", schemas.NewsListSchema, api.news_list, True),
    ("/news/details", schemas.ArticleSchema, api.news_details, False),
]


def mount(path, schema, impl, paginated):
    """Serve one endpoint at /path and at /yahoo-finance/path."""
    def handler():
        return call(path, schema, impl, paginated)
    handler.__name__ = "yahoo_finance_" + path.strip("/").replace("/", "_").replace("-", "_")
    route(path, method="GET")(handler)
    route(PREFIX + path, method="GET")(handler)


for _path, _schema, _impl, _paginated in ENDPOINTS:
    mount(_path, _schema, _impl, _paginated)


@route("/", method="GET")
@route("/health", method="GET")
def health():
    return json_response({"status": "ok", "endpoints": [path for path, *_ in ENDPOINTS]})
