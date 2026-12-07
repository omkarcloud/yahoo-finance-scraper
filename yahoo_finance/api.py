"""The /yahoo-finance/* endpoint functions (route_glue's route_table calls
them with the schema's loaded kwargs).

Six symbol endpoints (details, analysis, holders, holdings, sec-filings,
transcripts) slice ONE cached record: cache.cached_call stores the modules
of the site's symbol record under yahoo-finance.summary keyed on the symbol,
so calling all six on a symbol costs one upstream fetch. Every other
endpoint caches its own answer on its validated params.

Lists the site pages by cursor (ticker news, the news stream, community
posts) are asked from the top each time: page N asks for the first
N x page-size rows in ONE call and returns the last page of them, so no
cursor has to outlive a request (the services answered 200, 100 and 500
rows in one call on 2026-12-05).
"""
import calendar
import time
from datetime import date, timedelta

from cache import cached_call
from yahoo_finance import cache_config as ttl
from yahoo_finance import fetch, parsers, refs, schemas, statements
from yahoo_finance.fetch import YahooFinanceBadRequest, YahooFinanceNotFound

STATEMENTS_SINCE = 493590046      # the period1 the statement pages send (1985-08-22)


def _epoch(day):
    """'2026-12-05' -> the epoch of its midnight UTC."""
    return calendar.timegm(date.fromisoformat(day).timetuple())


def _exists(symbol):
    """True when the site has a quote for the symbol (one cheap call, cached)."""
    def check(symbol):
        return bool(parsers.parse_quotes(fetch.fetch_quotes([symbol]))["count"])
    # an unknown symbol is asked again after an hour: it may be a new listing
    return cached_call("yahoo-finance.exists", {"symbol": symbol}, check,
                       lambda data, found: ttl.IDS_CACHE if found else ttl.RATINGS_CACHE)


def _require(symbol):
    if not _exists(symbol):
        raise YahooFinanceNotFound(f"symbol {symbol} not found")


# ---- search --------------------------------------------------------------------------

def _search(query, type, page):
    per_page = schemas.SEARCH_PER_PAGE
    payload = fetch.fetch_lookup(query, type, (page - 1) * per_page, per_page)
    return parsers.parse_lookup(payload, query, type, page, per_page)


def symbols_search(**data):
    return cached_call("yahoo-finance.search", data, _search, ttl.SEARCH_CACHE)


def _suggestions(query):
    return parsers.parse_suggestions(fetch.fetch_suggestions(query), query)


def symbols_suggestions(**data):
    return cached_call("yahoo-finance.suggestions", data, _suggestions, ttl.SEARCH_CACHE)


# ---- quotes --------------------------------------------------------------------------

def _quote(symbols):
    return parsers.parse_quotes(fetch.fetch_quotes(symbols), asked=symbols)


def symbols_quote(symbols):
    return cached_call("yahoo-finance.quote", {"symbols": symbols}, _quote, ttl.QUOTE_CACHE)


# ---- the shared symbol record --------------------------------------------------------

def _summary_modules(symbol):
    return parsers.summary_modules(fetch.fetch_summary(symbol))


def _record(symbol):
    return cached_call("yahoo-finance.summary", {"symbol": symbol}, _summary_modules, ttl.SUMMARY_CACHE)


def symbol_details(symbol):
    return parsers.parse_details(_record(symbol))


def _ratings(symbol):
    return parsers.parse_ratings(fetch.fetch_ratings(symbol))


def symbol_analysis(symbol):
    record = _record(symbol)
    ratings = cached_call("yahoo-finance.ratings", {"symbol": symbol}, _ratings, ttl.RATINGS_CACHE)
    return parsers.parse_analysis(record, ratings)


def symbol_holders(symbol):
    return parsers.parse_holders(_record(symbol))


def symbol_holdings(symbol):
    return parsers.parse_holdings(_record(symbol))


def symbol_sec_filings(symbol):
    return parsers.parse_sec_filings(_record(symbol))


def symbol_transcripts(symbol):
    return parsers.parse_transcripts(_record(symbol))


# ---- price history -------------------------------------------------------------------

_SAME_INTERVAL = {"1h": "60m", "60m": "1h"}


def _history(symbol, interval, range, start, end, include_pre_post):
    try:
        return _bars(symbol, interval, range, start, end, include_pre_post)
    except YahooFinanceBadRequest as e:
        # the site's own words for a span an interval does not reach ("Only 8 days worth of 1m granularity data ...")
        raise ValueError(f"interval: {e}")


