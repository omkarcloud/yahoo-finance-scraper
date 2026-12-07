"""Offline tests for yahoo_finance/parsers.py against the raw captures in
fixtures/ (taken 2026-12-05 through yahoo_finance/fetch.py, untrimmed),
plus the reference resolvers.

    python -m pytest yahoo_finance/test_parsers.py -q
"""
import gzip
import json
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from yahoo_finance import parsers, refs, statements  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
CAMEL = re.compile(r"[a-z][A-Z]")


def load(name):
    path = os.path.join(FIXTURES, name)
    if os.path.exists(path + ".json.gz"):
        with gzip.open(path + ".json.gz", "rt", encoding="utf-8") as f:
            return json.load(f)
    with open(path + ".json", encoding="utf-8") as f:
        return json.load(f)


def modules(name):
    return parsers.summary_modules(load(name))


def walk(value, path=""):
    """Every (path, key, value) of a result."""
    if isinstance(value, dict):
        for key, item in value.items():
            yield path, key, item
            yield from walk(item, f"{path}.{key}")
    elif isinstance(value, list):
        for item in value:
            yield from walk(item, path + "[]")


def assert_clean(result):
    """The response rules every answer keeps: snake_case keys, `link` not
    `url`, no empty text, no wrapped numbers left, no internal ids."""
    for path, key, value in walk(result):
        where = f"{path}.{key}"
        assert not CAMEL.search(key) and key == key.lower(), where
        assert key != "url" and not key.endswith("_url"), where
        assert value != "" and value != "N/A", where
        assert key not in ("raw", "fmt", "long_fmt", "max_age", "__typename", "message_board_id", "s3_link",
                           "investor_identity"), where
        if isinstance(value, bool):
            assert key.startswith(("is_", "has_", "can_", "are_")), where


# ---- values --------------------------------------------------------------------------

def test_snake_names():
    assert parsers.snake("regularMarketPrice") == "regular_market_price"
    assert parsers.snake("trailingPE") == "trailing_pe"
    assert parsers.snake("logoUrl") == "logo_link"
    assert parsers.snake("averageDailyVolume3Month") == "average_daily_volume_3_month"
    assert parsers.snake("isCMEFuture") == "is_cme_future"
    assert parsers.snake("52WeekChange") == "fifty_two_week_change"
    assert parsers.snake("url") == "link"


def test_when_reads_epochs():
    assert parsers.when(1794182400) == "2026-11-09"                 # a midnight is a date
    assert parsers.when(1796418001) == "2026-12-04T21:00:01Z"
    assert parsers.when(None) is None and parsers.when("x") is None


def test_tidy_unwraps_and_names_units():
    assert parsers.tidy({"raw": 1.5, "fmt": "1.50"}) == 1.5
    assert parsers.tidy({}) is None
    assert parsers.tidy({"raw": 1801170000, "fmt": "2027-01-28"}, "earningsDate") == "2027-01-28"
    # a key that says percent holds a percentage; a yield or a margin stays a fraction
    assert parsers.tidy({"pctHeld": {"raw": 0.0796, "fmt": "7.96%"}}) == {"percent_held": 7.96}
    assert parsers.tidy({"profitMargins": {"raw": 0.27604, "fmt": "27.60%"}}) == {"profit_margins": 0.27604}
    assert parsers.tidy({"ytdReturnPct": {"raw": 0.2766681, "fmt": "27.67%"}}) == {"ytd_return": 0.2766681}
    assert parsers.tidy({"fiveYearAvgDividendYield": {"raw": 0.46, "fmt": "0.46"}}) == {"five_year_avg_dividend_yield": 0.0046}
    assert parsers.tidy({"tradeable": False, "url": "", "maxAge": 1, "fundingToDate": {"raw": 773913152}}) == {
        "is_tradeable": False, "link": None, "funding_to_date": 773913152}
    assert parsers.tidy({"meta": {"date_epoch_ms": 4102462800000, "amount": "0.515"}}) == {
        "meta": {"date": "2100-01-01T05:00:00Z", "amount": 0.515}}


# ---- quotes --------------------------------------------------------------------------

