"""Offline tests for the Yahoo Finance transport and the endpoint logic
around it: a fake session answers the fixtures, nothing reaches the network.

    python -m pytest yahoo_finance/test_fetch.py -q
"""
import gzip
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config  # noqa: E402
import identity_pool  # noqa: E402
from yahoo_finance import api, fetch, parsers, queries  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


def text(name):
    path = os.path.join(FIXTURES, name)
    if os.path.exists(path + ".json.gz"):
        with gzip.open(path + ".json.gz", "rt", encoding="utf-8") as f:
            return f.read()
    with open(path + ".json", encoding="utf-8") as f:
        return f.read()


def load(name):
    return json.loads(text(name))


class Answer:
    def __init__(self, status=200, body="", cookies=None):
        self.status_code, self.text, self.cookies = status, body, cookies or {}

    def json(self):
        return json.loads(self.text)


class Jar(dict):
    def get_dict(self):
        return dict(self)


class Session:
    """Answers each request from a queue (the last answer repeats) and keeps what was sent."""

    def __init__(self, *answers):
        self.answers, self.sent, self.cookies = list(answers), [], Jar()

    def request(self, method, url, **kw):
        self.sent.append((method, url, kw))
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        self.cookies.update(answer.cookies)
        return answer

    def get(self, url, **kw):
        return self.request("GET", url, **kw)

    def close(self):
        pass


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    """No backoff sleeps, and a pool of its own whose mint counts: crumb-1, crumb-2, ..."""
    minted = []

    def mint(key, hint=None):
        minted.append(1)
        return {"cookie": f"A3=cookie-{len(minted)}", "crumb": f"crumb-{len(minted)}"}
    monkeypatch.setattr(config, "RETRY_BACKOFF", 0)
    monkeypatch.setattr(fetch, "_drop_session", lambda: None)
    monkeypatch.setattr(fetch, "_crumbs", identity_pool.Pool("yahoo-finance-test", mint, min_interval=0))
    return minted


def use(monkeypatch, *answers):
    sess = Session(*answers)
    monkeypatch.setattr(fetch, "_session", lambda: sess)
    return sess


# ---- the cookie and its crumb --------------------------------------------------------

def test_a_crumb_call_carries_the_shared_pair(monkeypatch, quiet):
    sess = use(monkeypatch, Answer(body=text("quotes_kinds")))
    sess.cookies["B"] = "left over"                    # a cookie from an earlier answer never rides along
    assert len(fetch.fetch_quotes(["AAPL", "SPY"])["quoteResponse"]["result"]) == 9
    method, url, kw = sess.sent[0]
    assert (method, url) == ("GET", "https://query1.finance.yahoo.com/v7/finance/quote")
    assert kw["params"] == {"symbols": "AAPL,SPY", "formatted": "false", "enablePrivateCompany": "true",
                            "overnightPrice": "true", "lang": "en-US", "region": "US", "crumb": "crumb-1"}
    assert kw["headers"]["cookie"] == "A3=cookie-1" and sess.cookies == {}
    fetch.fetch_quotes(["MSFT"])
    assert len(quiet) == 1                             # one pair for every call


def test_a_refused_crumb_is_replaced_and_the_call_retried(monkeypatch, quiet):
    sess = use(monkeypatch, Answer(status=401, body='{"finance":{"error":{"code":"Unauthorized","description":"Invalid Crumb"}}}'),
               Answer(body=text("quotes_kinds")))
    assert fetch.fetch_quotes(["AAPL"])["quoteResponse"]["result"]
    assert [kw["params"]["crumb"] for _, _, kw in sess.sent] == ["crumb-1", "crumb-2"]
    assert sess.sent[1][2]["headers"]["cookie"] == "A3=cookie-2" and len(quiet) == 2