def _bars(symbol, interval, range, start, end, include_pre_post):
    if start:
        period1 = _epoch(start)
        period2 = _epoch(end) + 86400 if end else int(time.time())
        payload = fetch.fetch_chart(symbol, interval, period1=period1, period2=period2, prepost=include_pre_post)
    elif range == "max":
        # range=max answers 3-month bars whatever the interval; the whole span by dates keeps the interval
        payload = fetch.fetch_chart(symbol, interval, period1=0, period2=int(time.time()), prepost=include_pre_post)
    else:
        payload = fetch.fetch_chart(symbol, interval, range_=range or _default_range(interval), prepost=include_pre_post)
    result = parsers.parse_history(payload, interval)
    served = result["interval"]
    if served and served != interval and _SAME_INTERVAL.get(served) != interval:
        raise ValueError(f"interval: the site serves {served} bars for this span, not {interval}; "
                         f"choose a shorter range or a longer interval")
    result["interval"] = interval
    result["range"] = None if start else (range or _default_range(interval))
    return result


def _default_range(interval):
    """1mo, but 1-minute bars reach back 8 days at most (the site refuses 1mo of them)."""
    return "5d" if interval == "1m" else "1mo"


def symbol_history(**data):
    return cached_call("yahoo-finance.history", data, _history, ttl.HISTORY_CACHE)


# ---- options -------------------------------------------------------------------------

def _options(symbol, expiration):
    payload = fetch.fetch_options(symbol, _epoch(expiration) if expiration else None)
    result = parsers.parse_options(payload)
    if result is None:
        raise YahooFinanceNotFound(f"symbol {symbol} not found")
    if expiration and expiration not in result["expirations"]:
        listed = ", ".join(result["expirations"][:12]) or "none: this symbol has no options"
        raise ValueError(f"expiration: {symbol} has no chain expiring {expiration}; its expirations: {listed}")
    return result


def symbol_options(**data):
    return cached_call("yahoo-finance.options", data, _options, ttl.OPTIONS_CACHE)


# ---- statements ----------------------------------------------------------------------

def _financials(symbol, statement, period):
    lines = statements.BY_STATEMENT[statement]
    suffix = statements.PERIOD_SUFFIX[period]
    payload = fetch.fetch_timeseries(symbol, [f"{code}_{suffix}" for _, code in lines], STATEMENTS_SINCE, int(time.time()))
    result = parsers.parse_statements(payload, symbol, statement, period, {code: name for name, code in lines})
    if not result["count"]:
        _require(symbol)            # the call answers an unknown symbol and a fund alike: no values
    return result


def symbol_financials(**data):
    return cached_call("yahoo-finance.financials", data, _financials, ttl.FINANCIALS_CACHE)


# ---- insights, similar symbols -------------------------------------------------------

def _insights(symbol):
    result = parsers.parse_insights(fetch.fetch_insights(symbol))
    if result is None:
        _require(symbol)
        raise YahooFinanceNotFound(f"the site has no insights for {symbol}")
    return result


def symbol_insights(**data):
    return cached_call("yahoo-finance.insights", data, _insights, ttl.INSIGHTS_CACHE)


def _similar(symbol):
    scored = parsers.similar_symbols(fetch.fetch_similar(symbol))
    quotes = fetch.fetch_quotes([symbol, *[s for s, _ in scored]])
    if symbol not in {q["symbol"] for q in parsers.parse_quotes(quotes)["quotes"]}:
        raise YahooFinanceNotFound(f"symbol {symbol} not found")
    return parsers.parse_similar(symbol, scored, quotes)


def symbol_similar(**data):
    return cached_call("yahoo-finance.similar", data, _similar, ttl.SIMILAR_CACHE)


# ---- news ----------------------------------------------------------------------------

def _news_page(ask, page):
    """One page of a news list; ask(first, after) is the list's call. The
    first page is asked from the start, a later one by the service's cursor
    in the ranking session of a one-story call: asking page x 20 stories at
    once answers past the ~70th story with empty slots (2026-12-07)."""
    per_page = schemas.NEWS_PER_PAGE
    if page == 1:
        return parsers.parse_news(ask(per_page, None), page, per_page)
    head = ask(1, None)
    session = parsers.news_session(head)
    if not session:                                     # a list of one story or none: nothing past page 1
        return parsers.parse_news(head, page, per_page)
    index = (page - 1) * per_page
    return parsers.parse_news(ask(per_page, fetch.news_cursor(session, index)), page, per_page, first_index=index)


def _symbol_news(symbol, page):
    result = _news_page(lambda first, after: fetch.fetch_ticker_news(symbol, first, after), page)
    if page == 1 and not result["news"]:
        _require(symbol)
    return {"symbol": symbol, "link": refs.quote_link(symbol) + "news/", **result}


def symbol_news(**data):
    return cached_call("yahoo-finance.symbol_news", data, _symbol_news, ttl.NEWS_CACHE)