def test_quotes_of_every_kind():
    asked = ["AAPL", "SPY", "VFIAX", "BTC-USD", "EURUSD=X", "GC=F", "^GSPC", "ABRI.PVT", "ZZZZQQ"]
    result = parsers.parse_quotes(load("quotes_kinds"), asked)
    assert result["symbols_not_found"] == ["ZZZZQQ"]
    by = {q["symbol"]: q for q in result["quotes"]}
    assert [q["symbol"] for q in result["quotes"]][:8] == asked[:8]         # the order asked
    assert {q["type"] for q in result["quotes"]} == {"EQUITY", "ETF", "MUTUALFUND", "CRYPTOCURRENCY", "CURRENCY",
                                                     "FUTURE", "INDEX", "PRIVATE_COMPANY", "OPTION"}
    aapl = by["AAPL"]
    assert list(aapl)[:6] == ["symbol", "name", "long_name", "display_name", "type", "link"]
    assert aapl["link"] == "https://finance.yahoo.com/quote/AAPL/"
    assert by["^GSPC"]["link"] == "https://finance.yahoo.com/quote/%5EGSPC/"
    assert aapl["exchange"] == {"code": "NMS", "name": "NasdaqGS", "market": "us_ot_market", "timezone": "America/New_York",
                                "timezone_short": "EST", "gmt_offset_ms": -18000000, "delayed_by_minutes": 15,
                                "quote_source": "Nasdaq Real Time Price", "first_trade_date": "1980-12-12T14:30:00Z"}
    assert list(aapl["regular_market"])[:4] == ["price", "change", "change_percent", "time"]
    assert aapl["regular_market"]["price"] == 345.87 and aapl["regular_market"]["change_percent"] == -0.282546
    assert aapl["regular_market"]["time"] == "2026-12-04T21:00:01Z"
    # the site sends these four as fractions under a key that says percent: x 100 here
    assert aapl["fifty_two_week"]["low_change_percent"] == 42.08775
    assert aapl["fifty_day_average"]["value"] > 300 and abs(aapl["fifty_day_average"]["change_percent"]) < 5
    # and its dividend yield as a percentage: a fraction here, like every other yield
    assert aapl["dividend"] == {"rate": 1.08, "yield": 0.0031, "date": "2026-11-16", "trailing_annual_rate": 1.06,
                                "trailing_annual_yield": 0.003056076}
    assert aapl["earnings"]["is_date_estimate"] is False and aapl["earnings"]["date_start"].startswith("2027-01-28")
    assert by["SPY"]["net_expense_ratio"] == 0.000945 and by["SPY"]["ytd_return"] == pytest.approx(0.0832861)
    assert by["BTC-USD"]["circulating_supply"] > 19_000_000 and by["BTC-USD"]["coin_market_cap_link"].startswith("https://")
    option = next(q for q in result["quotes"] if q["type"] == "OPTION")
    assert option["strike"] > 0 and option["underlying_symbol"] == "AAPL" and option["expire_date"]
    assert_clean(result)


def test_quotes_none_and_ids():
    assert parsers.parse_quotes(load("quotes_none"), ["ZZZZQQ"]) == {"count": 0, "symbols_not_found": ["ZZZZQQ"], "quotes": []}
    ids = load("quotes_quartr")
    assert parsers.quartr_id(ids) == "4742" and parsers.board_id(ids) == "finmb_24937"
    assert parsers.quartr_id(load("quotes_none")) is None
    assert parsers.parse_quote({"symbol": "X", "quoteType": "NONE"})["type"] is None
    assert parsers.parse_quote({}) is None and parsers.parse_quote(None) is None


# ---- the symbol record ---------------------------------------------------------------

def test_details_company():
    d = parsers.parse_details(modules("summary_AAPL"))
    assert (d["symbol"], d["name"], d["type"], d["currency"]) == ("AAPL", "Apple Inc.", "EQUITY", "USD")
    assert d["website"] == "https://www.apple.com" and d["phone"] == "(408) 996-1010"
    assert list(d).index("phone") == list(d).index("investor_relations_website") + 1       # contacts sit together
    assert d["address"] == {"line1": "One Apple Park Way", "line2": "MS 927-4GC", "city": "Cupertino", "state": "CA",
                            "zip": "95014", "country": "United States"}
    assert d["sector_key"] == "technology" and d["industry_key"] == "consumer-electronics" and d["employees"] > 100000
    assert len(d["officers"]) == 10 and d["officers"][0]["total_pay"] == 16759518
    assert d["governance"]["governance_date"] == "2026-12-01"
    assert d["regular_market"]["price"] == 345.87 and d["regular_market"]["change_percent"] == -0.282546    # x 100
    assert d["post_market"]["time"] == "2026-12-05T00:58:20Z"
    assert d["summary"]["dividend_yield"] == 0.0031 and d["summary"]["five_year_avg_dividend_yield"] == 0.0046
    assert d["summary"]["ex_dividend_date"] == "2026-11-12" and "regular_market_open" not in d["summary"]
    assert d["key_statistics"]["held_percent_institutions"] == 66.5 and d["key_statistics"]["profit_margins"] == 0.27604
    assert d["key_statistics"]["last_split_date"] == "2020-08-31"
    assert d["financial_data"]["target_mean_price"] == 347.35843
    assert d["calendar"]["earnings"]["earnings_date"] == ["2027-01-28"]
    assert d["performance"]["performance_overview"]["ytd_return"] == pytest.approx(0.2766681, abs=1e-4)
    assert d["exchange"]["first_trade_date"] == "1980-12-12T14:30:00Z"
    assert_clean(d)


