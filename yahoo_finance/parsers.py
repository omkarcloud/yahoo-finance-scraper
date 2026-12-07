"""Raw Yahoo Finance answers -> clean dicts for every /yahoo-finance/* endpoint.

Pure functions, no I/O. The fixtures in yahoo_finance/fixtures/ are the raw
answers of the site's own data calls, captured on 2026-12-05 through
yahoo_finance/fetch.py.

How a raw value is read (tidy):
  * the site wraps a number as {"raw": 1.5, "fmt": "1.50"}: the raw number
    is kept, and an empty wrapper {} is null
  * a date arrives as epoch seconds: it becomes ISO text, a bare date
    (2026-12-01) when it has no clock time, else UTC (2026-12-01T14:30:00Z)
  * keys become snake_case, `...Url` becomes `..._link`, a true/false value
    reads as a question (is_tradeable)
  * units: a key that says percent holds a percentage (-0.28 is -0.28%);
    yields, margins, returns, ratios and weights are fractions (0.0031 is
    0.31%). The site mixes the two in its own answers; the tables below
    name the fields that are converted.
"""
import base64
import json
import math
import re
import struct

from scraper_utils.dates import epoch_utc, iso_utc
from scraper_utils.text import clean, html_to_text, multiline
from scraper_utils.values import as_dict, as_list, g, number
from yahoo_finance.refs import SITE, quote_link, slug

_ISO_DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_CAMEL_RE = re.compile(r"(?<=[a-z])(?=[A-Z0-9])|(?<=[0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
_CODE_RE = re.compile(r"^[A-Z]+:\S+$")         # a category code where a name is due (YCT:001000323)
EPOCH_FLOOR = 100_000_000       # 1973: a smaller number under a date key is not a date

# Internal ids, display copies of another field and bookkeeping.
DROP = {
    "maxAge", "priceHint", "language", "region", "triggerable", "customPriceAlertConfidence", "esgPopulated",
    "sourceInterval", "messageBoardId", "s3Url", "__typename", "regularMarketDayRange", "fiftyTwoWeekRange",
    "typeDisp", "expireIsoDate", "dispSecIndFlag", "uuid",
    "quartrId", "hasMiniOptions", "pageViews", "tradeable_", "sectorDisp", "industryDisp", "isYahooFinance",
    "researchReports", "upsell", "upsellSearchDD", "reports", "secReports", "underlyingExchangeSymbol",
}
RENAME = {
    "url": "link", "shortName": "name", "shortname": "name", "longname": "long_name", "quoteType": "type",
    "52WeekChange": "fifty_two_week_change", "SandP52WeekChange": "sp500_fifty_two_week_change",
    "7daysAgo": "seven_days_ago", "30daysAgo": "thirty_days_ago", "60daysAgo": "sixty_days_ago",
    "90daysAgo": "ninety_days_ago", "upLast7days": "up_last_7_days", "upLast30days": "up_last_30_days",
    "downLast7Days": "down_last_7_days", "downLast30days": "down_last_30_days", "downLast90days": "down_last_90_days",
    "regMarketChangePercent": "regular_market_change_percent", "gmtOffSetMilliseconds": "gmt_offset_ms",
    "gmtOffsetMilliSeconds": "gmt_offset_ms", "firstTradeDateMilliseconds": "first_trade_date",
    "firstTradeDateEpochUtc": "first_trade_date", "exchDisp": "exchange_name", "fullExchangeName": "exchange_name",
    "exchangeDataDelayedBy": "delayed_by_minutes", "longBusinessSummary": "description", "fullTimeEmployees": "employees",
    "irWebsite": "investor_relations_website", "pctHeld": "percent_held", "pctChange": "percent_change",
    "surprisePct": "surprise_percent", "ytdReturnPct": "ytd_return", "fiveYrAvgReturnPct": "five_year_average_return",
    "epochGradeDate": "date", "epochDate": "date_time", "address1": "line1", "address2": "line2",
    "startdate": "start_date", "edgarUrl": "link", "tradeable": "is_tradeable", "cryptoTradeable": "is_crypto_tradeable",
    "contractSymbol": "contract_symbol", "inTheMoney": "is_in_the_money", "percentChange": "change_percent",
    "private": "is_private", "creator": "is_creator", "optionable": "is_optionable",
    "commentsAllowed": "are_comments_allowed", "morningStarOverallRating": "morningstar_overall_rating",
    "morningStarRiskRating": "morningstar_risk_rating", "morningStarReturnRating": "morningstar_return_rating",
    "governanceEpochDate": "governance_date", "compensationAsOfEpochDate": "compensation_as_of_date",
    "latestTransDate": "latest_transaction_date", "trendingScore": "trending_score",
    "lastTradeDate": "last_trade_at", "EBITDA": "ebitda", "EBIT": "ebit", "date_epoch_ms": "date",
}
# Fractions under a key that says percent (formatted=false answers): x 100.
FRACTION_AS_PERCENT = {"fiftyTwoWeekLowChangePercent", "fiftyTwoWeekHighChangePercent", "fiftyDayAverageChangePercent",
                       "twoHundredDayAverageChangePercent"}
# Percentages under a key that names a yield, a return or a ratio (formatted=false answers): / 100.
PERCENT_AS_FRACTION = {"dividendYield", "ytdReturn", "trailingThreeMonthReturns", "trailingThreeMonthNavReturns",
                       "netExpenseRatio"}
# The same in a wrapped answer: the one yield the site keeps as a percentage.
WRAPPED_PERCENT_AS_FRACTION = {"fiveYearAvgDividendYield"}
# Fractions the site calls "Pct" that are renamed to returns here: kept as fractions.
RETURN_KEYS = {"ytdReturnPct", "fiveYrAvgReturnPct"}
# Numbers the site writes as text.
NUMERIC_TEXT = {"difference", "surprisePct", "amount"}


# ---- values --------------------------------------------------------------------------

def snake(key):
    """'regularMarketPrice' -> 'regular_market_price', 'trailingPE' -> 'trailing_pe', 'logoUrl' -> 'logo_link'."""
    key = str(key)
    if key in RENAME:
        return RENAME[key]
    if key.endswith("Url"):
        key = key[:-3] + "Link"
    elif key.endswith("URL"):
        key = key[:-3] + "Link"
    return _CAMEL_RE.sub("_", key).replace("-", "_").replace(" ", "_").lower()


def when(epoch):
    """Epoch seconds -> '2026-12-01' when it is a midnight, else '2026-12-01T14:30:00Z'; junk -> None."""
    text = epoch_utc(epoch)
    if text and text.endswith("T00:00:00Z"):
        return text[:10]
    return text


def _is_time_key(key):
    low = str(key or "").lower()
    if low.endswith("todate"):                              # fundingToDate is an amount
        return False
    return low.endswith(("date", "time", "timestamp", "timestampstart", "timestampend", "dateepochutc")) \
        or low in ("updated", "expiration", "start", "end", "date_time")


def _percent_key(key):
    low = str(key or "").lower()
    return "percent" in low or "pct" in low


def _rounded(value, digits=6):
    return number(round(value, digits)) if isinstance(value, (int, float)) and not isinstance(value, bool) else value


def _scalar(value, key):
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, str):
        text = clean(value)
        if text in (None, "N/A", "n/a", "-", "--"):
            return None
        if key in NUMERIC_TEXT and number(text) is not None:
            return number(text)
        return text
    if isinstance(value, (int, float)):
        low = str(key or "").lower()
        if (low.endswith("milliseconds") and "date" in low) or low.endswith("epoch_ms"):
            return when(value / 1000)
        if _is_time_key(key) and value >= EPOCH_FLOOR:
            return when(value)
        if key in FRACTION_AS_PERCENT:
            return _rounded(value * 100)
        if key in PERCENT_AS_FRACTION:
            return _rounded(value / 100, 8)
        return number(value)
    return value


