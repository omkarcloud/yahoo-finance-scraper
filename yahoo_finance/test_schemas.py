"""Offline tests for the /yahoo-finance/* request schemas and the request
bodies built from them.

    python -m pytest yahoo_finance/test_schemas.py -q
"""
import os
import sys
from datetime import date, timedelta

import pytest
from marshmallow import ValidationError

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config  # noqa: E402
from yahoo_finance import api, refs, schemas  # noqa: E402

ALL_SCHEMAS = [
    schemas.SymbolSchema, schemas.SearchSchema, schemas.SuggestionsSchema, schemas.QuoteSchema, schemas.HistorySchema,
    schemas.FinancialsSchema, schemas.OptionsSchema, schemas.TranscriptSchema, schemas.SymbolNewsSchema,
    schemas.PostsSchema, schemas.ScreenerListSchema, schemas.ScreenerScanSchema, schemas.TrendingSchema,
    schemas.MarketsListSchema, schemas.EmptySchema, schemas.SectorSchema, schemas.IndustrySchema,
    schemas.EarningsCalendarSchema, schemas.SplitsCalendarSchema, schemas.IpoCalendarSchema,
    schemas.EconomicCalendarSchema, schemas.NewsListSchema, schemas.ArticleSchema,
]
TODAY = date.today()


def refused(schema, params):
    """The names of the params a request is refused for."""
    with pytest.raises(ValidationError) as error:
        schema().load(params)
    return set(error.value.messages)


def message(schema, params, name):
    with pytest.raises(ValidationError) as error:
        schema().load(params)
    return " ".join(error.value.messages[name])


@pytest.mark.parametrize("schema", ALL_SCHEMAS)
def test_every_field_has_a_description(schema):
    for name, field in schema().fields.items():
        assert field.metadata.get("description"), f"{schema.__name__}.{name}"


@pytest.mark.parametrize("schema", ALL_SCHEMAS)
def test_unknown_param_is_refused(schema):
    assert "bogus" in refused(schema, {"bogus": "1"})


# ---- one param per input -------------------------------------------------------------

def test_symbol_takes_a_ticker_or_a_link():
    assert schemas.SymbolSchema().load({"symbol": " brk-b "}) == {"symbol": "BRK-B"}
    assert schemas.SymbolSchema().load({"symbol": "https://finance.yahoo.com/quote/%5EGSPC/history/"}) == {"symbol": "^GSPC"}
    assert refused(schemas.SymbolSchema, {}) == {"symbol"}
    assert refused(schemas.SymbolSchema, {"symbol": "not a symbol!"}) == {"symbol"}
    assert refused(schemas.SymbolSchema, {"symbol": "https://example.com/quote/AAPL"}) == {"symbol"}


def test_symbols_list():
    load = schemas.QuoteSchema().load
    assert load({"symbols": "aapl, msft,https://finance.yahoo.com/quote/SPY/,AAPL,"}) == {"symbols": ["AAPL", "MSFT", "SPY"]}
    assert refused(schemas.QuoteSchema, {}) == {"symbols"}
    assert message(schemas.QuoteSchema, {"symbols": " , "}, "symbols") == "Give at least one symbol."
    assert "'no good'" in message(schemas.QuoteSchema, {"symbols": "AAPL,no good"}, "symbols")
    many = ",".join(f"A{i}" for i in range(config.YAHOO_FINANCE_MAX_SYMBOLS + 1))
    assert message(schemas.QuoteSchema, {"symbols": many}, "symbols") == f"At most {config.YAHOO_FINANCE_MAX_SYMBOLS} symbols."
    assert len(load({"symbols": many.rsplit(",", 1)[0]})["symbols"]) == config.YAHOO_FINANCE_MAX_SYMBOLS


def test_article_and_transcript():
    slug = "warren-buffett-said-wrong-ibm-024700788"
    link = f"https://finance.yahoo.com/markets/stocks/articles/{slug}.html"
    assert schemas.ArticleSchema().load({"article": link}) == {"article": slug}
    assert schemas.ArticleSchema().load({"article": slug}) == {"article": slug}
    assert refused(schemas.ArticleSchema, {"article": "https://example.com/a-story-123456.html"}) == {"article"}
    assert refused(schemas.ArticleSchema, {}) == {"article"}
    transcript = "AAPL-Q4-2026-earnings_call-702819"
    link = f"https://finance.yahoo.com/quote/AAPL/earnings/{transcript}.html"
    assert schemas.TranscriptSchema().load({"transcript": link}) == {"transcript": transcript}
    assert schemas.TranscriptSchema().load({"transcript": transcript}) == {"transcript": transcript}
    assert refused(schemas.TranscriptSchema, {"transcript": "AAPL"}) == {"transcript"}