def _news(page):
    return _news_page(fetch.fetch_home_news, page)


def news_list(**data):
    return cached_call("yahoo-finance.news", data, _news, ttl.NEWS_CACHE)


def _article(article):
    result = parsers.parse_article(fetch.fetch_article(article))
    if result is None:
        raise YahooFinanceNotFound(f"article {article} not found")
    return result


def news_details(**data):
    return cached_call("yahoo-finance.article", data, _article, ttl.ARTICLE_CACHE)


# ---- transcripts and community -------------------------------------------------------

def _ids(symbol):
    """The two ids the site keeps on a symbol's quote: its earnings-call
    provider id and its community board."""
    payload = fetch.fetch_quotes([symbol], fields=["quartrId", "messageBoardId"])
    if not parsers.parse_quotes(payload)["count"]:
        raise YahooFinanceNotFound(f"symbol {symbol} not found")
    return {"quartr_id": parsers.quartr_id(payload), "board_id": parsers.board_id(payload)}


def _symbol_ids(symbol):
    return cached_call("yahoo-finance.ids", {"symbol": symbol}, _ids, ttl.IDS_CACHE)


def _transcript(transcript):
    symbol, kind, event_id = refs.transcript_parts(transcript)
    try:
        quartr = _symbol_ids(symbol)["quartr_id"]
    except YahooFinanceNotFound:
        quartr = None
    if not quartr:
        raise YahooFinanceNotFound(f"transcript {transcript} not found")
    result = parsers.parse_transcript(fetch.fetch_transcript(quartr, kind, event_id), transcript)
    return {"id": result.pop("id"), "symbol": symbol,
            "link": f"{refs.quote_link(symbol)}earnings/{transcript}.html", **result}


def transcript_details(**data):
    return cached_call("yahoo-finance.transcript", data, _transcript, ttl.TRANSCRIPT_CACHE)


def _posts(symbol, sort, page):
    board = _symbol_ids(symbol)["board_id"]
    if not board:
        raise YahooFinanceNotFound(f"{symbol} has no community board")
    per_page = schemas.POSTS_PER_PAGE
    return parsers.parse_posts(fetch.fetch_posts(board, page * per_page, sort), symbol, page, per_page)


def posts_list(**data):
    return cached_call("yahoo-finance.posts", data, _posts, ttl.POSTS_CACHE)


# ---- screeners -----------------------------------------------------------------------

def _screener_list(list, page):
    per_page = refs.SCREENER_PAGE_SIZE
    payload = fetch.fetch_predefined_screener(list, (page - 1) * per_page, per_page)
    return {"list": list.lower(), **parsers.parse_screener(payload, page, per_page)}


def screener_list(**data):
    return cached_call("yahoo-finance.screener_list", data, _screener_list, ttl.SCREENER_CACHE)


def scan_body(data, per_page):
    """The validated scan params -> the body the site's screener takes."""
    rules = refs.SCAN_RULES[data["type"]]
    if "region" in rules["filters"]:
        operands = [{"operator": "eq", "operands": ["region", (data.get("region") or refs.SCAN_DEFAULT_REGION).lower()]}]
    else:
        operands = [{"operator": "eq", "operands": ["currency", refs.SCAN_CRYPTO_CURRENCY]}]
    for name in ("sector", "industry", "exchange"):
        if data.get(name):
            operands.append({"operator": "eq", "operands": [name, data[name]]})
    for name, field in refs.SCAN_RANGES.items():
        low, high = data.get("min_" + name), data.get("max_" + name)
        if low is not None and high is not None:
            operands.append({"operator": "btwn", "operands": [field, low, high]})
        elif low is not None:
            operands.append({"operator": "gt", "operands": [field, low]})
        elif high is not None:
            operands.append({"operator": "lt", "operands": [field, high]})
    sort = refs.SCAN_SORTS[data.get("sort") or rules["sorts"][0]]
    return {"offset": (data["page"] - 1) * per_page, "size": per_page, "sortField": sort,
            "sortType": data["order"].upper(), "quoteType": data["type"],
            "query": {"operator": "AND", "operands": operands}, "userId": "", "userIdType": "guid"}


def _screener_scan(**data):
    per_page = refs.SCREENER_PAGE_SIZE
    result = parsers.parse_screener(fetch.fetch_screener(scan_body(data, per_page)), data["page"], per_page)
    return {"pagination": result["pagination"], "results": result["results"]}


def screener_scan(**data):
    return cached_call("yahoo-finance.screener_scan", data, _screener_scan, ttl.SCREENER_CACHE)


# ---- markets -------------------------------------------------------------------------

