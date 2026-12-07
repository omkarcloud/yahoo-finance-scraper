"""Marshmallow request schemas for every /yahoo-finance/* route.

ONE param per input, never a sibling `url` / `id` pair:

    symbol      a ticker as Yahoo Finance writes it (AAPL, BRK-B, RELIANCE.NS,
                ^GSPC, EURUSD=X, GC=F, BTC-USD) OR a finance.yahoo.com quote link
    symbols     up to 500 of them, comma-separated
    article     a finance.yahoo.com article link OR its slug
    transcript  a transcript link from symbols/transcripts OR its id

A value the site would silently ignore is refused here: an unknown list,
sort or type is a 400 naming the field.
"""
from datetime import date

from marshmallow import ValidationError, fields, missing, validates_schema

import config
from schema_fields import (BaseSchema, ChoiceField, CountryCodeField, DateField, Flag, NonNegativeNumber, PageField,
                           QueryField, RefField, StrippedString)
from yahoo_finance import refs

SEARCH_PER_PAGE = 25          # the site's own lookup page
SEARCH_MAX_PAGE = 400         # start offsets from 10,000 on are refused
SCREENER_MAX_PAGE = refs.SCREENER_MAX_ROWS // refs.SCREENER_PAGE_SIZE
CALENDAR_MAX_PAGE = 100
NEWS_PER_PAGE = 20
SYMBOL_NEWS_MAX_PAGE = 10     # the news service ranks 200 stories for a ticker
NEWS_MAX_PAGE = 5             # and 100 for the market stream
POSTS_PER_PAGE = 50
POSTS_MAX_PAGE = 10           # 500 posts answered in one call


class SymbolField(RefField):
    resolver = staticmethod(refs.resolve_symbol)


class ArticleField(RefField):
    resolver = staticmethod(refs.resolve_article)


class TranscriptField(RefField):
    resolver = staticmethod(refs.resolve_transcript)


class SymbolsField(fields.Field):
    """'AAPL, msft,https://finance.yahoo.com/quote/SPY/' -> ['AAPL', 'MSFT', 'SPY'] (deduped, order kept)."""

    def _deserialize(self, value, attr, data, **kwargs):
        items = []
        for raw in str(value or "").split(","):
            if not raw.strip():
                continue
            try:
                symbol = refs.resolve_symbol(raw)
            except ValueError as e:
                raise ValidationError(f"'{raw.strip()[:40]}' {e}")
            if symbol not in items:
                items.append(symbol)
        if not items:
            raise ValidationError("Give at least one symbol.")
        if len(items) > config.YAHOO_FINANCE_MAX_SYMBOLS:
            raise ValidationError(f"At most {config.YAHOO_FINANCE_MAX_SYMBOLS} symbols.")
        return items


class SlugField(StrippedString):
    """A sector / industry key, or its name: 'Consumer Electronics' -> 'consumer-electronics'."""

    def _deserialize(self, value, attr, data, **kwargs):
        value = super()._deserialize(value, attr, data, **kwargs)
        if value is None:
            return None
        try:
            return refs.slug(value)
        except ValueError as e:
            raise ValidationError(str(e))


_SYMBOL = {"description": "ticker symbol as Yahoo Finance writes it (AAPL, BRK-B, ^GSPC, BTC-USD, EURUSD=X), or a finance.yahoo.com quote link"}


class SymbolSchema(BaseSchema):
    symbol = SymbolField(metadata=_SYMBOL)


class SearchSchema(BaseSchema):
    query = QueryField(metadata={"description": "company name, fund name or ticker to search for"})
    type = ChoiceField(refs.LOOKUP_TYPES, load_default=refs.LOOKUP_TYPES["all"], metadata={
        "description": "kind of instrument: all (default), equity, etf, mutual_fund, index, currency, future, cryptocurrency, private_company"})
    page = PageField(max_page=SEARCH_MAX_PAGE, metadata={"description": "page number, 25 results a page"})


class SuggestionsSchema(BaseSchema):
    query = QueryField(metadata={"description": "name, ticker or ISIN typed in the search box"})


class QuoteSchema(BaseSchema):
    symbols = SymbolsField(required=True, metadata={
        "description": "up to 500 ticker symbols or quote links, comma-separated (AAPL,MSFT,BTC-USD)"})