def test_details_fund_crypto_private_and_sparse():
    spy = parsers.parse_details(modules("summary_SPY"))
    assert spy["type"] == "ETF" and spy["officers"] == [] and spy["website"] is None and spy["address"] is None
    assert spy["key_statistics"]["fund_family"] and spy["summary"]["total_assets"] > 1e11
    btc = parsers.parse_details(modules("summary_BTC_USD"))
    assert btc["type"] == "CRYPTOCURRENCY" and btc["description"].startswith("Bitcoin")
    assert btc["crypto"]["from_currency"] == "BTC" and btc["data_providers"][0]["link"].startswith("http")
    assert btc["profile"]["whitepaper"].startswith("http") and btc["summary"]["circulating_supply"] > 19_000_000
    private = parsers.parse_details(modules("summary_ABRI_PVT"))
    assert private["type"] == "PRIVATE_COMPANY" and len(private["funding_rounds"]) == 7
    assert private["funding_rounds"][0]["date"] and private["key_statistics"]["funding_to_date"] == 773913152
    assert private["profile"]["key_facts"] and private["related_companies"]
    sparse = parsers.parse_details(modules("summary_TDRRF"))
    assert sparse["symbol"] == "TDRRF" and sparse["type"] == "EQUITY"
    for d in (spy, btc, private, sparse):
        assert_clean(d)
    assert parsers.parse_details({})["symbol"] is None                       # a partial record gives a partial result


def test_analysis():
    a = parsers.parse_analysis(modules("summary_AAPL"), parsers.parse_ratings(load("ratings_AAPL")))
    assert a["price_targets"] == {"current_price": 345.87, "low": 250, "high": 425, "mean": 347.35843, "median": 356.5,
                                  "analysts": 38}
    assert a["recommendation"] == {"key": "buy", "mean": 2.15909}
    assert a["recommendation_trend"][0] == {"period": "0m", "strong_buy": 6, "buy": 20, "hold": 12, "sell": 3, "strong_sell": 3}
    first = a["earnings_estimates"][0]
    assert first["end_date"] == "2026-12-31" and first["eps_trend"]["seven_days_ago"] == 2.91173
    assert first["eps_revisions"]["up_last_30_days"] == 14
    assert a["earnings_history"][0]["surprise_percent"] == 6.34 and a["earnings_history"][0]["quarter"] == "2025-12-31"
    assert a["earnings_chart"]["quarterly"][0]["difference"] == 0.17             # the site writes it as text
    assert len(a["upgrades_downgrades"]) == 971
    assert a["upgrades_downgrades"][0] == {"date": "2026-11-11T13:02:36Z", "firm": "China Renaissance", "to_grade": "Buy",
                                           "from_grade": "Hold", "action": "up", "price_target_action": "Announces",
                                           "current_price_target": 425, "prior_price_target": 0}
    assert len(a["analysts"]) == 24
    assert a["analysts"][0] == {"analyst": "Wedbush", "rating": "Outperform", "sentiment": 1, "price_target": 400,
                                "adjusted_price_target": 400, "announced_on": "2026-06-26",
                                "scores": {"overall": 71.47, "direction": 75.31, "price_target": 93.4, "magnitude": 50.45},
                                "datapoints": 107}
    assert_clean(a)
    assert parsers.parse_ratings(load("ratings_unknown")) == []
    fund = parsers.parse_analysis(modules("summary_SPY"))
    assert fund["price_targets"] is None and fund["upgrades_downgrades"] == [] and fund["analysts"] == []


def test_holders():
    h = parsers.parse_holders(modules("summary_AAPL"))
    assert h["breakdown"] == {"insiders_percent_held": 1.686, "institutions_percent_held": 66.5,
                              "institutions_float_percent_held": 67.64, "institutions_count": 7792}
    assert h["institutions"][0] == {"report_date": "2026-09-30", "organization": "Blackrock Inc.", "percent_held": 7.96,
                                    "position": 1157077341, "value": 400198334281, "percent_change": -0.51}
    assert len(h["funds"]) == 10 and len(h["insiders"]) == 10 and len(h["insider_transactions"]) == 91
    assert h["insiders"][0]["latest_transaction_date"] == "2025-11-12"
    assert h["insider_transactions"][0]["start_date"] == "2026-12-01" and h["insider_transactions"][0]["shares"] == 2398
    # empty strings in every row of the site's answer: left out
    assert "link" not in h["insiders"][0] and not {"filer_link", "money_text"} & set(h["insider_transactions"][0])
    assert h["insider_purchases"]["buy_info_count"] == 11
    assert_clean(h)
    assert parsers.parse_holders(modules("summary_BTC_USD"))["institutions"] == []


