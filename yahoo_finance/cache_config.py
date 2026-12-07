"""Cache TTL per /yahoo-finance/* endpoint (cache.py, keyed on the validated
params). Prices move by the second, so the endpoints that carry a live price
cache only long enough to absorb a client polling the same symbol; filings,
statements, transcripts and articles change rarely and cache for hours.
The six endpoints that slice one symbol record (details, analysis, holders,
holdings, sec-filings, transcripts) share ONE cached record, so a client
calling all six on a symbol pays one upstream fetch.
"""
from datetime import timedelta

# Live quotes: one minute absorbs a polling client; the site itself delays most exchanges 15 minutes.
QUOTE_CACHE = timedelta(minutes=1)
# One row per symbol: the whole record the six symbol endpoints slice. It carries the live price.
SUMMARY_CACHE = timedelta(minutes=5)
# The analysts' ratings behind symbols/analysis move when an analyst publishes.
RATINGS_CACHE = timedelta(hours=1)
# Price bars: the last bar moves during the session.
HISTORY_CACHE = timedelta(minutes=5)
# Option chains reprice all session.
OPTIONS_CACHE = timedelta(minutes=5)
# Statements change once a quarter.
FINANCIALS_CACHE = timedelta(hours=24)
# Technical outlook and valuation are recomputed daily.
INSIGHTS_CACHE = timedelta(hours=1)
# Similar symbols carry live quotes.
SIMILAR_CACHE = timedelta(minutes=5)
# Symbol search and suggestions: listings change slowly, the rows carry a price.
SEARCH_CACHE = timedelta(minutes=10)
# Screeners and trending lists reorder during the session.
SCREENER_CACHE = timedelta(minutes=5)
TRENDING_CACHE = timedelta(minutes=5)
MARKETS_CACHE = timedelta(minutes=1)
# Sector and industry pages: returns move with the market, the lists slowly.
SECTORS_CACHE = timedelta(minutes=15)
# Calendars gain rows a few times a day.
CALENDAR_CACHE = timedelta(hours=1)
# News lists turn over in minutes; an article's text is final.
NEWS_CACHE = timedelta(minutes=5)
ARTICLE_CACHE = timedelta(hours=24)
# A transcript's text is final once published.
TRANSCRIPT_CACHE = timedelta(days=7)
# Community posts arrive by the minute.
POSTS_CACHE = timedelta(minutes=5)
# A symbol's ids of its community board and of its earnings calls do not change.
IDS_CACHE = timedelta(days=7)