def _wrapped(value, key):
    """{"raw": ..., "fmt": ...} -> the value it stands for."""
    raw, fmt = value.get("raw"), value.get("fmt")
    if isinstance(fmt, str) and _ISO_DAY_RE.match(fmt):
        return fmt
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        if _is_time_key(key) and raw >= EPOCH_FLOOR:
            return when(raw)
        if isinstance(fmt, str) and fmt.endswith("%") and _percent_key(key) and key not in RETURN_KEYS:
            return _rounded(raw * 100)
        if key in WRAPPED_PERCENT_AS_FRACTION:
            return _rounded(raw / 100, 8)
        return number(raw)
    return _scalar(raw, key)


def tidy(value, key=None, drop=()):
    """Any raw node -> the same node cleaned (see the module docstring)."""
    if isinstance(value, dict):
        if "raw" in value or (value and set(value) <= {"fmt", "longFmt"}):
            return _wrapped(value, key)
        if not value:
            return None
        out = {}
        for k, v in value.items():
            if k in DROP or k in drop:
                continue
            name, item = snake(k), tidy(v, k, drop)
            if isinstance(item, bool) and not name.startswith(("is_", "has_", "can_", "are_")):
                name = "is_" + name
            out[name] = item
        return out
    if isinstance(value, list):
        return [tidy(v, key, drop) for v in value]
    return _scalar(value, key)


def _rows(value, drop=()):
    return [tidy(v, None, drop) for v in as_list(value) if isinstance(v, dict)]


def _pagination(page, per_page, total):
    total = total if isinstance(total, int) and total >= 0 else None
    pages = None if total is None else (total + per_page - 1) // per_page
    return {"page": page, "items_per_page": per_page, "total_pages": pages, "total_count": total}


def _cursor_pagination(page, per_page, has_next):
    return {"page": page, "items_per_page": per_page, "total_pages": None, "total_count": None, "has_next": bool(has_next)}


# ---- quote rows ----------------------------------------------------------------------
# One row shape for symbols/quote, the screeners, trending, the market lists,
# similar symbols and an option chain's underlying.

_BLOCKS = (("regular_market", "regular_market"), ("pre_market", "pre_market"), ("post_market", "post_market"),
           ("overnight_market", "overnight_market"), ("fullday", "full_day"), ("fifty_two_week", "fifty_two_week"),
           ("fifty_day_average", "fifty_day_average"), ("two_hundred_day_average", "two_hundred_day_average"))
_BLOCK_ORDER = ("value", "price", "change", "change_percent", "time", "open", "day_high", "day_low", "high", "low",
                "previous_close", "volume")
_EXCHANGE = (("exchange", "code"), ("exchange_name", "name"), ("market", "market"),
             ("exchange_timezone_name", "timezone"), ("exchange_timezone_short_name", "timezone_short"),
             ("gmt_offset_ms", "gmt_offset_ms"), ("delayed_by_minutes", "delayed_by_minutes"),
             ("quote_source_name", "quote_source"), ("first_trade_date", "first_trade_date"))
_EARNINGS = (("earnings_timestamp", "date"), ("earnings_timestamp_start", "date_start"), ("earnings_timestamp_end", "date_end"),
             ("earnings_call_timestamp_start", "call_start"), ("earnings_call_timestamp_end", "call_end"),
             ("is_earnings_date_estimate", "is_date_estimate"), ("eps_trailing_twelve_months", "eps_trailing_twelve_months"),
             ("eps_forward", "eps_forward"), ("eps_current_year", "eps_current_year"),
             ("price_eps_current_year", "price_eps_current_year"))
_DIVIDEND = (("dividend_rate", "rate"), ("dividend_yield", "yield"), ("dividend_date", "date"),
             ("trailing_annual_dividend_rate", "trailing_annual_rate"), ("trailing_annual_dividend_yield", "trailing_annual_yield"))
_HEAD = ("symbol", "name", "long_name", "display_name", "type")
_STATE = ("currency", "financial_currency", "market_state")


def _blocks(flat):
    """A tidied flat record -> (what is left, {block: {...}}): the keys of one
    trading session or one average move under its name (regular_market_price
    -> regular_market.price), a block's own number under `value`."""
    rest, blocks = {}, {}
    for key, value in flat.items():
        for prefix, name in _BLOCKS:
            if key == prefix:
                blocks.setdefault(name, {})["value"] = value
                break
            if key.startswith(prefix + "_"):
                blocks.setdefault(name, {})[key[len(prefix) + 1:]] = value
                break
        else:
            rest[key] = value
    ordered = {}
    for _, name in _BLOCKS:
        block = blocks.get(name)
        if block:
            ordered[name] = {**{k: block[k] for k in _BLOCK_ORDER if k in block},
                             **{k: v for k, v in block.items() if k not in _BLOCK_ORDER}}
    return rest, ordered


def _taken(flat, pairs):
    return {name: flat.pop(src) for src, name in pairs if src in flat}


def parse_quote(row):
    """One quote row (numbers as plain values) -> identity, the exchange,
    one block per trading session, then everything else the row carries."""
    if not isinstance(row, dict) or not row.get("symbol"):
        return None
    flat, blocks = _blocks(tidy(row))
    out = {name: flat.pop(name, None) for name in _HEAD}
    if out["type"] == "NONE":                               # the site's word for "no type"
        out["type"] = None
    out["link"] = quote_link(row["symbol"])
    out.update({name: flat.pop(name, None) for name in _STATE})
    out["exchange"] = _taken(flat, _EXCHANGE) or None
    out.update(blocks)
    earnings, dividend = _taken(flat, _EARNINGS), _taken(flat, _DIVIDEND)
    out.update(flat)
    if earnings:
        out["earnings"] = earnings
    if dividend:
        out["dividend"] = dividend
    return out


def parse_quotes(payload, asked=None):
    """The bulk quote answer -> rows in the order asked, plus the symbols the site does not know."""
    rows = [q for q in (parse_quote(r) for r in as_list(g(payload, "quoteResponse", "result"))) if q]
    if asked:
        order = {s: i for i, s in enumerate(asked)}
        rows.sort(key=lambda q: order.get(q["symbol"], len(order)))
        known = {q["symbol"] for q in rows}
        missing = [s for s in asked if s not in known]
    else:
        missing = []
    return {"count": len(rows), "symbols_not_found": missing, "quotes": rows}


def quartr_id(payload):
    """The earnings-call provider's id of a company, from a quote row asked for it."""
    return g(payload, "quoteResponse", "result", 0, "quartrId", default=None)


def board_id(payload):
    """The community board of a symbol, from its quote row."""
    return g(payload, "quoteResponse", "result", 0, "messageBoardId", default=None)


# ---- the symbol record (quoteSummary) ------------------------------------------------

def summary_modules(payload):
    """{"quoteSummary": {"result": [modules]}} -> the modules dict."""
    return as_dict(g(payload, "quoteSummary", "result", 0, default=None))