def test_holdings():
    h = parsers.parse_holdings(modules("summary_SPY"))
    assert len(h["holdings"]) == 10 and h["holdings"][0]["symbol"] and 0 < h["holdings"][0]["weight"] < 1
    assert h["holdings"][0]["link"].startswith("https://finance.yahoo.com/quote/")
    assert {w["name"] for w in h["sector_weights"]} >= {"technology", "realestate"} and len(h["sector_weights"]) == 11
    assert h["allocation"]["stock_position"] > 0.9
    assert h["profile"]["category_name"] == "Large Blend" and h["profile"]["fees_expenses_investment"]["annual_report_expense_ratio"] == 0.000945
    assert h["performance"]["performance_overview"]["ytd_return"] < 1          # a fraction, like every return
    assert_clean(h)
    fund = parsers.parse_holdings(modules("summary_VFIAX"))
    assert fund["type"] == "MUTUALFUND" and fund["profile"]["management_info"]["manager_bio"].startswith("Aur")
    company = parsers.parse_holdings(modules("summary_AAPL"))
    assert company["holdings"] == [] and company["profile"] is None


def test_sec_filings_and_transcripts():
    filings = parsers.parse_sec_filings(modules("summary_AAPL"))
    assert filings["count"] == 83
    first = filings["filings"][0]
    assert (first["type"], first["date"]) == ("8-K", "2026-11-09") and first["link"].startswith("https://finance.yahoo.com/sec-filing/AAPL/")
    assert first["exhibits"][0]["type"] == "8-K" and first["exhibits"][0]["link"].endswith(".htm")
    assert parsers.parse_sec_filings(modules("summary_SPY"))["filings"] == []
    transcripts = parsers.parse_transcripts(modules("summary_AAPL"))
    assert transcripts["count"] == 12
    assert transcripts["transcripts"][0] == {
        "id": "AAPL-Q4-2026-earnings_call-702819", "title": "AAPL Q4 FY2026 earnings call transcript",
        "link": "https://finance.yahoo.com/quote/AAPL/earnings/AAPL-Q4-2026-earnings_call-702819.html",
        "event_type": "Earnings call", "fiscal_year": 2026, "fiscal_period": "Q4", "held_at": "2026-11-02T22:00:00Z",
        "updated_at": "2026-11-03T19:41:45Z"}
    # the id a row carries is what transcripts/details takes
    assert refs.resolve_transcript(transcripts["transcripts"][0]["link"]) == transcripts["transcripts"][0]["id"]
    assert_clean(filings)
    assert_clean(transcripts)


def test_transcript():
    t = parsers.parse_transcript(load("transcript_AAPL_702819"), "AAPL-Q4-2026-earnings_call-702819")
    assert t["id"] == "AAPL-Q4-2026-earnings_call-702819" and t["fiscal_period"] == "Q4" and t["is_latest"] is True
    assert len(t["speakers"]) == 15 and t["paragraphs_count"] == 122 == len(t["paragraphs"])
    assert t["paragraphs"][0]["speaker"] == "Suhasini Chandramouli" and t["paragraphs"][0]["role"] == "Head of Investor Relations"
    assert t["paragraphs"][0]["start_seconds"] == 0.02 and t["text"].startswith("Good afternoon")
    assert_clean(t)


# ---- history, options, statements ----------------------------------------------------

def test_history_monthly_with_events():
    h = parsers.parse_history(load("chart_AAPL_10y_monthly"))
    assert (h["symbol"], h["currency"], h["interval"], h["range"]) == ("AAPL", "USD", "1mo", "10y")
    assert h["count"] == len(h["bars"]) == 121
    first = h["bars"][0]
    assert first["date"] == "2017-01-01" and first["time"] == "2017-01-01T05:00:00Z"
    assert first["open"] < first["high"] and first["adjusted_close"] < first["close"] and first["volume"] > 0
    assert [b["date"] for b in h["bars"]] == sorted(b["date"] for b in h["bars"])
    assert len(h["dividends"]) == 40 and h["dividends"][0] == {"date": "2017-02-09", "amount": 0.1425}
    assert h["splits"] == [{"date": "2020-08-31", "ratio": "4:1", "numerator": 4, "denominator": 1}]
    assert h["regular_market"]["price"] == 345.87 and h["exchange"]["timezone"] == "America/New_York"
    assert h["trading_periods"]["regular"] == {"start": "2026-12-04T14:30:00Z", "end": "2026-12-04T21:00:00Z"}
    assert_clean(h)


def test_history_intraday_and_daily():
    intraday = parsers.parse_history(load("chart_AAPL_1d_30m_prepost"))
    assert intraday["interval"] == "30m" and intraday["count"] == 33
    assert intraday["bars"][0]["time"] == "2026-12-04T09:00:00Z" and intraday["bars"][0]["adjusted_close"] is None
    daily = parsers.parse_history(load("chart_AAPL_5d"))
    assert daily["count"] == 5 and daily["dividends"] == [] and daily["splits"] == []
    # the chart call sends 32-bit floats (351.19 arrives as 351.19000244140625): the bars carry the site's own digits
    assert {k: daily["bars"][1][k] for k in ("open", "high", "low", "close", "adjusted_close")} == {
        "open": 350.99, "high": 351.72, "low": 348.45, "close": 351.19, "adjusted_close": 351.19}
    assert daily["bars"][0]["close"] == 354 and daily["bars"][0]["volume"] == 62214900


