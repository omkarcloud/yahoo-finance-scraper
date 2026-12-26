# 🚀 Yahoo Finance Scraper

Yahoo Finance Scraper is a **free and open-source** scraper that gets you **unlimited** detailed Yahoo Finance data for free.

## ✨ What Can I Get?

- 📈 **Live quotes for 264,000+ stocks in 50 countries** — plus 159,000+ mutual funds, 6,000+ ETFs, 7,800+ cryptos, indexes, currencies & futures: price, volume, market cap, P/E & dividend
- 📊 **Price history back to 1980 and the full fundamentals** — 1-minute to monthly bars, income statements, balance sheets, cash flows, analyst targets, holders, options chains & SEC filings
- 📰 **Up to 200 news stories per ticker, plus earnings call transcripts** — full articles, publishers, every speaker and paragraph of a call, and community posts
- 🔎 **21 ready-made screeners, 11 sectors & 145 industries** — your own scans by market cap, P/E, yield & volume, plus earnings, IPO, split & economic calendars

## 📈 Example: A Full Yahoo Finance Stock

```json
{
  "symbol": "AAPL",
  "name": "Apple Inc.",
  "type": "EQUITY",
  "link": "https://finance.yahoo.com/quote/AAPL/",
  "sector": "Technology",
  "industry": "Consumer Electronics",
  "employees": 167000,
  "website": "https://www.apple.com",
  "phone": "(408) 996-1010",
  "address": { "line1": "One Apple Park Way", "city": "Cupertino", "state": "CA", "zip": "95014", "country": "United States" },
  "officers": [
    { "name": "Mr. Timothy Donald Cook", "title": "Executive Chairman of the Board", "total_pay": 16759518 },
    { "name": "Mr. John Ternus", "title": "CEO & Director" }
  ],
  "regular_market": { "price": 345.87, "change": -0.980011, "change_percent": -0.282546, "volume": 34402411 },
  "summary": { "market_cap": 5026245771264, "trailing_pe": 38.51559, "forward_pe": 32.713406, "dividend_yield": 0.0031, "beta": 1.071, "fifty_two_week_low": 243.42, "fifty_two_week_high": 360.83 },
  "key_statistics": { "trailing_eps": 8.98, "forward_eps": 10.57273, "profit_margins": 0.27604, "held_percent_institutions": 66.5 },
  "financial_data": { "target_mean_price": 347.35843, "recommendation_key": "buy", "number_of_analyst_opinions": 38, "total_revenue": 478833999872, "free_cashflow": 105658376192 },
  "calendar": { "earnings": { "earnings_date": ["2027-01-28"], "earnings_average": 2.91057 } }
}
```

*Trimmed for readability.*

## 🚀 Unlimited Free Yahoo Finance Data — Get It in 60 Seconds

1️⃣ Clone and install:
```bash
git clone https://github.com/omkarcloud/yahoo-finance-scraper
cd yahoo-finance-scraper
python -m pip install -r requirements.txt
```

2️⃣ Start the API:
```bash
python run.py
```

No proxy needed: Yahoo Finance answers your own connection.

3️⃣ Get your first data:
```bash
curl "http://localhost:8000/symbols/details?symbol=AAPL"
```

```json
{
  "symbol": "AAPL",
  "name": "Apple Inc.",
  "type": "EQUITY",
  "link": "https://finance.yahoo.com/quote/AAPL/",
  "currency": "USD",
  "exchange": { "code": "NMS", "name": "NasdaqGS", "timezone": "America/New_York" },
  "sector": "Technology",
  "industry": "Consumer Electronics",
  "employees": 167000,
  "website": "https://www.apple.com",
  "phone": "(408) 996-1010",
  "regular_market": { "price": 345.87, "change": -0.980011, "change_percent": -0.282546, "open": 349.68, "day_high": 350.9199, "day_low": 344.27, "volume": 34402411 },
  "summary": { "market_cap": 5026245771264, "trailing_pe": 38.51559, "dividend_yield": 0.0031, "fifty_two_week_high": 360.83 },
  "financial_data": { "target_mean_price": 347.35843, "recommendation_key": "buy", "number_of_analyst_opinions": 38 }
}
```

All 30 endpoints are now live at `http://localhost:8000`.

## 📚 Endpoints

30 endpoints cover everything you need.