def _head(mods):
    """Identity of a symbol record: symbol, names, type, link, currency, exchange."""
    price, kind = as_dict(mods.get("price")), as_dict(mods.get("quoteType"))
    symbol = price.get("symbol") or kind.get("symbol")
    return {
        "symbol": symbol,
        "name": clean(price.get("shortName") or kind.get("shortName")),
        "long_name": clean(price.get("longName") or kind.get("longName")),
        "type": price.get("quoteType") or kind.get("quoteType"),
        "link": quote_link(symbol),
    }


def _module(mods, name, drop=()):
    return tidy(mods.get(name), None, drop) if isinstance(mods.get(name), dict) else None


# The profile fields parse_details places by name; the rest (a private company's key facts and
# founding date, a coin's whitepaper and block figures, ...) go under `profile` as they come.
_PROFILE_PLACED = {"address1", "address2", "city", "state", "zip", "country", "auditRisk", "boardRisk", "compensationRisk",
                   "shareHolderRightsRisk", "overallRisk", "governanceEpochDate", "compensationAsOfEpochDate",
                   "longBusinessSummary", "description", "sector", "sectorKey", "sectorDisp", "industry", "industryKey",
                   "industryDisp", "fullTimeEmployees", "website", "irWebsite", "phone", "companyOfficers",
                   "executiveTeam", "maxAge"}


def _price_blocks(price):
    """The price module -> its session blocks, the rest under `market`."""
    rest, blocks = _blocks(price or {})
    return {**{name: blocks.get(name) for name in ("regular_market", "pre_market", "post_market", "overnight_market", "full_day")},
            "market": rest or None}


def parse_details(mods):
    """The profile, price, statistics and calendar of one symbol."""
    profile = as_dict(mods.get("assetProfile") or mods.get("summaryProfile"))
    price, kind = as_dict(mods.get("price")), as_dict(mods.get("quoteType"))
    address = tidy({k: profile.get(k) for k in ("address1", "address2", "city", "state", "zip", "country")})
    governance = tidy({k: profile.get(k) for k in ("auditRisk", "boardRisk", "compensationRisk", "shareHolderRightsRisk",
                                                   "overallRisk", "governanceEpochDate", "compensationAsOfEpochDate")})
    price_drop = ("symbol", "shortName", "longName", "quoteType", "currency", "exchange", "exchangeName",
                  "exchangeDataDelayedBy", "quoteSourceName", "marketState", "currencySymbol", "fromCurrency",
                  "toCurrency", "lastMarket", "underlyingSymbol")
    rounds = as_dict(mods.get("fundingRounds"))
    return {
        **_head(mods),
        "currency": price.get("currency"),
        "market_state": price.get("marketState"),
        "exchange": {
            "code": price.get("exchange") or kind.get("exchange"),
            "name": clean(price.get("exchangeName")),
            "timezone": kind.get("timeZoneFullName"),
            "timezone_short": kind.get("timeZoneShortName"),
            "gmt_offset_ms": number(kind.get("gmtOffSetMilliseconds")),
            "delayed_by_minutes": number(price.get("exchangeDataDelayedBy")),
            "quote_source": clean(price.get("quoteSourceName")),
            "first_trade_date": when(kind.get("firstTradeDateEpochUtc")),
        },
        "description": multiline(profile.get("longBusinessSummary") or profile.get("description")),
        "sector": clean(profile.get("sector")),
        "sector_key": profile.get("sectorKey") or None,
        "industry": clean(profile.get("industry")),
        "industry_key": profile.get("industryKey") or None,
        "employees": number(profile.get("fullTimeEmployees")),
        "website": clean(profile.get("website")),
        "investor_relations_website": clean(profile.get("irWebsite")),
        "phone": clean(profile.get("phone")),
        "address": address if any((address or {}).values()) else None,
        "officers": _rows(profile.get("companyOfficers")),
        "executive_team": _rows(profile.get("executiveTeam")),
        "governance": governance if any((governance or {}).values()) else None,
        "profile": tidy({k: v for k, v in profile.items() if k not in _PROFILE_PLACED}) or None,
        **_price_blocks(_module(mods, "price", price_drop)),
        "summary": _module(mods, "summaryDetail", ("currency", "fromCurrency", "toCurrency", "lastMarket", "regularMarketPreviousClose",
                                                   "regularMarketOpen", "regularMarketDayLow", "regularMarketDayHigh",
                                                   "regularMarketVolume", "averageDailyVolume10Day", "fulldayPrice",
                                                   "fulldayChange", "fulldayChangePercent")),
        "key_statistics": _module(mods, "defaultKeyStatistics"),
        "financial_data": _module(mods, "financialData"),
        "calendar": _module(mods, "calendarEvents"),
        "performance": _module(mods, "equityPerformance"),
        "performance_unadjusted": _module(mods, "quoteUnadjustedPerformanceOverview"),
        "crypto": tidy({k: price.get(k) for k in ("fromCurrency", "toCurrency", "lastMarket")}) if price.get("fromCurrency") else None,
        "funding_rounds": _rows(rounds.get("fundingRoundList")),
        "marks": _module(mods, "marks"),
        "related_companies": _module(mods, "relatedCompanies"),
        "corporate_actions": _rows(g(mods, "corporateActions", "corporateActions", default=None)),
        "data_providers": _rows(g(mods, "attribution", "providers", default=None)),
    }


def _score(value):
    """An analyst score out of 100, to two places ({"raw": 71.469, "fmt": 71.0} -> 71.47)."""
    value = tidy(value)
    return _rounded(value, 2) if isinstance(value, (int, float)) else None


def parse_ratings(payload):
    """The analysts' current ratings of a symbol, best scored analyst first."""
    out = []
    for item in as_list(as_dict(payload).get("items")):
        if not isinstance(item, dict):
            continue
        out.append({
            "analyst": clean(item.get("analyst")),
            "rating": clean(item.get("rating_current")),
            "sentiment": number(item.get("rating_sentiment")),
            "price_target": number(item.get("pt_current")),
            "adjusted_price_target": number(item.get("adjusted_pt_current")),
            "announced_on": (item.get("announcement_date") or "")[:10] or None,
            "scores": {"overall": _score(item.get("fin_score")), "direction": _score(item.get("dir")),
                       "price_target": _score(item.get("pt")), "magnitude": _score(item.get("mm"))},
            "datapoints": number(item.get("datapoints")),
        })
    return out


def parse_analysis(mods, ratings=None):
    """Price targets, recommendations, estimates, earnings history and rating changes."""
    fin = as_dict(mods.get("financialData"))
    targets = tidy({k: fin.get(k) for k in ("currentPrice", "targetLowPrice", "targetHighPrice", "targetMeanPrice",
                                            "targetMedianPrice", "numberOfAnalystOpinions")})
    earnings = as_dict(mods.get("earnings"))
    return {
        **_head(mods),
        "currency": fin.get("financialCurrency") or g(mods, "price", "currency", default=None),
        "price_targets": {
            "current_price": targets.get("current_price"), "low": targets.get("target_low_price"),
            "high": targets.get("target_high_price"), "mean": targets.get("target_mean_price"),
            "median": targets.get("target_median_price"), "analysts": targets.get("number_of_analyst_opinions"),
        } if any(v is not None for v in targets.values()) else None,
        "recommendation": {"key": clean(fin.get("recommendationKey")),
                           "mean": tidy(fin.get("recommendationMean"), "recommendationMean")} if fin else None,
        "recommendation_trend": _rows(g(mods, "recommendationTrend", "trend", default=None)),
        "earnings_estimates": _rows(g(mods, "earningsTrend", "trend", default=None)),
        "earnings_history": _rows(g(mods, "earningsHistory", "history", default=None)),
        "earnings_chart": tidy(earnings.get("earningsChart")),
        "financials_chart": tidy(earnings.get("financialsChart")),
        "growth_estimates": {
            "index": _module(mods, "indexTrend"), "industry": _module(mods, "industryTrend"),
            "sector": _module(mods, "sectorTrend"),
        },
        "upgrades_downgrades": _rows(g(mods, "upgradeDowngradeHistory", "history", default=None)),
        "analysts": ratings or [],
    }