@pytest.mark.parametrize("sent, price", [
    (345.8699951171875, 345.87), (52760.890625, 52760.89), (1.0882933139801025, 1.0882933),
    (3.999999989900971e-06, 4e-06), (7344.72998046875, 7344.73), (354.0, 354), (None, None),
])
def test_price32(sent, price):
    assert parsers._price32(sent) == price


def test_options():
    o = parsers.parse_options(load("options_AAPL"))
    assert o["symbol"] == "AAPL" and o["expiration"] == "2026-12-07" and len(o["expirations"]) == 24
    assert o["expirations"][0] == "2026-12-07" and len(o["strikes"]) == 47
    assert (o["calls_count"], o["puts_count"]) == (44, 47)
    assert o["calls"][0] == {
        "contract_symbol": "AAPL261207C00270000", "strike": 270, "expiration": "2026-12-07", "currency": "USD",
        "last_price": 75.29, "bid": 75.05, "ask": 77.1, "change": 0.19000244, "change_percent": 0.25299928, "volume": 56,
        "open_interest": 3, "implied_volatility": 1.2773473632812498, "is_in_the_money": True,
        "last_trade_at": "2026-12-04T20:53:09Z", "contract_size": "REGULAR"}
    assert o["underlying"]["symbol"] == "AAPL" and o["underlying"]["regular_market"]["price"] == 345.87
    assert_clean(o)
    none = parsers.parse_options(load("options_VFIAX_none"))
    assert none["expirations"] == [] and none["calls"] == [] and none["underlying"]["symbol"] == "VFIAX"
    assert parsers.parse_options(load("options_unknown")) is None
    assert parsers.option_expirations(load("options_AAPL"))[0] == 1796601600


def _statement(fixture, symbol, kind, period):
    names = {code: name for name, code in statements.BY_STATEMENT[kind]}
    return parsers.parse_statements(load(fixture), symbol, kind, period, names)


def test_statements():
    income = _statement("statements_AAPL_income_annual", "AAPL", "income", "annual")
    assert income["currency"] == "USD" and [p["date"] for p in income["periods"]] == [
        "2026-09-30", "2025-09-30", "2024-09-30", "2023-09-30"]
    newest = income["periods"][0]
    assert list(newest)[:4] == ["date", "period_type", "currency", "total_revenue"]         # the page's own order
    assert newest["total_revenue"] == 478834000000 and newest["gross_profit"] == 233602000000
    assert newest["period_type"] == "12M" and newest["pretax_income"] == 159237000000
    assert newest["geographic_segments"] == []                  # the split by segment comes with the older years
    assert len(income["periods"][1]["geographic_segments"]) == 7 and len(income["periods"][1]["business_segments"]) == 5
    assert all(s["name"] and s["value"] > 0 for s in income["periods"][1]["business_segments"])
    assert all(set(p) == set(newest) for p in income["periods"])                            # every row, every line
    balance = _statement("statements_AAPL_balance_quarterly", "AAPL", "balance_sheet", "quarterly")
    assert balance["count"] == 5 and balance["periods"][0]["period_type"] == "3M"
    assert balance["periods"][0]["total_assets"] == 404548000000
    trailing = _statement("statements_JPM_cash_flow_trailing", "JPM", "cash_flow", "trailing")
    # lines the bank stopped reporting carry dates back to 1998: only the newest year is the trailing statement
    assert [p["date"] for p in trailing["periods"]] == ["2026-09-30", "2025-12-31"]
    assert trailing["periods"][0]["period_type"] == "TTM"
    for result in (income, balance, trailing):
        assert_clean(result)
    for empty in ("statements_unknown", "statements_SPY_none"):
        assert _statement(empty, "X", "income", "annual")["periods"] == []


def test_statement_tables():
    assert statements.INCOME[0] == ("TotalRevenue", "EQT07")
    for lines in statements.BY_STATEMENT.values():
        assert len(lines) > 200 and len({code for _, code in lines}) == len(lines)
    assert set(statements.PERIOD_SUFFIX) == set(refs.PERIODS)


# ---- insights, similar ---------------------------------------------------------------

def test_insights():
    i = parsers.parse_insights(load("insights_AAPL"))
    assert i["symbol"] == "AAPL" and i["technical_events"]["short_term_outlook"]["direction"] in ("Bullish", "Bearish", "Neutral")
    assert i["key_technicals"]["support"] > 0 and i["valuation"]["description"]
    assert i["company_snapshot"]["company"]["innovativeness"] is not None
    # the research report titles and the Morningstar teaser stay out
    assert not {"reports", "upsell", "upsell_search_dd", "sec_reports"} & set(i)
    assert_clean(i)
    assert parsers.parse_insights(load("insights_unknown")) is None


def test_similar():
    scored = parsers.similar_symbols(load("similar_AAPL"))
    assert scored[0] == ("AMZN", 0.181105) and len(scored) == 5
    result = parsers.parse_similar("AAPL", [("SPY", 0.5), ("NOPE", 0.1)], load("quotes_kinds"))
    assert result["count"] == 2 and result["similar"][0]["score"] == 0.5 and result["similar"][0]["name"]
    assert result["similar"][1] == {"symbol": "NOPE", "name": None, "long_name": None, "display_name": None, "type": None,
                                    "link": "https://finance.yahoo.com/quote/NOPE/", "score": 0.1}