def test_a_call_without_a_crumb_sends_no_cookie(monkeypatch, quiet):
    sess = use(monkeypatch, Answer(body=text("chart_AAPL_5d")))
    fetch.fetch_chart("AAPL", "1d", range_="5d")
    method, url, kw = sess.sent[0]
    assert url == "https://query1.finance.yahoo.com/v8/finance/chart/AAPL"
    assert "cookie" not in kw["headers"] and "crumb" not in kw["params"] and not quiet
    assert kw["params"]["interval"] == "1d" and kw["params"]["range"] == "5d"
    assert kw["params"]["events"] == "capitalGain|div|split"


def test_mint(monkeypatch):
    sess = Session(Answer(status=404, cookies={"A3": "d=AQAB&S=xyz"}), Answer(body="AbCdEf.123/x\n"))
    monkeypatch.setattr(fetch, "_new_session", lambda: sess)
    assert fetch._mint("") == {"cookie": "A3=d=AQAB&S=xyz", "crumb": "AbCdEf.123/x"}
    assert [url for _, url, _ in sess.sent] == ["https://fc.yahoo.com/", "https://query1.finance.yahoo.com/v1/test/getcrumb"]
    assert sess.sent[1][2]["headers"]["cookie"] == "A3=d=AQAB&S=xyz" and sess.sent[1][2]["headers"]["accept"] == "text/plain"
    for answers in ([Answer(status=404)],                                                     # no cookie set
                    [Answer(status=404, cookies={"A3": "x"}), Answer(status=429, body="Too Many Requests")],
                    [Answer(status=404, cookies={"A3": "x"}), Answer(body="<html>consent</html>")],
                    [Answer(status=404, cookies={"A3": "x"}), Answer(body="")]):
        sess = Session(*answers)
        with pytest.raises(fetch.YahooFinanceBlocked):
            fetch._mint("")
    sess = Session(ConnectionError("reset"))
    with pytest.raises(fetch.YahooFinanceUpstreamError):
        fetch._mint("")


# ---- one request ---------------------------------------------------------------------

def test_statuses(monkeypatch):
    sess = use(monkeypatch, Answer(status=429, body="Too Many Requests"))
    with pytest.raises(fetch.YahooFinanceBlocked):
        fetch.fetch_chart("AAPL", "1d", range_="5d")
    assert len(sess.sent) == config.MAX_RETRIES                                 # a refusal is retried, then raised
    sess = use(monkeypatch, Answer(status=502, body="bad gateway"), ConnectionError("reset"), Answer(body=text("chart_AAPL_5d")))
    assert fetch.fetch_chart("AAPL", "1d", range_="5d")["chart"]["result"] and len(sess.sent) == 3
    sess = use(monkeypatch, Answer(status=404, body='{"chart":{"result":null,"error":{"code":"Not Found","description":"No data found, symbol may be delisted"}}}'))
    with pytest.raises(fetch.YahooFinanceNotFound, match="symbol ZZZZQQ not found"):
        fetch.fetch_chart("ZZZZQQ", "1d", range_="5d")
    assert len(sess.sent) == 1                                                  # not found is an answer: no retry
    words = "1m data not available for startTime=1 and endTime=2. Only 8 days worth of 1m granularity data are allowed"
    sess = use(monkeypatch, Answer(status=422, body=json.dumps({"chart": {"result": None, "error": {"code": "Unprocessable Entity", "description": words}}})))
    with pytest.raises(fetch.YahooFinanceBadRequest, match="Only 8 days worth"):
        fetch.fetch_chart("AAPL", "1m", range_="1y")
    assert len(sess.sent) == 1
    use(monkeypatch, Answer(body="<html>Will be right back</html>"))
    with pytest.raises(fetch.YahooFinanceBlocked):
        fetch.fetch_chart("AAPL", "1d", range_="5d")