def parse_holders(mods):
    """Who owns the shares: the breakdown, institutions, funds, insiders and their trades."""
    return {
        **_head(mods),
        "breakdown": _module(mods, "majorHoldersBreakdown"),
        "institutions": _rows(g(mods, "institutionOwnership", "ownershipList", default=None)),
        "funds": _rows(g(mods, "fundOwnership", "ownershipList", default=None)),
        "direct_holders": _rows(g(mods, "majorDirectHolders", "holders", default=None)),
        # the insider's and the filer's links and the money text are empty strings in every row
        # (0 of 79 insiders and 0 of 925 trades of eight large companies, 2026-12-07): left out
        "insiders": _rows(g(mods, "insiderHolders", "holders", default=None), drop=("url",)),
        "insider_transactions": _rows(g(mods, "insiderTransactions", "transactions", default=None),
                                      drop=("filerUrl", "moneyText")),
        "insider_purchases": _module(mods, "netSharePurchaseActivity"),
    }


def _named_weights(items):
    """[{"realestate": {raw}}, ...] -> [{"name": "realestate", "weight": 0.02}]."""
    out = []
    for item in as_list(items):
        for name, value in as_dict(item).items():
            out.append({"name": name, "weight": tidy(value, name)})
    return out


def parse_holdings(mods):
    """What an ETF or a mutual fund holds, with its profile, fees and returns."""
    top = as_dict(mods.get("topHoldings"))
    plain = tidy({k: v for k, v in top.items() if k not in ("holdings", "sectorWeightings", "bondRatings")}) if top else None
    holdings = []
    for row in as_list(top.get("holdings")):
        if isinstance(row, dict):
            holdings.append({"symbol": row.get("symbol") or None, "name": clean(row.get("holdingName")),
                             "weight": tidy(row.get("holdingPercent"), "weight"),
                             "link": quote_link(row.get("symbol"))})
    return {
        **_head(mods),
        "holdings": holdings,
        "sector_weights": _named_weights(top.get("sectorWeightings")),
        "bond_ratings": _named_weights(top.get("bondRatings")),
        "allocation": plain,
        "profile": _module(mods, "fundProfile"),
        "performance": _module(mods, "fundPerformance"),
    }


def parse_sec_filings(mods):
    rows = []
    for row in as_list(g(mods, "secFilings", "filings", default=None)):
        if not isinstance(row, dict):
            continue
        rows.append({
            "type": clean(row.get("type")),
            "title": clean(row.get("title")),
            "date": row.get("date") or when(row.get("epochDate")),
            "link": row.get("edgarUrl") or None,
            "exhibits": [{"type": clean(e.get("type")), "link": e.get("url") or None,
                          "download_link": e.get("downloadUrl") or None}
                         for e in as_list(row.get("exhibits")) if isinstance(e, dict)],
        })
    return {**_head(mods), "count": len(rows), "filings": rows}


def parse_transcripts(mods):
    rows = []
    for row in as_list(g(mods, "earningsCallTranscriptsLatest", "transcripts", default=None)):
        if not isinstance(row, dict):
            continue
        link = row.get("url") or None
        rows.append({
            "id": link.rstrip("/").rsplit("/", 1)[-1].replace(".html", "") if link else None,
            "title": clean(row.get("title")),
            "link": link,
            "event_type": clean(row.get("eventType")),
            "fiscal_year": number(row.get("fiscalYear")),
            "fiscal_period": clean(row.get("fiscalPeriod")),
            "held_at": when(row.get("date")),
            "updated_at": when(row.get("updated")),
        })
    return {**_head(mods), "count": len(rows), "transcripts": rows}


def parse_transcript(payload, transcript_id=None):
    """One earnings call: who spoke, each paragraph with its speaker, and the whole text."""
    content, meta = as_dict(payload.get("transcriptContent")), as_dict(payload.get("transcriptMetadata"))
    speakers = {}
    for row in as_list(content.get("speaker_mapping")):
        data = as_dict(as_dict(row).get("speaker_data"))
        speakers[as_dict(row).get("speaker")] = {"name": clean(data.get("name")), "role": clean(data.get("role")),
                                                 "company": clean(data.get("company"))}
    body = as_dict(content.get("transcript"))
    paragraphs = []
    for para in as_list(body.get("paragraphs")):
        if not isinstance(para, dict):
            continue
        who = speakers.get(para.get("speaker")) or {"name": None, "role": None, "company": None}
        paragraphs.append({"speaker": who["name"], "role": who["role"], "company": who["company"],
                           "text": clean(para.get("text")),
                           "start_seconds": number(para.get("start")), "end_seconds": number(para.get("end"))})
    return {
        "id": transcript_id,
        "title": clean(meta.get("title")),
        "event_type": clean(meta.get("eventType")),
        "fiscal_year": number(meta.get("fiscalYear")),
        "fiscal_period": clean(meta.get("fiscalPeriod")),
        "held_at": when(meta.get("date")),
        "updated_at": when(meta.get("updated")),
        "is_latest": meta.get("isLatest") if isinstance(meta.get("isLatest"), bool) else None,
        "speakers": [s for s in speakers.values()],
        "paragraphs_count": len(paragraphs),
        "paragraphs": paragraphs,
        "text": multiline(body.get("text")) or ("\n\n".join(p["text"] for p in paragraphs if p["text"]) or None),
    }


# ---- price history -------------------------------------------------------------------

def _local_day(epoch, offset):
    text = epoch_utc(epoch + (offset or 0)) if isinstance(epoch, (int, float)) else None
    return text[:10] if text else None


def _price32(value):
    """A price of the chart call, which sends 32-bit floats (345.87 arrives
    as 345.8699951171875, 4e-06 as 3.999999989900971e-06): the shortest
    decimal that is the same 32-bit float. Nothing is lost: the site has no
    more digits than that."""
    value = number(value)
    if not isinstance(value, float) or not math.isfinite(value):
        return value
    try:
        bits = struct.pack("<f", value)
        for digits in range(1, 10):
            short = float(f"{value:.{digits}g}")
            if struct.pack("<f", short) == bits:
                return short
    except (OverflowError, struct.error):
        pass
    return value


