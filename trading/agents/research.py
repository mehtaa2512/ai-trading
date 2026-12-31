"""Select recent company headlines from the market feed."""
from datetime import datetime

from trading.market_data import alpaca as feed


class ResearchAgent:
    @staticmethod
    def collect(at, symbols):
        headlines = {}
        articles = feed.news(at, symbols)
        if not isinstance(articles, list):
            raise ValueError("Invalid news response")
        for article in articles:
            published = datetime.fromisoformat(article["created_at"])
            if not 0 <= (at - published).total_seconds() <= 86400:
                continue
            for symbol in article["symbols"]:
                if symbol in symbols and len(headlines.get(symbol, [])) < 2:
                    headlines.setdefault(symbol, []).append({
                        "time": published.isoformat(), "source": article.get("source", "")[:60],
                        "headline": article["headline"][:180]})
        return headlines