def _trending(region):
    scored = parsers.trending_symbols(fetch.fetch_trending(region))
    quotes = fetch.fetch_quotes([s for s, _ in scored]) if scored else None
    return parsers.parse_trending(region, scored, quotes)


def markets_trending(**data):
    return cached_call("yahoo-finance.trending", data, _trending, ttl.TRENDING_CACHE)


def _markets(kind):
    module = refs.MARKET_KINDS[kind]
    if module is None:
        rows = parsers.parse_market_summary(fetch.fetch_market_summary())
    else:
        symbols = parsers.market_symbols(fetch.fetch_market_symbols(module), module)
        rows = parsers.parse_quotes(fetch.fetch_quotes(symbols), asked=symbols)["quotes"] if symbols else []
    return {"kind": kind, "count": len(rows), "quotes": rows}


def markets_list(**data):
    return cached_call("yahoo-finance.markets", data, _markets, ttl.MARKETS_CACHE)


def _sectors():
    return parsers.parse_sectors(fetch.fetch_sectors())


def sectors_list():
    return cached_call("yahoo-finance.sectors", {}, _sectors, ttl.SECTORS_CACHE)


def _sector(sector):
    return parsers.parse_sector(fetch.fetch_sector(sector))


def sectors_details(**data):
    return cached_call("yahoo-finance.sector", data, _sector, ttl.SECTORS_CACHE)


def _industry(industry):
    return parsers.parse_sector(fetch.fetch_industry(industry))


def industries_details(**data):
    return cached_call("yahoo-finance.industry", data, _industry, ttl.SECTORS_CACHE)


# ---- calendars -----------------------------------------------------------------------

CALENDAR_PAGE_SIZE = 100
# entity, the columns asked, the sort, extra filters: what each calendar page of the site sends
_CALENDARS = {
    "earnings": ("sp_earnings", ["ticker", "companyshortname", "eventname", "startdatetime", "startdatetimetype",
                                 "dateisestimate", "epsestimate", "epsactual", "epssurprisepct", "timeZoneShortName",
                                 "gmtOffsetMilliSeconds", "intradaymarketcap"], ("intradaymarketcap", "DESC"),
                 [{"operator": "eq", "operands": ["region", "us"]},
                  {"operator": "or", "operands": [{"operator": "eq", "operands": ["eventtype", "EAD"]},
                                                  {"operator": "eq", "operands": ["eventtype", "ERA"]}]}]),
    "splits": ("splits", ["ticker", "companyshortname", "startdatetime", "optionable", "old_share_worth", "share_worth"],
               ("startdatetime", "DESC"), []),
    "ipo": ("ipo_info", ["ticker", "companyshortname", "exchange_short_name", "startdatetime", "pricefrom", "priceto",
                         "offerprice", "currencyname", "dealtype"],
            ("startdatetime", "DESC"), []),
    "economic": ("economic_event", ["econ_release", "country_code", "startdatetime", "period", "after_release_actual",
                                    "prior_release_actual", "originally_reported_actual"],
                 ("startdatetime", "ASC"), []),
}
_DEFAULT_DAYS = {"earnings": 6, "splits": 6, "ipo": 30, "economic": 0}


def calendar_body(kind, start, end, page):
    """The body of one calendar page: events from `start` to `end`, both days included."""
    entity, columns, (sort, order), extra = _CALENDARS[kind]
    last = date.fromisoformat(end) if end else date.fromisoformat(start) + timedelta(days=_DEFAULT_DAYS[kind])
    operands = [{"operator": "gte", "operands": ["startdatetime", start]},
                {"operator": "lt", "operands": ["startdatetime", (last + timedelta(days=1)).isoformat()]}, *extra]
    return {"sortType": order, "entityIdType": entity, "sortField": sort, "includeFields": columns,
            "query": {"operator": "and", "operands": operands},
            "offset": (page - 1) * CALENDAR_PAGE_SIZE, "size": CALENDAR_PAGE_SIZE}, last.isoformat()


def _calendar(kind, start, end, page):
    body, last = calendar_body(kind, start, end, page)
    result = parsers.parse_calendar(fetch.fetch_calendar(body), page, CALENDAR_PAGE_SIZE)
    return {"start": start, "end": last, **result}


def _calendar_endpoint(kind):
    def endpoint(**data):
        return cached_call(f"yahoo-finance.calendar_{kind}", {"kind": kind, **data}, _calendar, ttl.CALENDAR_CACHE)
    endpoint.__name__ = f"calendar_{kind}"
    return endpoint


calendar_earnings = _calendar_endpoint("earnings")
calendar_splits = _calendar_endpoint("splits")
calendar_ipo = _calendar_endpoint("ipo")
calendar_economic = _calendar_endpoint("economic")