# ---- search --------------------------------------------------------------------------

def test_search():
    load = schemas.SearchSchema().load
    assert load({"query": " apple "}) == {"query": "apple", "type": "all", "page": 1}
    assert load({"query": "apple", "type": "mutual_fund", "page": "3"}) == {"query": "apple", "type": "mutualfund", "page": 3}
    assert refused(schemas.SearchSchema, {}) == {"query"}
    assert refused(schemas.SearchSchema, {"query": "apple", "type": "bond"}) == {"type"}
    assert refused(schemas.SearchSchema, {"query": "apple", "page": str(schemas.SEARCH_MAX_PAGE + 1)}) == {"page"}
    assert refused(schemas.SearchSchema, {"query": "apple", "page": "0"}) == {"page"}
    assert schemas.SuggestionsSchema().load({"query": "US0378331005"}) == {"query": "US0378331005"}
    # a default is the token the site takes, like a value that went through the choices
    assert set(refs.LOOKUP_TYPES.values()) >= {load({"query": "a"})["type"], load({"query": "a", "type": "etf"})["type"]}


# ---- history, statements, options ----------------------------------------------------

def test_history():
    load = schemas.HistorySchema().load
    assert load({"symbol": "aapl"}) == {"symbol": "AAPL", "interval": "1d", "range": None, "start": None, "end": None,
                                        "include_pre_post": False}
    assert load({"symbol": "AAPL", "interval": "1wk", "range": "max"})["range"] == "max"
    span = load({"symbol": "AAPL", "start": "2020-01-01", "end": "2020-12-31"})
    assert (span["start"], span["end"]) == ("2020-01-01", "2020-12-31")
    assert load({"symbol": "AAPL", "interval": "5m", "include_pre_post": "true"})["include_pre_post"] is True
    assert refused(schemas.HistorySchema, {"symbol": "AAPL", "interval": "7m"}) == {"interval"}
    assert refused(schemas.HistorySchema, {"symbol": "AAPL", "range": "3y"}) == {"range"}
    assert message(schemas.HistorySchema, {"symbol": "AAPL", "range": "1y", "start": "2020-01-01"}, "range") == \
        "Give range or start, not both."
    assert message(schemas.HistorySchema, {"symbol": "AAPL", "end": "2020-01-01"}, "end") == "end needs start."
    assert message(schemas.HistorySchema, {"symbol": "AAPL", "start": "2020-02-01", "end": "2020-01-01"}, "end") == \
        "end is before start."
    assert refused(schemas.HistorySchema, {"symbol": "AAPL", "include_pre_post": "true"}) == {"include_pre_post"}
    assert refused(schemas.HistorySchema, {"symbol": "AAPL", "start": (TODAY + timedelta(days=30)).isoformat()}) == {"start"}
    assert refused(schemas.HistorySchema, {"symbol": "AAPL", "start": "01/02/2020"}) == {"start"}


def test_financials_and_options():
    load = schemas.FinancialsSchema().load
    assert load({"symbol": "AAPL"}) == {"symbol": "AAPL", "statement": "income", "period": "annual"}
    assert load({"symbol": "AAPL", "statement": "cash_flow", "period": "trailing"})["period"] == "trailing"
    assert refused(schemas.FinancialsSchema, {"symbol": "AAPL", "statement": "equity"}) == {"statement"}
    assert message(schemas.FinancialsSchema, {"symbol": "AAPL", "statement": "balance_sheet", "period": "trailing"},
                   "period").startswith("A balance sheet has no trailing period")
    assert schemas.OptionsSchema().load({"symbol": "AAPL"}) == {"symbol": "AAPL", "expiration": None}
    assert schemas.OptionsSchema().load({"symbol": "AAPL", "expiration": "2027-01-15"})["expiration"] == "2027-01-15"
    assert refused(schemas.OptionsSchema, {"symbol": "AAPL", "expiration": "next friday"}) == {"expiration"}


# ---- news, posts ---------------------------------------------------------------------

def test_news_and_posts():
    assert schemas.SymbolNewsSchema().load({"symbol": "msft", "page": "10"}) == {"symbol": "MSFT", "page": 10}
    assert refused(schemas.SymbolNewsSchema, {"symbol": "MSFT", "page": "11"}) == {"page"}
    assert schemas.NewsListSchema().load({}) == {"page": 1}
    assert refused(schemas.NewsListSchema, {"page": "6"}) == {"page"}
    assert schemas.PostsSchema().load({"symbol": "AAPL"}) == {"symbol": "AAPL", "sort": "TIME_DESC", "page": 1}
    assert schemas.PostsSchema().load({"symbol": "AAPL", "sort": "top"})["sort"] == "VOTE_DESC"
    assert refused(schemas.PostsSchema, {"symbol": "AAPL", "sort": "oldest"}) == {"sort"}
    assert refused(schemas.PostsSchema, {"symbol": "AAPL", "page": "11"}) == {"page"}