def parse_history(payload, interval=None):
    """Price bars, oldest first, with the dividends, splits and capital gains in the span."""
    result = as_dict(g(payload, "chart", "result", 0, default=None))
    meta = as_dict(result.get("meta"))
    offset = meta.get("gmtoffset") if isinstance(meta.get("gmtoffset"), int) else 0
    quote = as_dict(g(result, "indicators", "quote", 0, default=None))
    adjusted = as_list(g(result, "indicators", "adjclose", 0, "adjclose", default=None))
    stamps = as_list(result.get("timestamp"))

    def at(series, i):
        values = as_list(quote.get(series)) if isinstance(series, str) else series
        return number(values[i]) if i < len(values) else None

    def price(series, i):
        return _price32(at(series, i))

    bars = []
    for i, stamp in enumerate(stamps):
        bar = {"date": _local_day(stamp, offset), "time": epoch_utc(stamp), "open": price("open", i),
               "high": price("high", i), "low": price("low", i), "close": price("close", i),
               "adjusted_close": price(adjusted, i) if adjusted else None, "volume": at("volume", i)}
        if bar["close"] is None and bar["open"] is None and bar["volume"] in (None, 0):
            continue                                        # a slot the exchange did not trade in
        bars.append(bar)
    events = as_dict(result.get("events"))

    def listed(name, build):
        rows = [build(v) for v in as_dict(events.get(name)).values() if isinstance(v, dict)]
        return sorted(rows, key=lambda r: r["date"] or "")

    periods = as_dict(meta.get("currentTradingPeriod"))
    return {
        "symbol": meta.get("symbol"),
        "name": clean(meta.get("shortName")),
        "long_name": clean(meta.get("longName")),
        "type": meta.get("instrumentType"),
        "link": quote_link(meta.get("symbol")),
        "currency": meta.get("currency"),
        "interval": meta.get("dataGranularity") or interval,
        "range": meta.get("range") or None,
        "exchange": {"code": meta.get("exchangeName"), "name": clean(meta.get("fullExchangeName")),
                     "timezone": meta.get("exchangeTimezoneName"), "timezone_short": meta.get("timezone"),
                     "gmt_offset_seconds": number(meta.get("gmtoffset")),
                     "first_trade_date": when(meta.get("firstTradeDate"))},
        **_blocks(tidy({k: v for k, v in meta.items() if k.startswith(("regularMarket", "fullday", "fiftyTwoWeek"))}))[1],
        "previous_close": number(meta.get("previousClose")),
        "chart_previous_close": number(meta.get("chartPreviousClose")),
        "has_pre_post_market_data": meta.get("hasPrePostMarketData") if isinstance(meta.get("hasPrePostMarketData"), bool) else None,
        "trading_periods": {name: {"start": epoch_utc(as_dict(p).get("start")), "end": epoch_utc(as_dict(p).get("end"))}
                            for name, p in periods.items()} or None,
        "count": len(bars),
        "bars": bars,
        "dividends": listed("dividends", lambda v: {"date": _local_day(v.get("date"), offset), "amount": number(v.get("amount"))}),
        "splits": listed("splits", lambda v: {"date": _local_day(v.get("date"), offset), "ratio": clean(v.get("splitRatio")),
                                               "numerator": number(v.get("numerator")), "denominator": number(v.get("denominator"))}),
        "capital_gains": listed("capitalGains", lambda v: {"date": _local_day(v.get("date"), offset), "amount": number(v.get("amount"))}),
    }


# ---- options -------------------------------------------------------------------------

def option_expirations(payload):
    """The chain's own expiry dates, as epoch seconds."""
    return [e for e in as_list(g(payload, "optionChain", "result", 0, "expirationDates", default=None)) if isinstance(e, int)]


def _contract(row):
    out = tidy(row)
    return {
        "contract_symbol": out.pop("contract_symbol", None), "strike": out.pop("strike", None),
        "expiration": out.pop("expiration", None), "currency": out.pop("currency", None),
        "last_price": out.pop("last_price", None), "bid": out.pop("bid", None), "ask": out.pop("ask", None),
        "change": out.pop("change", None), "change_percent": out.pop("change_percent", None),
        "volume": out.pop("volume", None), "open_interest": out.pop("open_interest", None),
        "implied_volatility": out.pop("implied_volatility", None),
        "is_in_the_money": out.pop("is_in_the_money", None),
        "last_trade_at": out.pop("last_trade_date", None), **out,
    }


def parse_options(payload):
    """One expiry of a chain: calls and puts, every expiry date and strike, the underlying's quote."""
    result = as_dict(g(payload, "optionChain", "result", 0, default=None))
    if not result:
        return None
    chain = as_dict(g(result, "options", 0, default=None))
    calls = [_contract(r) for r in as_list(chain.get("calls")) if isinstance(r, dict)]
    puts = [_contract(r) for r in as_list(chain.get("puts")) if isinstance(r, dict)]
    return {
        "symbol": result.get("underlyingSymbol"),
        "link": quote_link(result.get("underlyingSymbol")),
        "expiration": when(chain.get("expirationDate")),
        "expirations": [when(e) for e in option_expirations(payload)],
        "strikes": [number(s) for s in as_list(result.get("strikes"))],
        "calls_count": len(calls),
        "puts_count": len(puts),
        "calls": calls,
        "puts": puts,
        "underlying": parse_quote(result.get("quote")),
    }


# ---- statements ----------------------------------------------------------------------

def _days_between(day, later):
    from datetime import date
    try:
        return (date.fromisoformat(later) - date.fromisoformat(day)).days
    except ValueError:
        return 10 ** 6


def parse_statements(payload, symbol, statement, period, names):
    """The statements call's answer -> one row per period end, newest first,
    each line item under its own name. `names` maps the site's id of a line
    (EQT07) to its name (TotalRevenue)."""
    by_date, currency = {}, None
    for series in as_list(g(payload, "timeseries", "result", default=None)):
        code = g(series, "meta", "type", 0, default=None)
        name = names.get(str(code or "").split("_")[0])
        if not name:
            continue
        item = snake(name)
        for point in as_list(as_dict(series).get(code)):
            if not isinstance(point, dict) or not point.get("asOfDate"):
                continue
            row = by_date.setdefault(point["asOfDate"], {"date": point["asOfDate"],
                                                         "period_type": point.get("periodType") or None,
                                                         "currency": point.get("currencyCode") or None})
            value = point.get("restatedValue") if "restatedValue" in point else point.get("reportedValue")
            row[item] = tidy(value, item)
            for source, target in (("businessSegmentData", "business_segments"), ("geographicSegmentData", "geographic_segments")):
                if point.get(source):                       # the revenue line carries its split by segment
                    row[target] = [{"name": clean(x.get("segmentName")), "value": number(x.get("dataValue"))}
                                   for x in as_list(point[source]) if isinstance(x, dict)]
            currency = currency or point.get("currencyCode")
    order = [snake(n) for n in names.values()]
    rows = [by_date[d] for d in sorted(by_date, reverse=True)]
    if period == "trailing" and rows:
        # a line the company stopped reporting keeps its last trailing value under an old date: the
        # trailing statement is the newest year of period ends
        newest = rows[0]["date"]
        rows = [r for r in rows if r["date"][:4] >= str(int(newest[:4]) - 1) and _days_between(r["date"], newest) <= 366]
    seen = {k for row in rows for k in row}
    columns = ["date", "period_type", "currency", *[n for n in order if n in seen],
               *[n for n in ("business_segments", "geographic_segments") if n in seen]]
    lists = ("business_segments", "geographic_segments")
    # every row carries every line item, in the page's order
    rows = [{k: row.get(k, [] if k in lists else None) for k in columns} for row in rows]
    return {"symbol": symbol, "link": quote_link(symbol), "statement": statement, "period": period,
            "currency": currency, "count": len(rows), "periods": rows}


# ---- insights and similar symbols ----------------------------------------------------