# ---- search --------------------------------------------------------------------------

def test_lookup():
    r = parsers.parse_lookup(load("lookup_apple_equity"), "apple", "equity", 1, 25)
    assert len(r["results"]) == 25 and r["results"][0]["symbol"] == "AAPL" and r["results"][0]["type"] == "equity"
    assert r["results"][0]["regular_market"]["price"] == pytest.approx(345.87)
    assert r["pagination"] == {"page": 1, "items_per_page": 25, "total_pages": 3, "total_count": 56}
    assert r["totals_by_type"]["private_company"] is not None
    page2 = parsers.parse_lookup(load("lookup_apple_all_p2"), "apple", "all", 2, 25)
    assert page2["pagination"]["total_count"] == 137 and page2["results"][0]["symbol"] != "AAPL"
    nothing = parsers.parse_lookup(load("lookup_nothing"), "zzqqxxyy", "all", 1, 25)
    assert nothing["results"] == [] and nothing["pagination"]["total_count"] == 0
    assert_clean(r)


def test_suggestions():
    s = parsers.parse_suggestions(load("suggestions_apple"), "apple")
    assert s["count"] == 7 and s["symbols"][0]["symbol"] == "AAPL" and s["symbols"][0]["exchange_name"] == "NASDAQ"
    assert s["news"] and s["news"][0]["published_at"].endswith("Z") and s["news"][0]["link"].startswith("https://")
    assert_clean(s)
    nothing = parsers.parse_suggestions(load("suggestions_nothing"), "zzqqxxyy")
    assert nothing["symbols"] == [] and nothing["news"] == []


# ---- screeners, calendars, markets ---------------------------------------------------