def test_error_text():
    assert fetch._error_text({"finance": {"error": {"code": "Bad Request", "description": "Missing fields"}}}) == "Missing fields"
    assert fetch._error_text({"error": {"code": "internal-error"}}) == "internal-error"
    assert fetch._error_text({"message": "Unauthorized"}) == "Unauthorized"
    assert fetch._error_text(None) == "" and fetch._error_text({"chart": {"result": []}}) == ""


def test_news_call_is_the_pages_own(monkeypatch, quiet):
    sess = use(monkeypatch, Answer(body=text("news_MSFT")))
    fetch.fetch_ticker_news("MSFT", 40)
    method, url, kw = sess.sent[0]
    assert (method, url) == ("POST", "https://nexus-finance-prod.media.yahoo.com/")
    assert kw["json"]["operationName"] == queries.TICKER_NEWS_OPERATION
    assert kw["json"]["variables"] == queries.ticker_news_variables("MSFT", 40)
    assert kw["headers"]["x-yahoo-cg-client-name"] == "finance" and "cookie" not in kw["headers"] and not quiet


# ---- endpoint logic ------------------------------------------------------------------

def test_history_spans(monkeypatch):
    asked = []

    def chart(symbol, interval, range_=None, period1=None, period2=None, prepost=False):
        asked.append((range_, period1, period2))
        return load("chart_AAPL_10y_monthly")
    monkeypatch.setattr(fetch, "fetch_chart", chart)
    result = api._bars("AAPL", "1mo", None, None, None, False)
    assert asked[-1] == ("1mo", None, None) and result["range"] == "1mo" and result["interval"] == "1mo"
    api._bars("AAPL", "1mo", "max", None, None, False)
    assert asked[-1][0] is None and asked[-1][1] == 0 and asked[-1][2] > 1_700_000_000        # the whole span, by dates
    result = api._bars("AAPL", "1mo", None, "2020-01-01", "2020-12-31", False)
    assert asked[-1] == (None, 1577836800, 1609459200) and result["range"] is None            # the end day included
    with pytest.raises(ValueError, match="interval: the site serves 1mo bars for this span, not 1d"):
        api._bars("AAPL", "1d", "10y", None, None, False)
    monkeypatch.setattr(parsers, "parse_history", lambda payload, interval=None: {"interval": interval})
    assert api._bars("AAPL", "1m", None, None, None, False)["range"] == "5d" and asked[-1][0] == "5d"   # 1m reaches 8 days back

    def refused(*a, **kw):
        raise fetch.YahooFinanceBadRequest("Only 8 days worth of 1m granularity data are allowed")
    monkeypatch.setattr(fetch, "fetch_chart", refused)
    with pytest.raises(ValueError, match="interval: Only 8 days worth"):
        api._history("AAPL", "1m", "1y", None, None, False)


def test_options_expiration(monkeypatch):
    monkeypatch.setattr(fetch, "fetch_options", lambda symbol, date=None: load("options_AAPL"))
    assert api._options("AAPL", None)["expiration"] == "2026-12-07"
    assert api._options("AAPL", "2026-12-07")["calls_count"] == 44
    with pytest.raises(ValueError, match="expiration: AAPL has no chain expiring 2026-12-06; its expirations: 2026-12-07"):
        api._options("AAPL", "2026-12-06")
    monkeypatch.setattr(fetch, "fetch_options", lambda symbol, date=None: load("options_VFIAX_none"))
    with pytest.raises(ValueError, match="none: this symbol has no options"):
        api._options("VFIAX", "2026-12-07")
    monkeypatch.setattr(fetch, "fetch_options", lambda symbol, date=None: load("options_unknown"))
    with pytest.raises(fetch.YahooFinanceNotFound):
        api._options("ZZZZQQ", None)


def _with_cursor(payload, session, index):
    payload = json.loads(json.dumps(payload))
    payload["data"]["lightyearList"]["main"]["pagination"] = {"nextPage": True,
                                                              "endCursor": fetch.news_cursor(session, index)}
    return payload


