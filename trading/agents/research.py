"""Select recent company headlines from the market feed."""
from datetime import datetime

from trading.market_data import alpaca as feed


class ResearchAgent:
    @staticmethod
    def collect(at):
        headlines = {}
        articles = feed.news(at)
        if not isinstance(articles, list):
            raise ValueError("Invalid news response")
        for article in articles:
            published = datetime.fromisoformat(article["created_at"])
            if not 0 <= (at - published).total_seconds() <= 86400:
                continue
            for symbol in article["symbols"]:
                if symbol in feed.SYMBOLS and len(headlines.get(symbol, [])) < 2:
                    headlines.setdefault(symbol, []).append({
                        "time": published.isoformat(), "source": article.get("source", "")[:60],
                        "headline": article["headline"][:180]})
        return headlines