def test_screener():
    r = parsers.parse_screener(load("screener_most_actives"), 1, 5)
    assert r["title"] == "Most Actives" and len(r["results"]) == 5
    assert r["pagination"]["total_count"] > 100 and r["pagination"]["total_pages"] == -(-r["pagination"]["total_count"] // 5)
    assert all(q["regular_market"]["volume"] > 0 for q in r["results"])
    assert_clean(r)
    funds = parsers.parse_screener(load("screener_top_mutual_funds"), 1, 3)
    assert {q["type"] for q in funds["results"]} == {"MUTUALFUND"}
    scan = parsers.parse_screener(load("screener_scan"), 1, 5)
    assert scan["results"][0]["market_cap"] >= scan["results"][-1]["market_cap"]
    past = parsers.parse_screener(load("screener_past_end"), 51, 100)
    assert past["results"] == [] and past["pagination"]["total_count"] > 100


def test_calendars():
    earnings = parsers.parse_calendar(load("calendar_earnings"), 1, 10)
    assert earnings["events"][0] == {
        "symbol": "AVGO", "company": "Broadcom Inc.", "link": "https://finance.yahoo.com/quote/AVGO/",
        "event": "Q4 2026 Earnings Announcement", "starts_at": "2026-12-09T21:00:00Z", "time_of_day": "AMC",
        "is_date_estimate": False, "eps_estimate": 3.83, "eps_actual": None, "eps_surprise_percent": None,
        "timezone_short": "EST", "gmt_offset_ms": -18000000, "market_cap": 1514099885617.5906}
    assert earnings["pagination"]["total_count"] > 300
    splits = parsers.parse_calendar(load("calendar_splits"), 1, 10)["events"][0]
    assert set(splits) == {"symbol", "company", "link", "starts_at", "is_optionable", "old_share_worth", "share_worth"}
    ipo = parsers.parse_calendar(load("calendar_ipo"), 1, 10)["events"][0]
    # the filing and amended dates and the share count come empty in every IPO row: left out
    assert set(ipo) == {"symbol", "company", "link", "exchange", "starts_at", "price_from", "price_to", "offer_price",
                        "currency", "deal_type"}
    economic = parsers.parse_calendar(load("calendar_economic"), 1, 10)["events"]
    assert set(economic[0]) == {"event", "country", "starts_at", "period", "actual", "prior", "originally_reported"}
    assert any(isinstance(e["prior"], (int, float)) for e in economic)          # the site writes the figures as text
    for name in ("calendar_earnings", "calendar_splits", "calendar_ipo", "calendar_economic"):
        assert_clean(parsers.parse_calendar(load(name), 1, 10))
    empty = parsers.parse_calendar(load("calendar_empty"), 1, 100)
    assert empty["events"] == [] and empty["pagination"]["total_count"] == 0


def test_trending_and_markets():
    scored = parsers.trending_symbols(load("trending_US"))
    assert len(scored) == 25 and scored[0][0] == "BTC-USD" and scored[0][1] > 0
    assert parsers.trending_symbols(load("trending_unknown")) == []
    result = parsers.parse_trending("US", [("SPY", 9.5), ("NOPE", 1)], load("quotes_kinds"))
    assert result["count"] == 1 and result["quotes"][0]["trending_score"] == 9.5 and result["quotes"][0]["symbol"] == "SPY"
    summary = parsers.parse_market_summary(load("market_summary"))
    assert len(summary) == 15 and summary[0]["symbol"] == "^GSPC" and summary[0]["regular_market"]["price"] > 1000
    assert parsers.market_symbols(load("market_world_indices"), "world_indices")[:2] == ["^GSPC", "^DJI"]
    assert parsers.market_symbols(load("market_world_indices"), "bonds") == []
    for row in summary:
        assert_clean(row)


def test_sectors():
    s = parsers.parse_sectors(load("sectors"))
    assert s["count"] == 11 and {r["key"] for r in s["sectors"]} == set(refs.SECTORS)
    tech = next(r for r in s["sectors"] if r["key"] == "technology")
    assert tech["name"] == "Technology" and 0 < tech["market_weight"] < 1 and abs(tech["regular_market_change_percent"]) < 20
    assert s["market"]["sectors_count"] == 11 and s["market"]["market_cap"] > 1e13
    sector = parsers.parse_sector(load("sector_technology"))
    assert sector["key"] == "technology" and sector["description"].startswith("Companies engaged")
    assert len(sector["top_companies"]) == 50 and sector["top_companies"][0]["symbol"] == "AAPL"
    assert sector["top_companies"][0]["regular_market_change_percent"] == -0.282546
    assert len(sector["top_etfs"]) == 10 and len(sector["top_mutual_funds"]) == 10
    assert {"key": "semiconductors", "name": "Semiconductors"}.items() <= sector["industries"][0].items()
    assert sector["overview"]["companies_count"] == 873 and "research_reports" not in sector
    industry = parsers.parse_sector(load("industry_consumer_electronics"))
    assert (industry["key"], industry["sector_key"]) == ("consumer-electronics", "technology")
    assert industry["top_growth_companies"][0]["growth_estimate"] == 2.375 and industry["industries"] == []
    for result in (s, sector, industry):
        assert_clean(result)


# ---- news, articles, posts -----------------------------------------------------------

def test_news():
    n = parsers.parse_news(load("news_MSFT"), 1, 20)
    assert len(n["news"]) == 20 and n["pagination"] == {"page": 1, "items_per_page": 20, "total_pages": 10, "total_count": 187}
    story = n["news"][0]
    assert story["id"] and story["title"] and story["link"].startswith("https://") and story["published_at"].endswith("Z")
    assert story["provider"]["name"] and "MSFT" in {s for row in n["news"] for s in row["symbols"]}
    assert {row["type"] for row in n["news"]} <= {"story", "video"}
    assert parsers.parse_news(load("news_MSFT"), 2, 20)["news"] == []           # the answer holds slots 0 to 19 only
    assert parsers.parse_news(load("news_MSFT"), 2, 10)["news"][0] == n["news"][10]
    # a page asked by cursor: the answer's first slot is the page's first
    assert parsers.parse_news(load("news_MSFT"), 3, 20, first_index=40)["news"] == n["news"]
    assert parsers.parse_news(load("news_MSFT"), 3, 20, first_index=20)["news"] == []
    assert parsers.news_session(load("news_MSFT")) is None or isinstance(parsers.news_session(load("news_MSFT")), str)
    home = parsers.parse_news(load("news_home"), 1, 20)
    assert len(home["news"]) == 20 and home["pagination"]["total_count"] == 100
    assert parsers.parse_news(load("news_unknown"), 1, 20) == {
        "pagination": {"page": 1, "items_per_page": 20, "total_pages": 0, "total_count": 0}, "news": []}
    assert parsers._story({"asset": None}) is None and parsers._story({"__typename": "AssetError"}) is None
    assert_clean(n)
    assert_clean(home)


def test_article():
    a = parsers.parse_article(load("article"))
    assert a["title"].startswith("Warren Buffett Said") and a["type"] == "story" and a["read_time_minutes"] == 9
    assert a["link"] == "https://finance.yahoo.com/markets/stocks/articles/warren-buffett-said-wrong-ibm-024700788.html"
    assert a["source_link"].startswith("https://247wallst.com/") and a["published_at"] == "2026-12-05T02:47:00Z"
    assert a["authors"][0]["name"] == "Danielle Liverance" and a["provider"]["name"] == "24/7 Wall St."
    assert "IBM" in a["symbols"] and a["images"][0]["alt_text"].startswith("Close-up of Warren Buffett")
    assert a["body"].startswith("Quick Read\n\n- IBM (NYSE: IBM) jumped 9%") and "<" not in a["body"][:2000]
    assert_clean(a)
    assert parsers.parse_article(load("article_not_found")) is None


def test_article_body_blocks():
    blocks = [
        {"nodeId": "1", "type": "heading"}, {"nodeId": "2", "parentNodeId": "1", "type": "text", "text": "Title"},
        {"nodeId": "3", "type": "bulletList"}, {"nodeId": "4", "parentNodeId": "3", "type": "listItem"},
        {"nodeId": "5", "parentNodeId": "4", "type": "paragraph"}, {"nodeId": "6", "parentNodeId": "5", "type": "text", "text": "one"},
        {"nodeId": "7", "type": "table"}, {"nodeId": "8", "parentNodeId": "7", "type": "tableRow"},
        {"nodeId": "9", "parentNodeId": "8", "type": "tableCell"}, {"nodeId": "10", "parentNodeId": "9", "type": "text", "text": "a"},
        {"nodeId": "11", "parentNodeId": "8", "type": "tableCell"}, {"nodeId": "12", "parentNodeId": "11", "type": "text", "text": "b"},
    ]
    assert parsers._article_text(blocks) == "Title\n\n- one\n\na | b"
    assert parsers._article_text(None) is None


def test_posts():
    p = parsers.parse_posts(load("posts_AAPL"), "AAPL", 1, 10)
    assert p["link"] == "https://finance.yahoo.com/quote/AAPL/community/" and len(p["posts"]) == 8    # two slots came empty
    post = next(x for x in p["posts"] if x["comments"])
    assert post["type"] == "post" and post["created_at"].endswith("Z") and post["comments_count"] >= 1
    assert post["author"]["username"] and post["comments"][0]["type"] == "comment" and post["comments"][0]["body"]
    assert "comments" not in post["comments"][0]
    assert p["pagination"] == {"page": 1, "items_per_page": 10, "total_pages": None, "total_count": None, "has_next": False}
    assert_clean(p)                                                              # investor_identity stays out
    assert parsers.parse_posts(load("posts_unknown"), "X", 1, 50)["posts"] == []


# ---- reference resolvers -------------------------------------------------------------

@pytest.mark.parametrize("value, symbol", [
    ("aapl", "AAPL"), (" BRK-B ", "BRK-B"), ("^gspc", "^GSPC"), ("EURUSD=X", "EURUSD=X"), ("RELIANCE.NS", "RELIANCE.NS"),
    ("https://finance.yahoo.com/quote/AAPL/", "AAPL"), ("https://finance.yahoo.com/quote/%5EGSPC/history/?p=1", "^GSPC"),
    ("finance.yahoo.com/quote/BTC-USD", "BTC-USD"), ("https://uk.finance.yahoo.com/quote/VOD.L/", "VOD.L"),
    ("AAPL261207C00270000", "AAPL261207C00270000"),
])
def test_resolve_symbol(value, symbol):
    assert refs.resolve_symbol(value) == symbol


@pytest.mark.parametrize("value", ["", "not a symbol!", "https://example.com/quote/AAPL", "https://finance.yahoo.com/news/",
                                   "A" * 40, "<script>"])
def test_resolve_symbol_refuses(value):
    with pytest.raises(ValueError):
        refs.resolve_symbol(value)


def test_resolve_article_and_transcript():
    slug = "warren-buffett-said-wrong-ibm-024700788"
    assert refs.resolve_article(f"https://finance.yahoo.com/markets/stocks/articles/{slug}.html") == slug
    assert refs.resolve_article(f"https://finance.yahoo.com/news/{slug}.html?guccounter=1") == slug
    assert refs.resolve_article("https://finance.yahoo.com/technology/article/bill-gates-warns-congress-080200172") == \
        "bill-gates-warns-congress-080200172"
    assert refs.resolve_article(slug) == slug and refs.resolve_article(slug + ".html") == slug
    for bad in ("https://example.com/a-story-123456.html", "https://finance.yahoo.com/quote/AAPL/", "x", "Not A Slug"):
        with pytest.raises(ValueError):
            refs.resolve_article(bad)
    link = "https://finance.yahoo.com/quote/BRK-B/earnings/BRK-B-Q3-2026-earnings_call-12345.html"
    assert refs.resolve_transcript(link) == "BRK-B-Q3-2026-earnings_call-12345"
    assert refs.transcript_parts("BRK-B-Q3-2026-earnings_call-12345") == ("BRK-B", "earnings_call", "12345")
    assert refs.resolve_transcript("aapl-Q4-2026-earnings_call-702819") == "AAPL-Q4-2026-earnings_call-702819"
    for bad in ("AAPL", "https://example.com/AAPL-Q4-2026-earnings_call-702819.html", ""):
        with pytest.raises(ValueError):
            refs.resolve_transcript(bad)


def test_slug_and_links():
    assert refs.slug("Consumer Electronics") == "consumer-electronics" and refs.slug("technology") == "technology"
    assert refs.slug("Software - Infrastructure") == "software-infrastructure"
    with pytest.raises(ValueError):
        refs.slug("!!!")
    assert refs.quote_link("^GSPC") == "https://finance.yahoo.com/quote/%5EGSPC/" and refs.quote_link(None) is None