def test_news_cursor():
    cursor = fetch.news_cursor("b84b1a48-db30-4397-8ff1-8b90b6e654fb", 20)
    assert cursor == "eyJzZXNzaW9uSWQiOiJiODRiMWE0OC1kYjMwLTQzOTctOGZmMS04YjkwYjZlNjU0ZmIiLCJpbmRleCI6MjB9"   # the site's own
    assert parsers.news_session(_with_cursor(load("news_MSFT"), "s-1", 20)) == "s-1"
    assert parsers.news_session({"data": {"lightyearList": {"main": {"pagination": {"endCursor": None}}}}}) is None
    assert parsers.news_session({"data": {"lightyearList": {"main": {"pagination": {"endCursor": "%%"}}}}}) is None


def test_news_pages_after_the_first_ride_the_cursor(monkeypatch):
    asked = []

    def news(symbol, first, after=None):
        asked.append((first, after))
        return _with_cursor(load("news_MSFT"), "s-1", first)
    monkeypatch.setattr(fetch, "fetch_ticker_news", news)
    monkeypatch.setattr(api, "_require", lambda symbol: None)
    page = api._symbol_news("MSFT", 1)
    assert asked == [(20, None)] and len(page["news"]) == 20 and page["link"] == "https://finance.yahoo.com/quote/MSFT/news/"
    asked.clear()
    page = api._symbol_news("MSFT", 3)
    # one story for the ranking session, then 20 from the 40th on in that session
    assert asked == [(1, None), (20, fetch.news_cursor("s-1", 40))]
    assert len(page["news"]) == 20 and page["pagination"]["page"] == 3 and page["pagination"]["total_count"] == 187
    monkeypatch.setattr(fetch, "fetch_ticker_news", lambda symbol, first, after=None: load("news_unknown"))
    assert api._symbol_news("MSFT", 2)["news"] == []                        # no cursor: no page past the first

    def unknown(symbol):
        raise fetch.YahooFinanceNotFound(f"symbol {symbol} not found")
    monkeypatch.setattr(api, "_require", unknown)
    with pytest.raises(fetch.YahooFinanceNotFound):
        api._symbol_news("ZZZZQQ", 1)
    homes = []
    monkeypatch.setattr(fetch, "fetch_home_news",
                        lambda first, after=None: homes.append((first, after)) or _with_cursor(load("news_home"), "h-1", first))
    assert len(api._news(5)["news"]) == 20 and homes == [(1, None), (20, fetch.news_cursor("h-1", 80))]


def test_transcript_and_posts_need_the_symbols_ids(monkeypatch):
    monkeypatch.setattr(api, "_symbol_ids", lambda symbol: {"quartr_id": "4742", "board_id": "finmb_24937"})
    monkeypatch.setattr(fetch, "fetch_transcript", lambda quartr, kind, event: load("transcript_AAPL_702819"))
    result = api._transcript("AAPL-Q4-2026-earnings_call-702819")
    assert list(result)[:3] == ["id", "symbol", "link"] and result["symbol"] == "AAPL"
    assert result["link"] == "https://finance.yahoo.com/quote/AAPL/earnings/AAPL-Q4-2026-earnings_call-702819.html"
    asked = []

    def posts(board, first, sort):
        asked.append((board, first, sort))
        return load("posts_AAPL")
    monkeypatch.setattr(fetch, "fetch_posts", posts)
    api._posts("AAPL", "TIME_DESC", 2)
    assert asked == [("finmb_24937", 100, "TIME_DESC")]
    monkeypatch.setattr(api, "_symbol_ids", lambda symbol: {"quartr_id": None, "board_id": None})
    with pytest.raises(fetch.YahooFinanceNotFound, match="transcript .* not found"):
        api._transcript("SPY-Q4-2026-earnings_call-1")
    with pytest.raises(fetch.YahooFinanceNotFound, match="no community board"):
        api._posts("SPY", "TIME_DESC", 1)
