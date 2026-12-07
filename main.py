"""Use the scraper straight from Python, no server needed.

    python main.py

Each call validates its params with the same schema the API uses (so the
defaults apply) and returns the same JSON the API does, except that a list
keeps its `pagination` block instead of next / previous links. The results
are written to output/*.json.
"""
import json
import os

from yahoo_finance import api, schemas
from schema_fields import load_query

os.makedirs("output", exist_ok=True)


def run(schema_cls, impl, **params):
    data, error = load_query(schema_cls, {k: str(v) for k, v in params.items()})
    if error:
        raise ValueError(error)
    return impl(**data)


def save(name, data):
    path = os.path.join("output", name)
    with open(path, "w") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print(f"saved {path}")


if __name__ == "__main__":
    # Apple's full record: price, market cap, P/E, profile, officers, key statistics and financial data
    save("symbols_details.json", run(schemas.SymbolSchema, api.symbol_details, symbol='AAPL'))

    # what Yahoo Finance's search box suggests for apple: matching symbols and news
    save("symbols_suggestions.json", run(schemas.SuggestionsSchema, api.symbols_suggestions, query='apple'))

    # every symbol matching apple: stocks, ETFs, funds, indexes, futures and crypto, 25 a page
    save("symbols_search.json", run(schemas.SearchSchema, api.symbols_search, query='apple'))