# ---- screeners -----------------------------------------------------------------------

def test_screener_list():
    load = schemas.ScreenerListSchema().load
    assert load({"list": "most_actives"}) == {"list": "MOST_ACTIVES", "page": 1}
    assert load({"list": "Day_Gainers", "page": "2"})["list"] == "DAY_GAINERS"
    assert refused(schemas.ScreenerListSchema, {}) == {"list"}
    wrong = message(schemas.ScreenerListSchema, {"list": "best_stocks"}, "list")
    assert all(name in wrong for name in refs.SCREENER_LISTS) and len(refs.SCREENER_LISTS) == 21
    assert refused(schemas.ScreenerListSchema, {"list": "most_actives", "page": str(schemas.SCREENER_MAX_PAGE + 1)}) == {"page"}


def test_screener_scan_defaults_and_body():
    data = schemas.ScreenerScanSchema().load({})
    assert (data["type"], data["region"], data["sort"], data["order"], data["page"]) == ("EQUITY", None, None, "desc", 1)
    assert api.scan_body(data, 100) == {
        "offset": 0, "size": 100, "sortField": "intradaymarketcap", "sortType": "DESC", "quoteType": "EQUITY",
        "query": {"operator": "AND", "operands": [{"operator": "eq", "operands": ["region", "us"]}]},
        "userId": "", "userIdType": "guid"}
    data = schemas.ScreenerScanSchema().load({
        "region": "gb", "sector": "technology", "min_market_cap": "1000000000", "max_pe_ratio": "20",
        "min_price": "5", "max_price": "50", "sort": "volume", "order": "asc", "page": "3"})
    body = api.scan_body(data, 100)
    assert (body["offset"], body["sortField"], body["sortType"]) == (200, "dayvolume", "ASC")
    assert body["query"]["operands"] == [
        {"operator": "eq", "operands": ["region", "gb"]},
        {"operator": "eq", "operands": ["sector", "Technology"]},
        {"operator": "gt", "operands": ["intradaymarketcap", 1000000000]},
        {"operator": "btwn", "operands": ["intradayprice", 5, 50]},
        {"operator": "lt", "operands": ["peratio.lasttwelvemonths", 20]},
    ]


def test_screener_scan_by_type():
    load = schemas.ScreenerScanSchema().load
    funds = api.scan_body(load({"type": "etf", "min_net_assets": "1000000000"}), 100)
    assert (funds["quoteType"], funds["sortField"]) == ("ETF", "fundnetassets")
    assert {"operator": "gt", "operands": ["fundnetassets", 1000000000]} in funds["query"]["operands"]
    crypto = api.scan_body(load({"type": "cryptocurrency"}), 100)
    assert crypto["quoteType"] == "CRYPTOCURRENCY"
    assert crypto["query"]["operands"] == [{"operator": "eq", "operands": ["currency", "USD"]}]      # no region there
    # every type builds a body: its first sort is its default
    for kind, upstream in refs.SCAN_TYPES.items():
        body = api.scan_body(load({"type": kind}), 100)
        assert body["sortField"] == refs.SCAN_SORTS[refs.SCAN_RULES[upstream]["sorts"][0]] and body["query"]["operands"]
    assert message(schemas.ScreenerScanSchema, {"type": "etf", "sector": "technology"}, "sector") == "type=etf has no sector filter."
    assert message(schemas.ScreenerScanSchema, {"type": "cryptocurrency", "region": "US"}, "region") == \
        "type=cryptocurrency has no region filter."
    assert message(schemas.ScreenerScanSchema, {"type": "mutual_fund", "min_pe_ratio": "5"}, "min_pe_ratio") == \
        "type=mutual_fund has no pe_ratio filter."
    assert "ordered by one of: net_assets" in message(schemas.ScreenerScanSchema, {"type": "etf", "sort": "market_cap"}, "sort")
    assert message(schemas.ScreenerScanSchema, {"min_price": "50", "max_price": "5"}, "max_price") == "max_price is below min_price."
    assert refused(schemas.ScreenerScanSchema, {"type": "bond"}) == {"type"}
    assert refused(schemas.ScreenerScanSchema, {"sector": "tech"}) == {"sector"}
    assert refused(schemas.ScreenerScanSchema, {"min_volume": "-1"}) == {"min_volume"}
    assert refused(schemas.ScreenerScanSchema, {"order": "up"}) == {"order"}