class HistorySchema(BaseSchema):
    symbol = SymbolField(metadata=_SYMBOL)
    interval = ChoiceField(refs.INTERVALS, load_default="1d", metadata={
        "description": "bar size: 1m, 2m, 5m, 15m, 30m, 60m, 90m, 1h, 4h, 1d (default), 5d, 1wk, 1mo, 3mo"})
    range = ChoiceField(refs.RANGES, metadata={
        "description": "how far back from now: 1d, 5d, 1mo (default; 5d for 1m bars), 3mo, 6mo, 1y, 2y, 5y, 10y, ytd, max. Leave out when start is given"})
    start = DateField(bound="past", metadata={"description": "first day of the span, YYYY-MM-DD (instead of range)"})
    end = DateField(metadata={"description": "last day of the span, YYYY-MM-DD (default: today); needs start"})
    include_pre_post = Flag(load_default=False, metadata={
        "description": "true adds the bars of pre-market and after-hours trading to an intraday interval"})

    @validates_schema
    def _one_span(self, data, **kwargs):
        if data.get("range") and data.get("start"):
            raise ValidationError("Give range or start, not both.", "range")
        if data.get("end") and not data.get("start"):
            raise ValidationError("end needs start.", "end")
        if data.get("start") and data.get("end") and data["end"] < data["start"]:
            raise ValidationError("end is before start.", "end")
        if data.get("include_pre_post") and data.get("interval") not in refs.INTRADAY:
            raise ValidationError("Pre-market and after-hours bars exist only for an intraday interval (1m to 4h).",
                                  "include_pre_post")


class FinancialsSchema(BaseSchema):
    symbol = SymbolField(metadata=_SYMBOL)
    statement = ChoiceField(refs.STATEMENTS, load_default="income", metadata={
        "description": "which statement: income (default), balance_sheet, cash_flow"})
    period = ChoiceField(refs.PERIODS, load_default="annual", metadata={
        "description": "annual (default), quarterly, or trailing (the last twelve months; income and cash_flow only)"})

    @validates_schema
    def _no_trailing_balance_sheet(self, data, **kwargs):
        if data.get("statement") == "balance_sheet" and data.get("period") == "trailing":
            raise ValidationError("A balance sheet has no trailing period: use annual or quarterly.", "period")


class OptionsSchema(BaseSchema):
    symbol = SymbolField(metadata=_SYMBOL)
    expiration = DateField(metadata={
        "description": "expiry date of the chain, YYYY-MM-DD, one of the answer's expirations (default: the nearest)"})


class TranscriptSchema(BaseSchema):
    transcript = TranscriptField(metadata={
        "description": "transcript link from symbols/transcripts, or its id (AAPL-Q4-2026-earnings_call-702819)"})


class SymbolNewsSchema(BaseSchema):
    symbol = SymbolField(metadata=_SYMBOL)
    page = PageField(max_page=SYMBOL_NEWS_MAX_PAGE, metadata={"description": "page number, 20 stories a page (the site ranks 200 for a symbol)"})


class PostsSchema(BaseSchema):
    symbol = SymbolField(metadata=_SYMBOL)
    sort = ChoiceField(refs.POST_SORTS, load_default=refs.POST_SORTS["newest"], metadata={"description": "newest (default) or top (most upvoted)"})
    page = PageField(max_page=POSTS_MAX_PAGE, metadata={"description": "page number, 50 posts a page"})


class ScreenerListSchema(BaseSchema):
    list = ChoiceField(refs.SCREENER_LISTS, required=True, load_default=missing, metadata={
        "description": "ready-made screener: most_actives, day_gainers, day_losers, top_etfs_us, top_mutual_funds, all_cryptocurrencies_us, most_shorted_stocks, undervalued_large_caps, ... (the error of a wrong value lists all 21)"})
    page = PageField(max_page=SCREENER_MAX_PAGE, metadata={"description": "page number, 100 rows a page"})


def _bound(name, what):
    return NonNegativeNumber(metadata={"description": f"{name} {what}"})