def parse_insights(payload):
    """Technical outlook, support and resistance, valuation and the company snapshot of one symbol."""
    result = as_dict(g(payload, "finance", "result", 0, default=None))
    if not result:
        return None
    info, symbol = as_dict(result.get("instrumentInfo")), result.get("symbol")
    out = {
        "symbol": symbol,
        "link": quote_link(symbol),
        "technical_events": tidy(info.get("technicalEvents")),
        "key_technicals": tidy(info.get("keyTechnicals")),
        "valuation": tidy(info.get("valuation"), None, ("color",)),
        "recommendation": tidy(result.get("recommendation")),
        "company_snapshot": tidy(result.get("companySnapshot")),
        "events": _rows(result.get("events")),
        "significant_developments": _rows(result.get("sigDevs")),
    }
    return out if any(v for k, v in out.items() if k not in ("symbol", "link")) else None


def similar_symbols(payload):
    """[(symbol, score)] the site recommends next to a symbol."""
    rows = as_list(g(payload, "finance", "result", 0, "recommendedSymbols", default=None))
    return [(r.get("symbol"), number(r.get("score"))) for r in rows if isinstance(r, dict) and r.get("symbol")]


def parse_similar(symbol, scored, quotes_payload):
    by_symbol = {q["symbol"]: q for q in parse_quotes(quotes_payload)["quotes"]}
    rows = []
    for name, score in scored:
        quote = by_symbol.get(name) or {"symbol": name, "name": None, "long_name": None, "display_name": None,
                                         "type": None, "link": quote_link(name)}
        head = {k: quote[k] for k in (*_HEAD, "link")}
        rows.append({**head, "score": score, **{k: v for k, v in quote.items() if k not in head}})
    return {"symbol": symbol, "link": quote_link(symbol), "count": len(rows), "similar": rows}


# ---- search --------------------------------------------------------------------------

_LOOKUP_TOTAL_KEYS = {"all": "all", "equity": "equity", "mutualfund": "mutualfund", "etf": "etf", "index": "index",
                      "currency": "currency", "future": "future", "cryptocurrency": "cryptocurrency",
                      "private_company": "privateCompany"}


def parse_lookup(payload, query, type_, page, per_page):
    result = as_dict(g(payload, "finance", "result", 0, default=None))
    rows = []
    for doc in as_list(result.get("documents")):
        if not isinstance(doc, dict) or not doc.get("symbol"):
            continue
        rows.append({
            "symbol": doc["symbol"],
            "name": clean(doc.get("shortName")),
            "type": clean(doc.get("quoteType")),
            "link": quote_link(doc["symbol"]),
            "exchange": doc.get("exchange") or None,
            "industry": clean(doc.get("industryName")),
            "industry_link": (SITE + doc["industryLink"]) if str(doc.get("industryLink") or "").startswith("/") else (doc.get("industryLink") or None),
            "rank": number(doc.get("rank")),
            "regular_market": {"price": number(doc.get("regularMarketPrice")), "change": number(doc.get("regularMarketChange")),
                               "change_percent": number(doc.get("regularMarketPercentChange"))},
            "full_day": {"price": number(doc.get("fulldayPrice")), "change": number(doc.get("fulldayChange")),
                         "change_percent": number(doc.get("fulldayChangePercent"))},
        })
    totals = as_dict(result.get("lookupTotals"))
    total = totals.get(_LOOKUP_TOTAL_KEYS.get(type_, type_))
    return {
        "query": query,
        "totals_by_type": {snake(k): number(v) for k, v in totals.items()} or None,
        "pagination": _pagination(page, per_page, total if isinstance(total, int) else None),
        "results": rows,
    }


def _story_from_search(row):
    thumbs = as_list(g(row, "thumbnail", "resolutions", default=None))
    best = max((t for t in thumbs if isinstance(t, dict)), key=lambda t: t.get("width") or 0, default={})
    return {
        "id": row.get("uuid") or None,
        "title": clean(row.get("title")),
        "link": row.get("link") or None,
        "type": clean(row.get("type")),
        "publisher": clean(row.get("publisher")),
        "published_at": epoch_utc(row.get("providerPublishTime")),
        "thumbnail_link": best.get("url") or None,
        "symbols": [s for s in as_list(row.get("relatedTickers")) if isinstance(s, str)],
    }


def parse_suggestions(payload, query):
    """What the search box suggests: symbols, best match first, and the latest stories."""
    quotes = []
    for row in as_list(as_dict(payload).get("quotes")):
        if not isinstance(row, dict) or not row.get("symbol"):
            continue
        quotes.append({
            "symbol": row["symbol"],
            "name": clean(row.get("shortname")),
            "long_name": clean(row.get("longname")),
            "type": clean(row.get("quoteType")),
            "link": quote_link(row["symbol"]),
            "exchange": row.get("exchange") or None,
            "exchange_name": clean(row.get("exchDisp")),
            "sector": clean(row.get("sector")),
            "industry": clean(row.get("industry")),
            "score": number(row.get("score")),
            **{k: v for k, v in (tidy({a: b for a, b in row.items() if a not in (
                "symbol", "shortname", "longname", "quoteType", "exchange", "exchDisp", "sector", "industry", "score",
                "index")}) or {}).items()},
        })
    news = [_story_from_search(r) for r in as_list(as_dict(payload).get("news")) if isinstance(r, dict)]
    return {"query": query, "count": len(quotes), "symbols": quotes, "news": news}


# ---- screeners -----------------------------------------------------------------------

def parse_screener(payload, page, per_page):
    """A screener's page: full quote rows with the site's total."""
    result = as_dict(g(payload, "finance", "result", 0, default=None))
    rows = [q for q in (parse_quote(r) for r in as_list(result.get("quotes"))) if q]
    return {
        "title": clean(result.get("title")),
        "description": clean(result.get("description")),
        "pagination": _pagination(page, per_page, result.get("total")),
        "results": rows,
    }


# ---- calendars -----------------------------------------------------------------------

_CALENDAR_NAMES = {
    "ticker": "symbol", "companyshortname": "company", "eventname": "event", "startdatetime": "starts_at",
    "startdatetimetype": "time_of_day", "dateisestimate": "is_date_estimate", "epsestimate": "eps_estimate",
    "epsactual": "eps_actual", "epssurprisepct": "eps_surprise_percent", "timeZoneShortName": "timezone_short",
    "gmtOffsetMilliSeconds": "gmt_offset_ms", "intradaymarketcap": "market_cap", "optionable": "is_optionable",
    "old_share_worth": "old_share_worth", "share_worth": "share_worth", "exchange_short_name": "exchange",
    "filingdate": "filed_at", "amendeddate": "amended_at", "pricefrom": "price_from", "priceto": "price_to",
    "offerprice": "offer_price", "currencyname": "currency", "shares": "shares", "dealtype": "deal_type",
    "econ_release": "event", "country_code": "country", "period": "period", "after_release_actual": "actual",
    "consensus_estimate": "consensus_estimate", "prior_release_actual": "prior", "originally_reported_actual": "originally_reported",
}
_ECONOMIC_NUMBERS = ("actual", "consensus_estimate", "prior", "originally_reported")
# Columns the site sends empty in every row: an IPO's filing and amended dates
# and its share count (0 of 4,228 IPOs of 2024 to 2026), an economic release's
# consensus estimate (0 of 1,627 releases of Q4 2026). Left out (2026-12-07).
_CALENDAR_EMPTY = {"filingdate", "amendeddate", "shares", "consensus_estimate"}


