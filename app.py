import os
from urllib.parse import quote_plus
import feedparser
from flask import Flask, render_template, request, jsonify
from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

app = Flask(__name__)
analyzer = SentimentIntensityAnalyzer()


def fetch_news(query: str, max_items: int = 6):
    url = (
        "https://news.google.com/rss/search"
        f"?q={quote_plus(query)}&hl=en-IN&gl=IN&ceid=IN:en"
    )
    feed = feedparser.parse(url)
    items = []
    for entry in feed.entries[:max_items]:
        title = entry.get("title", "")
        score = round(analyzer.polarity_scores(title)["compound"] * 10, 1)
        if score >= 1.5:
            signal = "Bullish"
        elif score <= -1.5:
            signal = "Bearish"
        else:
            signal = "Neutral"

        src = entry.get("source")
        source_title = (
            src.get("title", "Market News") if isinstance(src, dict) else "Market News"
        )
        items.append({
            "title": title,
            "link": entry.get("link", ""),
            "published": entry.get("published", ""),
            "source": source_title,
            "score": score,
            "signal": signal,
        })
    return items


def build_strategy(avg_score: float, cmp_price: float = 1000.0):
    if avg_score >= 3.0:
        return {
            "signal": "Bullish",
            "horizon": "Long Term",
            "hold_period": "6 - 12 Months",
            "stop_loss": round(cmp_price * 0.92, 2),
            "target_1": round(cmp_price * 1.15, 2),
            "target_2": round(cmp_price * 1.28, 2),
        }
    elif avg_score >= 1.0:
        return {
            "signal": "Bullish",
            "horizon": "Short Term",
            "hold_period": "2 - 6 Weeks",
            "stop_loss": round(cmp_price * 0.95, 2),
            "target_1": round(cmp_price * 1.08, 2),
            "target_2": round(cmp_price * 1.14, 2),
        }
    elif avg_score <= -1.5:
        return {
            "signal": "Bearish",
            "horizon": "Short Term",
            "hold_period": "Avoid / 1 - 2 Weeks Watch",
            "stop_loss": round(cmp_price * 1.04, 2),
            "target_1": round(cmp_price * 0.93, 2),
            "target_2": round(cmp_price * 0.88, 2),
        }
    else:
        return {
            "signal": "Neutral",
            "horizon": "Short Term",
            "hold_period": "2 - 4 Weeks (Range Watch)",
            "stop_loss": round(cmp_price * 0.96, 2),
            "target_1": round(cmp_price * 1.05, 2),
            "target_2": round(cmp_price * 1.09, 2),
        }


@app.route("/")
def home():
    return render_template("index.html")


@app.route("/api/analyze", methods=["GET"])
def analyze_asset():
    query = request.args.get("q", "Tata Motors NSE").strip() or "Tata Motors NSE"
    try:
        cmp_val = float(request.args.get("cmp", 1000))
        if cmp_val <= 0:
            cmp_val = 1000.0
    except ValueError:
        cmp_val = 1000.0

    news = fetch_news(query)
    avg_score = round(sum(n["score"] for n in news) / len(news), 1) if news else 0.0
    strategy = build_strategy(avg_score, cmp_val)

    return jsonify({
        "asset": query,
        "avg_score": avg_score,
        "strategy": strategy,
        "news": news,
    })


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