# ---- markets, sectors ----------------------------------------------------------------

def test_markets_and_sectors():
    assert schemas.TrendingSchema().load({}) == {"region": "US"}
    assert schemas.TrendingSchema().load({"region": "in"}) == {"region": "IN"}
    assert refused(schemas.TrendingSchema, {"region": "India"}) == {"region"}
    assert schemas.MarketsListSchema().load({}) == {"kind": "summary"}
    assert schemas.MarketsListSchema().load({"kind": "world-indices"}) == {"kind": "world-indices"}
    assert refused(schemas.MarketsListSchema, {"kind": "stocks"}) == {"kind"}
    assert schemas.EmptySchema().load({}) == {}
    assert schemas.SectorSchema().load({"sector": "Technology"}) == {"sector": "technology"}
    assert refused(schemas.SectorSchema, {}) == {"sector"}
    assert refused(schemas.SectorSchema, {"sector": "software"}) == {"sector"}
    assert schemas.IndustrySchema().load({"industry": "Consumer Electronics"}) == {"industry": "consumer-electronics"}
    assert schemas.IndustrySchema().load({"industry": "semiconductors"}) == {"industry": "semiconductors"}
    assert refused(schemas.IndustrySchema, {}) == {"industry"}
    assert refused(schemas.IndustrySchema, {"industry": "!!!"}) == {"industry"}


# ---- calendars -----------------------------------------------------------------------

@pytest.mark.parametrize("schema", [schemas.EarningsCalendarSchema, schemas.SplitsCalendarSchema,
                                    schemas.IpoCalendarSchema, schemas.EconomicCalendarSchema])
def test_calendar_params(schema):
    assert schema().load({}) == {"start": TODAY.isoformat(), "end": None, "page": 1}
    assert schema().load({"start": "2026-12-07", "end": "2026-12-11", "page": "2"}) == {
        "start": "2026-12-07", "end": "2026-12-11", "page": 2}
    assert message(schema, {"start": "2026-12-07", "end": "2026-12-01"}, "end") == "end is before start."
    assert message(schema, {"start": "2026-01-01", "end": "2027-06-01"}, "end") == f"The span is at most {schema.MAX_DAYS} days."
    assert refused(schema, {"start": "next week"}) == {"start"}
    assert refused(schema, {"page": str(schemas.CALENDAR_MAX_PAGE + 1)}) == {"page"}


def test_earnings_span_is_a_month_at_most():
    # past a month one company can report twice, and the site then counts companies, not reports
    assert schemas.EarningsCalendarSchema.MAX_DAYS == 31
    assert schemas.EarningsCalendarSchema().load({"start": "2026-11-01", "end": "2026-12-02"})["end"] == "2026-12-02"
    assert message(schemas.EarningsCalendarSchema, {"start": "2026-11-01", "end": "2026-12-03"}, "end") == \
        "The span is at most 31 days."
    for schema in (schemas.SplitsCalendarSchema, schemas.IpoCalendarSchema, schemas.EconomicCalendarSchema):
        assert schema.MAX_DAYS == 366 and schema().load({"start": "2026-01-01", "end": "2026-12-31"})["end"] == "2026-12-31"


def test_calendar_body():
    body, last = api.calendar_body("earnings", "2026-12-07", None, 1)
    assert last == "2026-12-13" and (body["offset"], body["size"]) == (0, api.CALENDAR_PAGE_SIZE)
    assert body["query"]["operands"][:2] == [{"operator": "gte", "operands": ["startdatetime", "2026-12-07"]},
                                             {"operator": "lt", "operands": ["startdatetime", "2026-12-14"]}]
    body, last = api.calendar_body("economic", "2026-12-07", None, 3)                # one day
    assert last == "2026-12-07" and body["offset"] == 2 * api.CALENDAR_PAGE_SIZE
    assert body["query"]["operands"][1]["operands"][1] == "2026-12-08"
    assert api.calendar_body("ipo", "2026-12-07", None, 1)[1] == "2027-01-06"
    assert api.calendar_body("splits", "2026-12-07", "2026-12-31", 1)[1] == "2026-12-31"
    # the default span the docs name is the one the body uses
    for kind, schema in (("earnings", schemas.EarningsCalendarSchema), ("splits", schemas.SplitsCalendarSchema),
                         ("ipo", schemas.IpoCalendarSchema), ("economic", schemas.EconomicCalendarSchema)):
        assert api._DEFAULT_DAYS[kind] == schema.DEFAULT_DAYS
        assert len({body["entityIdType"] for body in [api.calendar_body(kind, "2026-12-07", None, 1)[0]]}) == 1