class ScreenerScanSchema(BaseSchema):
    type = ChoiceField(refs.SCAN_TYPES, load_default=refs.SCAN_TYPES["equity"], metadata={
        "description": "kind of instrument: equity (default), etf, mutual_fund, cryptocurrency, index, future"})
    region = CountryCodeField(metadata={"description": "2-letter country of the listing (default US; GB, IN, DE, ...); not for cryptocurrency"})
    sector = ChoiceField(refs.SECTORS, metadata={
        "description": "sector key (equity only): technology, financial-services, healthcare, energy, ... (sectors/list has all 11)"})
    min_net_assets = _bound("lowest", "net assets of the fund (etf and mutual_fund only)")
    max_net_assets = _bound("highest", "net assets of the fund (etf and mutual_fund only)")
    industry = StrippedString(metadata={"description": "industry name as the site writes it (equity only), e.g. Consumer Electronics"})
    exchange = StrippedString(metadata={"description": "exchange code as in a quote's exchange.code, e.g. NMS (Nasdaq), NYQ (NYSE), LSE"})
    min_market_cap = _bound("lowest", "market value (equity and cryptocurrency only)")
    max_market_cap = _bound("highest", "market value (equity and cryptocurrency only)")
    min_price = _bound("lowest", "share price")
    max_price = _bound("highest", "share price")
    min_change_percent = fields.Float(load_default=None, metadata={"description": "lowest change of the day in percent (-5 = down 5% or better)"})
    max_change_percent = fields.Float(load_default=None, metadata={"description": "highest change of the day in percent"})
    min_volume = _bound("lowest", "number of shares traded today (not for mutual_fund)")
    max_volume = _bound("highest", "number of shares traded today (not for mutual_fund)")
    min_pe_ratio = _bound("lowest", "price-to-earnings ratio of the last twelve months (equity only)")
    max_pe_ratio = _bound("highest", "price-to-earnings ratio of the last twelve months (equity only)")
    min_dividend_yield = _bound("lowest", "forward dividend yield in percent (equity only)")
    max_dividend_yield = _bound("highest", "forward dividend yield in percent (equity only)")
    min_beta = fields.Float(load_default=None, metadata={"description": "lowest beta (equity only)"})
    max_beta = fields.Float(load_default=None, metadata={"description": "highest beta (equity only)"})
    sort = ChoiceField(list(refs.SCAN_SORTS), metadata={
        "description": "order by market_cap (equity, cryptocurrency), net_assets (etf, mutual_fund), change_percent, volume or price; default: the first one the type has"})
    order = ChoiceField(["desc", "asc"], load_default="desc", metadata={"description": "desc (default) or asc"})
    page = PageField(max_page=SCREENER_MAX_PAGE, metadata={"description": "page number, 100 rows a page"})

    @validates_schema
    def _filters_fit(self, data, **kwargs):
        rules = refs.SCAN_RULES[data["type"]]
        kind = next(k for k, v in refs.SCAN_TYPES.items() if v == data["type"])
        for name in ("region", "sector", "industry", "exchange"):
            if data.get(name) is not None and name not in rules["filters"]:
                raise ValidationError(f"type={kind} has no {name} filter.", name)
        for name in refs.SCAN_RANGES:
            low, high = data.get("min_" + name), data.get("max_" + name)
            for bound, value in (("min_", low), ("max_", high)):
                if value is not None and name not in rules["ranges"]:
                    raise ValidationError(f"type={kind} has no {name} filter.", bound + name)
            if low is not None and high is not None and low > high:
                raise ValidationError(f"max_{name} is below min_{name}.", "max_" + name)
        if data.get("sort") and data["sort"] not in rules["sorts"]:
            raise ValidationError(f"type={kind} is ordered by one of: {', '.join(rules['sorts'])}.", "sort")


class TrendingSchema(BaseSchema):
    region = CountryCodeField(load_default="US", metadata={
        "description": "2-letter country whose trending symbols to list (default US; also GB, IN, DE, JP, AU, CA, FR, BR, ...)"})


class MarketsListSchema(BaseSchema):
    kind = ChoiceField(list(refs.MARKET_KINDS), load_default="summary", metadata={
        "description": "summary (default: the indexes and futures in the site's header), world-indices, currencies, commodities, bonds"})


class EmptySchema(BaseSchema):
    pass


class SectorSchema(BaseSchema):
    sector = ChoiceField(list(refs.SECTORS), required=True, load_default=missing, metadata={
        "description": "sector key from sectors/list: technology, financial-services, healthcare, consumer-cyclical, ..."})


class IndustrySchema(BaseSchema):
    industry = SlugField(required=True, metadata={
        "description": "industry key from sectors/details (consumer-electronics, semiconductors), or its name"})


def _calendar(days, what, max_days=366):
    class CalendarSchema(BaseSchema):
        start = DateField(default_days_ahead=0, metadata={"description": "first day, YYYY-MM-DD (default: today)"})
        end = DateField(metadata={"description": f"last day, YYYY-MM-DD (default: {what}; at most {max_days} days after start)"})
        page = PageField(max_page=CALENDAR_MAX_PAGE, metadata={"description": "page number, 100 events a page"})

        @validates_schema
        def _span(self, data, **kwargs):
            if data.get("end") and data.get("start") and data["end"] < data["start"]:
                raise ValidationError("end is before start.", "end")
            if data.get("end") and data.get("start") and \
                    (date.fromisoformat(data["end"]) - date.fromisoformat(data["start"])).days > max_days:
                raise ValidationError(f"The span is at most {max_days} days.", "end")
    CalendarSchema.DEFAULT_DAYS = days
    CalendarSchema.MAX_DAYS = max_days
    return CalendarSchema


# Earnings: at most a month. A longer span can hold two reports of one company,
# and the site then counts companies, not reports: a page carries more than
# 100 events and the total falls short (Aug to Nov 2026: 5,364 stated, 7,823
# reports; a week is exact). Owner's decision, 2026-12-07.
EarningsCalendarSchema = _calendar(6, "six days after start", max_days=31)
SplitsCalendarSchema = _calendar(6, "six days after start")
IpoCalendarSchema = _calendar(30, "thirty days after start")
EconomicCalendarSchema = _calendar(0, "the same day")


class NewsListSchema(BaseSchema):
    page = PageField(max_page=NEWS_MAX_PAGE, metadata={"description": "page number, 20 stories a page (the site ranks 100)"})


class ArticleSchema(BaseSchema):
    article = ArticleField(metadata={
        "description": "finance.yahoo.com article link (from news/list or symbols/news), or its slug"})