def parse_calendar(payload, page, per_page):
    """A calendar page: the answer's columns and rows -> one dict per event."""
    result = as_dict(g(payload, "finance", "result", 0, default=None))
    doc = as_dict(g(result, "documents", 0, default=None))
    columns = [as_dict(c).get("id") for c in as_list(doc.get("columns"))]
    types = {as_dict(c).get("id"): as_dict(c).get("type") for c in as_list(doc.get("columns"))}
    events = []
    for cells in as_list(doc.get("rows")):
        row = {}
        for column, value in zip(columns, as_list(cells)):
            if column in _CALENDAR_EMPTY:
                continue
            name = _CALENDAR_NAMES.get(column) or snake(column)
            if types.get(column) == "DATE":
                value = iso_utc(value) if isinstance(value, str) and value else None
                if value and value.endswith("T00:00:00Z"):
                    value = value[:10]
            elif isinstance(value, str):
                value = clean(value)
                if name in _ECONOMIC_NUMBERS and value is not None:
                    as_number = number(value)
                    value = as_number if as_number is not None else value
            elif isinstance(value, (int, float)) and not isinstance(value, bool):
                value = number(value)
            row[name] = value
        if "symbol" in row:
            row = {"symbol": row["symbol"], "company": row.get("company"), "link": quote_link(row["symbol"]),
                   **{k: v for k, v in row.items() if k not in ("symbol", "company")}}
        events.append(row)
    return {"pagination": _pagination(page, per_page, result.get("total")), "events": events}


# ---- markets -------------------------------------------------------------------------

def trending_symbols(payload):
    """[(symbol, trending score)] of a country's trending list, in its order."""
    result = as_dict(g(payload, "finance", "result", 0, default=None))
    return [(r.get("symbol"), number(r.get("trendingScore"))) for r in as_list(result.get("quotes"))
            if isinstance(r, dict) and r.get("symbol")]


def parse_trending(country, scored, quotes_payload):
    """The trending symbols as full quote rows, each with its trending score."""
    by_symbol = {q["symbol"]: q for q in parse_quotes(quotes_payload)["quotes"]}
    rows = []
    for symbol, score in scored:
        quote = by_symbol.get(symbol)
        if quote:
            rows.append({**{k: quote[k] for k in (*_HEAD, "link")}, "trending_score": score,
                         **{k: v for k, v in quote.items() if k not in (*_HEAD, "link")}})
    return {"region": country, "count": len(rows), "quotes": rows}


def parse_market_summary(payload):
    rows = [q for q in (parse_quote(r) for r in as_list(g(payload, "marketSummaryResponse", "result", default=None))) if q]
    return rows


def market_symbols(payload, module):
    """The tickers of one market list, in the page's order."""
    return [s for s in as_list(g(payload, "finance", "result", module, "tickers", default=None)) if isinstance(s, str)]


def _sector_row(row):
    out = tidy(row)
    name = out.get("name")
    key = out.pop("key", None) or (slug(name) if name else None)
    return {"key": key, "name": name, "symbol": out.pop("symbol", None), **{k: v for k, v in out.items() if k != "name"}}


def parse_sectors(payload):
    """Every sector with its day change, year-to-date return and weight in the market."""
    node = as_dict(as_dict(payload).get("sectors"))
    rows = [_sector_row(r) for r in as_list(node.get("list")) if isinstance(r, dict)]
    market = next((r for r in rows if r["key"] == "all-sectors"), None)
    rows = [r for r in rows if r["key"] != "all-sectors"]
    return {
        "count": len(rows),
        "market": {"market_cap": tidy(node.get("marketCap"), "marketCap"), "description": clean(node.get("description")),
                   "sectors_count": number(node.get("sectorsCount")), "industries_count": number(node.get("industriesCount")),
                   **({k: v for k, v in market.items() if k not in ("key", "name", "symbol")} if market else {})},
        "sectors": rows,
    }


def _company_rows(rows):
    out = []
    for row in as_list(rows):
        if isinstance(row, dict) and row.get("symbol"):
            item = tidy(row)
            out.append({"symbol": item.pop("symbol"), "name": item.pop("name", None), "link": quote_link(row["symbol"]), **item})
    return out


def parse_sector(payload):
    """One sector or industry: overview, performance against the benchmark, its top companies and funds."""
    data = as_dict(as_dict(payload).get("data"))
    overview = tidy(data.get("overview")) or {}
    industries = [_sector_row(r) for r in as_list(data.get("industries")) if isinstance(r, dict)]
    out = {
        "key": data.get("key"),
        "name": clean(data.get("name")),
        "symbol": data.get("symbol") or None,
        "sector": clean(data.get("sectorName")),
        "sector_key": data.get("sectorKey") or None,
        "description": overview.pop("description", None),
        "overview": overview or None,
        "performance": tidy(data.get("performance")),
        "benchmark": tidy(data.get("performanceOverviewBenchmark")),
        "top_companies": _company_rows(data.get("topCompanies")),
        "top_performing_companies": _company_rows(data.get("topPerformingCompanies")),
        "top_growth_companies": _company_rows(data.get("topGrowthCompanies")),
        "top_etfs": _company_rows(data.get("topETFs")),
        "top_mutual_funds": _company_rows(data.get("topMutualFunds")),
        "industries": [r for r in industries if r["key"] != "all-industries"],
    }
    return out


# ---- news ----------------------------------------------------------------------------

def _story(node):
    asset = as_dict(as_dict(node).get("asset"))
    if not asset.get("id") and not asset.get("title"):
        return None                                         # an AssetError slot
    attrs = as_dict(asset.get("contentAttributes"))
    provider, thumb = as_dict(attrs.get("provider")), as_dict(attrs.get("thumbnail"))
    return {
        "id": asset.get("id") or None,
        "title": clean(asset.get("title")),
        "type": (asset.get("__typename") or "").lower() or None,
        "link": attrs.get("clickthroughUrl") or attrs.get("canonicalUrl") or None,
        "source_link": attrs.get("providerContentUrl") or attrs.get("canonicalUrl") or None,
        "summary": clean(attrs.get("summary")),
        "description": html_to_text(attrs.get("description")) if attrs.get("description") else None,
        "published_at": iso_utc(attrs.get("pubDate")),
        "displayed_at": iso_utc(attrs.get("displayTime")),
        "is_hosted": attrs.get("isHosted") if isinstance(attrs.get("isHosted"), bool) else None,
        "is_premium": asset.get("isPremiumNews") if isinstance(asset.get("isPremiumNews"), bool) else None,
        "is_live_blog": asset.get("isLiveBlog") if isinstance(asset.get("isLiveBlog"), bool) else None,
        "duration_seconds": number(asset.get("duration")),
        "preview_link": asset.get("previewUrl") or None,
        "provider": {"name": clean(provider.get("displayName")), "link": provider.get("url") or None},
        "thumbnail": {"link": thumb.get("originalUrl"), "width": number(thumb.get("originalWidth")),
                      "height": number(thumb.get("originalHeight"))} if thumb.get("originalUrl") else None,
        "symbols": [t.get("symbol") for t in as_list(g(asset, "finance", "stockTickers", default=None))
                    if isinstance(t, dict) and t.get("symbol")],
    }


def parse_news(payload, page, per_page, first_index=0):
    """One page of a news list. `first_index` is the offset of the answer's
    first slot (0 for a list asked from the start, the cursor's index for a
    page asked by cursor): the page is the stories in the slots
    [(page - 1) x per_page, page x per_page). An empty AssetError slot is
    left out."""
    main = as_dict(g(payload, "data", "lightyearList", "main", default=None))
    start = (page - 1) * per_page
    stories = []
    for slot, edge in enumerate(as_list(main.get("edges")), first_index):
        story = _story(as_dict(edge).get("node"))
        if story and start <= slot < start + per_page:
            stories.append(story)
    total = main.get("totalCount") if isinstance(main.get("totalCount"), int) else None
    return {"pagination": _pagination(page, per_page, total), "news": stories}