| Endpoint | Path | Returns |
|---|---|---|
| Symbol Details | `/symbols/details` | The whole stock, ETF, fund or crypto record in one call (website contacts: hosted API only) |
| Symbol Suggestions / Search Symbols | `/symbols/suggestions`, `/symbols/search` | Any ticker by name, symbol or ISIN, with live prices |
| Symbol Quotes | `/symbols/quote` | Live quotes for up to 500 symbols in one call |
| Price History | `/symbols/history` | 1-minute to monthly bars, dividends and splits back to 1980 |
| Financial Statements | `/symbols/financials` | Income statements, balance sheets and cash flows, every line item |
| Analyst Ratings | `/symbols/analysis` | Price targets, estimates, earnings surprises and every rating change |
| Holders / Fund Holdings | `/symbols/holders`, `/symbols/holdings` | Who owns a stock, and what an ETF or fund holds |
| Options Chain | `/symbols/options` | Calls and puts with bid, ask, volume and implied volatility |
| SEC Filings | `/symbols/sec-filings` | Every filing with its exhibits and links |
| Insights / Similar Symbols | `/symbols/insights`, `/symbols/similar` | Technical outlooks, valuation, and the symbols people also watch |
| Symbol News | `/symbols/news` | Up to 200 stories about any ticker, 20 per page |
| Earnings Call Transcripts / Transcript Details | `/symbols/transcripts`, `/transcripts/details` | Full earnings calls with every speaker and paragraph |
| Community Posts | `/posts/list` | What investors post about a ticker, with replies and upvotes |
| Ready-Made Screeners / Custom Screener | `/screener/list`, `/screener/scan` | 21 ready-made screeners, or your own by sector, P/E and yield |
| Trending Symbols / Market Overview | `/markets/trending`, `/markets/list` | Trending tickers, plus live indexes, futures, currencies and bond yields |
| Sectors / Sector Details / Industry Details | `/sectors/list`, `/sectors/details`, `/industries/details` | 11 sectors and 145 industries with returns and top companies |
| Earnings / Stock Splits / IPO / Economic Calendar | `/calendar/earnings`, `/calendar/splits`, `/calendar/ipo`, `/calendar/economic` | Earnings reports, splits, IPOs and economic releases by date |
| Market News / Article Details | `/news/list`, `/news/details` | Yahoo Finance's market news, and any article in full |


## 🔍 Exploring Parameters

The same API is hosted on Omkar Cloud, and its playground is the easiest place to try parameters and see raw responses. Once a request looks right, run it locally for **unlimited free** data.

1. [Try the endpoints in the playground](https://www.omkar.cloud/tools/yahoo-finance-scraper/playground?utm_source=github&utm_medium=readme&utm_campaign=yahoo-finance-scraper&utm_content=exploring-parameters). Every parameter is pre-filled, so you see real data in one click. No sign-up needed.
2. [Sign up free](https://www.omkar.cloud/auth/sign-up?redirect=/tools/yahoo-finance-scraper/playground&utm_source=github&utm_medium=readme&utm_campaign=yahoo-finance-scraper&utm_content=exploring-parameters-sign-up) for 1,000 calls every month, no credit card.
3. Open the **Code** tab, copy the code, replace `https://yahoo-finance-scraper.omkar.cloud` with `http://localhost:8000` and drop the `API-Key` header. It now runs against your local API.

```python
import requests

# copied from the playground, host swapped for the local API
response = requests.get(
    "http://localhost:8000/symbols/details",
    params={"symbol": "AAPL"},
)
print(response.json())
```

## 💬 Have Questions? We Have Answers.

You're a developer — we know how hard completing a project can be. So we offer full support: just message us and we'll reply ✅ with a solution within 1 working day.

[![Message Us on WhatsApp about Yahoo Finance Scraper](https://raw.githubusercontent.com/omkarcloud/assets/master/images/whatsapp-us.png)](https://www.omkar.cloud/l/yahoo-finance-scraper-github-whatsapp)

[![Ask Us by Email about Yahoo Finance Scraper](https://raw.githubusercontent.com/omkarcloud/assets/master/images/ask-on-email.png)](mailto:happy.to.help@omkar.cloud?subject=Help%20with%20Yahoo%20Finance%20Scraper%20API&body=I%20need%20help%20using%20the%20Yahoo%20Finance%20Scraper%20API.)

## ⚡ Popular Scrapers by Omkar Cloud

- [**Google Maps Scraper (3,100+ GitHub Stars)**](https://github.com/omkarcloud/google-maps-scraper) — type "dentists in New York", get every business as a ready-to-call lead list: phones, emails, websites & reviews. Up to 100K free leads/month.
- [**G2 Scraper**](https://www.omkar.cloud/tools/g2-scraper) — G2 product details, ratings & AI-found contacts
- [**Website Email Contact Scraper**](https://www.omkar.cloud/tools/website-email-contact-scraper) — emails, phones & socials from any website
- [**AliExpress Scraper**](https://www.omkar.cloud/tools/aliexpress-scraper-api) — live product details, SKU variants, stock & shipping
- [**Booking Scraper**](https://www.omkar.cloud/tools/booking-scraper) — Booking.com hotels: prices, ratings, rooms & amenities
- [**Etsy Scraper**](https://www.omkar.cloud/tools/etsy-scraper) — Etsy products: prices, discounts, shops & variations

## ⭐ Love It? [Star It ⭐!](https://github.com/omkarcloud/yahoo-finance-scraper)

Star the repo ⭐ and become my star hero!

It's just 1 click, but it means the world to me.

[![Star us on GitHub](https://raw.githubusercontent.com/omkarcloud/google-maps-scraper/master/screenshots/star-us.png)](https://github.com/omkarcloud/yahoo-finance-scraper)