def news_session(payload):
    """The ranking session a news answer belongs to, read from its cursor (None at the list's end)."""
    cursor = g(payload, "data", "lightyearList", "main", "pagination", "endCursor", default=None)
    try:
        session = json.loads(base64.b64decode(cursor)).get("sessionId") if isinstance(cursor, str) else None
    except (ValueError, TypeError, AttributeError):
        return None
    return session if isinstance(session, str) and session else None


def _article_text(blocks):
    """The article's body blocks (a flat list of nodes with parent ids) -> plain text."""
    nodes = [b for b in as_list(blocks) if isinstance(b, dict)]
    children = {}
    for node in nodes:
        children.setdefault(node.get("parentNodeId"), []).append(node)

    def render(node):
        kind = node.get("type")
        inner = [render(c) for c in children.get(node.get("nodeId"), [])]
        if kind == "text":
            return node.get("text") or ""
        if kind in ("tableRow",):
            return " | ".join(t.strip() for t in inner if t.strip()) + "\n"
        if kind in ("tableCell", "tableHeader"):
            return "".join(inner).replace("\n", " ")
        if kind == "listItem":
            return "- " + "".join(inner).strip() + "\n"
        if kind in ("paragraph", "heading", "blockquote"):
            return "".join(inner).strip() + "\n\n"
        return "".join(inner) + ("\n" if kind in ("bulletList", "orderedList", "table") else "")

    text = "".join(render(n) for n in children.get(None, []))
    return multiline(re.sub(r"\n{3,}", "\n\n", text))


def parse_article(payload):
    """One article in full; None when the site does not have it."""
    look = as_dict(g(payload, "data", "assetLookup", default=None))
    page, asset = as_dict(look.get("contentPage")), as_dict(look.get("asset"))
    if not page and not asset:
        return None
    seo, dates, attribution = as_dict(page.get("seoMeta")), as_dict(page.get("dates")), as_dict(page.get("attribution"))
    provider = as_dict(attribution.get("provider"))
    authors = []
    for author in as_list(attribution.get("authors")):
        if isinstance(author, dict) and clean(author.get("name")):
            authors.append({"name": clean(author.get("name")), "title": clean(author.get("title")),
                            "description": clean(author.get("description")),
                            "picture_link": g(author, "logo", "original", "url", default=None) or None,
                            "x_handle": g(author, "social", "xTwitterId", default=None) or None})
    cover = g(page, "contentImages", "shareImage", "resized", 0, default=None)
    return {
        "id": asset.get("uuid") or None,
        "title": clean(asset.get("title") or seo.get("title")),
        "link": seo.get("clickThroughUrl") or asset.get("previewUrl") or None,
        "source_link": seo.get("providerContentUrl") or seo.get("canonicalUrl") or None,
        "type": clean(page.get("contentType")),
        "summary": clean(g(page, "contentSummaries", "summary", default=None)),
        "subheadline": clean(seo.get("subheadline")),
        "category": clean(page.get("categoryLabel")),
        "published_at": iso_utc(g(dates, "publishDate", "iso", default=None)),
        "modified_at": iso_utc(g(dates, "modifiedDate", "iso", default=None)),
        "read_time_minutes": number(page.get("readTime")),
        "is_premium": asset.get("isPremiumNews") if isinstance(asset.get("isPremiumNews"), bool) else None,
        "is_opinion": page.get("isOpinion") if isinstance(page.get("isOpinion"), bool) else None,
        "authors": authors,
        "provider": {"name": clean(provider.get("name")), "link": g(provider, "url", "link", default=None) or None,
                     "logo_link": g(provider, "logo", "original", "url", default=None) or None},
        "cover_image": {"link": cover.get("url"), "width": number(cover.get("width")), "height": number(cover.get("height"))}
        if isinstance(cover, dict) and cover.get("url") else None,
        "symbols": [t.get("symbol") for t in as_list(g(asset, "finance", "stockTickers", default=None))
                    if isinstance(t, dict) and t.get("symbol")],
        "tags": [clean(t.get("value")) for t in as_list(g(asset, "contentAttributes", "tags", default=None))
                 if isinstance(t, dict) and clean(t.get("value"))],
        "entities": [{"name": clean(e.get("text")), "score": number(e.get("score"))}
                     for e in as_list(page.get("entities"))
                     if isinstance(e, dict) and clean(e.get("text")) and not _CODE_RE.match(clean(e.get("text")))],
        "images": [{"link": a.get("url"), "caption": clean(a.get("caption")), "credit": clean(a.get("credit")),
                    "alt_text": clean(a.get("altText")), "width": number(a.get("width")), "height": number(a.get("height"))}
                   for a in (as_dict(b.get("asset")) for b in as_list(page.get("bodyBlocks")) if isinstance(b, dict))
                   if a.get("url")],
        "body": _article_text(page.get("bodyBlocks")),
    }


# ---- community posts -----------------------------------------------------------------

def _post(node, nested=True):
    user = as_dict(node.get("user"))
    profile = as_dict(user.get("profile"))
    comments = [_post(as_dict(e).get("node"), nested=False) for e in as_list(g(node, "comments", "edges", default=None))
                if isinstance(as_dict(e).get("node"), dict)]
    return {
        "id": node.get("uuid") or None,
        "type": (node.get("contentType") or "").lower() or None,
        "body": multiline(node.get("body")),
        "created_at": iso_utc(node.get("createdAt")),
        "published_at": iso_utc(node.get("publishedAt")),
        "updated_at": iso_utc(node.get("updatedAt")),
        "upvotes": number(g(node, "votes", "upvoteCount", default=None)),
        **({"comments_count": number(g(node, "comments", "count", default=None))} if nested else {}),
        "author": {
            "id": profile.get("uuid") or user.get("uuid") or None,
            "username": clean(profile.get("username")),
            "name": clean(profile.get("name")),
            "bio": multiline(profile.get("bio")),
            "website": clean(profile.get("website")),
            "picture_link": profile.get("picture") or None,
            "badges": [clean(b) if isinstance(b, str) else tidy(b) for b in as_list(profile.get("badges"))],
            "is_private": profile.get("private") if isinstance(profile.get("private"), bool) else None,
            "is_creator": profile.get("creator") if isinstance(profile.get("creator"), bool) else None,
        },
        # the first comments of a post come with it; comments_count says how many it has
        **({"comments": comments} if nested else {}),
    }


def parse_posts(payload, symbol, page, per_page):
    """The first page x per_page posts were asked: this is the page's slice."""
    feed = as_dict(g(payload, "data", "getContentByAssociatedContentId", "newFeed", default=None))
    posts = [_post(as_dict(e).get("node")) for e in as_list(feed.get("edges")) if isinstance(as_dict(e).get("node"), dict)]
    start = (page - 1) * per_page
    more = bool(g(feed, "pageInfo", "hasNextPage", default=False))
    return {"symbol": symbol, "link": (quote_link(symbol) or "") + "community/" if symbol else None,
            "pagination": _cursor_pagination(page, per_page, more and len(posts) >= page * per_page),
            "posts": posts[start:start + per_page]}
