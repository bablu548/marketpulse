import os
import time
from urllib.parse import quote_plus
import feedparser
import pandas as pd
import yfinance as yf
from flask import Flask, render_template, request, jsonify
from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

app = Flask(__name__)
analyzer = SentimentIntensityAnalyzer()
CACHE = {}
CACHE_TTL = 900  # 15 minutes

ALIAS = {
    "tata motors": "TATAMOTORS.NS", "wipro": "WIPRO.NS", "infosys": "INFY.NS",
    "hdfc bank": "HDFCBANK.NS", "reliance": "RELIANCE.NS", "tcs": "TCS.NS",
    "sbi": "SBIN.NS", "icici bank": "ICICIBANK.NS", "itc": "ITC.NS",
    "lt": "LT.NS", "larsen": "LT.NS", "bharti airtel": "BHARTIARTL.NS",
    "airtel": "BHARTIARTL.NS", "sun pharma": "SUNPHARMA.NS", "bajaj finance": "BAJFINANCE.NS",
    "maruti": "MARUTI.NS", "hcl tech": "HCLTECH.NS", "axis bank": "AXISBANK.NS",
    "titan": "TITAN.NS", "ntpc": "NTPC.NS", "nifty 50": "^NSEI",
    "bitcoin": "BTC-USD", "btc": "BTC-USD", "ethereum": "ETH-USD", "eth": "ETH-USD",
}

SCAN_LIST = [
    ("RELIANCE.NS", "Reliance"), ("TCS.NS", "TCS"), ("HDFCBANK.NS", "HDFC Bank"),
    ("INFY.NS", "Infosys"), ("ICICIBANK.NS", "ICICI Bank"), ("SBIN.NS", "SBI"),
    ("WIPRO.NS", "Wipro"), ("ITC.NS", "ITC"), ("LT.NS", "L&T"),
    ("BHARTIARTL.NS", "Airtel"), ("SUNPHARMA.NS", "Sun Pharma"), ("HCLTECH.NS", "HCL Tech"),
    ("AXISBANK.NS", "Axis Bank"), ("MARUTI.NS", "Maruti"), ("NTPC.NS", "NTPC"),
]


def resolve_ticker(q: str) -> str:
    clean = q.lower().replace(" nse", "").replace(" usdt", "").strip()
    if clean in ALIAS:
        return ALIAS[clean]
    if "." in q or "-" in q or q.startswith("^"):
        return q.upper()
    return clean.replace(" ", "").upper() + ".NS"


def fetch_news(query: str, max_items: int = 5):
    url = f"https://news.google.com/rss/search?q={quote_plus(query + ' stock news')}&hl=en-IN&gl=IN&ceid=IN:en"
    feed = feedparser.parse(url)
    items = []
    for e in feed.entries[:max_items]:
        title = e.get("title", "")
        sc = round(analyzer.polarity_scores(title)["compound"] * 10, 1)
        sig = "Bullish" if sc >= 1.5 else ("Bearish" if sc <= -1.5 else "Neutral")
        src = e.get("source")
        items.append({
            "title": title, "link": e.get("link", ""),
            "published": e.get("published", ""),
            "source": src.get("title", "Market News") if isinstance(src, dict) else "Market News",
            "score": sc, "signal": sig,
        })
    return items


def analyze_stock(query: str, fallback_cmp: float = 1000.0, include_news: bool = True):
    ticker = resolve_ticker(query)
    ckey = f"{ticker}:{int(include_news)}"
    now = time.time()
    if ckey in CACHE and (now - CACHE[ckey][0]) < CACHE_TTL:
        return CACHE[ckey][1]

    # 1. Technicals via yfinance
    tech = {"cmp": fallback_cmp, "ema20": None, "ema50": None, "ema200": None, "rsi": None, "atr": None, "vol_ratio": None, "score": 0}
    try:
        df = yf.download(ticker, period="1y", interval="1d", progress=False, auto_adjust=True)
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        if not df.empty and len(df) >= 20:
            c, h, l, v = df["Close"].dropna(), df["High"].dropna(), df["Low"].dropna(), df["Volume"].dropna()
            cmp_val = float(c.iloc[-1])
            ema20 = float(c.ewm(span=20, adjust=False).mean().iloc[-1])
            ema50 = float(c.ewm(span=50, adjust=False).mean().iloc[-1])
            ema200 = float(c.ewm(span=200, adjust=False).mean().iloc[-1]) if len(c) >= 120 else ema50

            delta = c.diff()
            gain = delta.clip(lower=0).rolling(14).mean()
            loss = (-delta.clip(upper=0)).rolling(14).mean()
            rs = gain / loss.replace(0, pd.NA)
            rsi_s = 100 - (100 / (1 + rs))
            rsi = float(rsi_s.iloc[-1]) if pd.notna(rsi_s.iloc[-1]) else 50.0

            tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
            atr = float(tr.rolling(14).mean().iloc[-1]) if pd.notna(tr.rolling(14).mean().iloc[-1]) else cmp_val * 0.025
            vol_avg = float(v.tail(20).mean()) if len(v) >= 20 else 0
            vol_ratio = round(float(v.iloc[-1]) / vol_avg, 2) if vol_avg > 0 else 1.0

            t_score = 0
            if cmp_val > ema200: t_score += 12
            if cmp_val > ema50: t_score += 8
            if cmp_val > ema20: t_score += 6
            if 50 <= rsi <= 70: t_score += 8
            elif 40 <= rsi < 50: t_score += 4
            if vol_ratio >= 1.2: t_score += 6

            tech = {
                "cmp": round(cmp_val, 2), "ema20": round(ema20, 2), "ema50": round(ema50, 2),
                "ema200": round(ema200, 2), "rsi": round(rsi, 1), "atr": round(atr, 2),
                "vol_ratio": vol_ratio, "score": t_score,
            }
    except Exception:
        pass

    # 2. Fundamentals via yfinance
    fund = {"pe": None, "roe": None, "de": None, "rev_growth": None, "earn_growth": None, "score": 0}
    if not ticker.startswith("^") and "-USD" not in ticker:
        try:
            info = yf.Ticker(ticker).info or {}
            pe = info.get("trailingPE")
            roe = info.get("returnOnEquity")
            de = info.get("debtToEquity")
            rev_g = info.get("revenueGrowth")
            earn_g = info.get("earningsGrowth")

            roe_pct = round(roe * 100, 1) if isinstance(roe, (int, float)) else None
            de_ratio = round(de / 100, 2) if isinstance(de, (int, float)) else None
            rev_pct = round(rev_g * 100, 1) if isinstance(rev_g, (int, float)) else None
            earn_pct = round(earn_g * 100, 1) if isinstance(earn_g, (int, float)) else None

            f_score = 0
            if roe_pct is not None: f_score += 12 if roe_pct >= 15 else (6 if roe_pct >= 10 else 0)
            if de_ratio is not None: f_score += 10 if de_ratio <= 1.0 else (5 if de_ratio <= 1.5 else 0)
            if isinstance(pe, (int, float)) and pe > 0: f_score += 8 if 5 <= pe <= 35 else (4 if pe <= 55 else 0)
            if rev_pct is not None and rev_pct >= 8: f_score += 5
            if earn_pct is not None and earn_pct >= 10: f_score += 5

            fund = {
                "pe": round(pe, 1) if isinstance(pe, (int, float)) else None,
                "roe": roe_pct, "de": de_ratio, "rev_growth": rev_pct, "earn_growth": earn_pct,
                "score": f_score,
            }
        except Exception:
            pass

    # 3. News Sentiment
    news = fetch_news(query) if include_news else []
    avg_news = round(sum(n["score"] for n in news) / len(news), 1) if news else 0.0
    news_pts = round((avg_news + 10.0), 1)  # 0 to 20

    # Combine Score (0 to 100)
    is_equity = not ticker.startswith("^") and "-USD" not in ticker
    total = round(tech["score"] + fund["score"] + news_pts, 1) if is_equity else round(tech["score"] * 2 + news_pts, 1)
    cmp_val = tech["cmp"]
    atr = tech["atr"] or (cmp_val * 0.025)
    above_200 = tech["ema200"] is not None and cmp_val > tech["ema200"]

    if is_equity and fund["score"] >= 24 and above_200 and total >= 60:
        sig, hor, hold = "Bullish", "Long Term", "6 - 18 Months"
        sl = round(max(cmp_val - 2.5 * atr, cmp_val * 0.88), 2)
        risk = max(cmp_val - sl, cmp_val * 0.05)
        t1, t2 = round(cmp_val + 2.2 * risk, 2), round(cmp_val + 3.5 * risk, 2)
    elif tech["score"] >= 22 and total >= 52:
        sig, hor, hold = "Bullish", "Short Term", "2 - 6 Weeks (Swing)"
        sl = round(cmp_val - 1.5 * atr, 2)
        risk = max(cmp_val - sl, cmp_val * 0.02)
        t1, t2 = round(cmp_val + 2.0 * risk, 2), round(cmp_val + 3.0 * risk, 2)
    elif (tech["ema200"] is not None and not above_200 and tech["score"] <= 14) or total < 40:
        sig, hor, hold = "Bearish", "Short Term", "Avoid / Weak Trend"
        sl = round(cmp_val + 1.5 * atr, 2)
        risk = max(sl - cmp_val, cmp_val * 0.02)
        t1, t2 = round(cmp_val - 2.0 * risk, 2), round(cmp_val - 3.0 * risk, 2)
    else:
        sig, hor, hold = "Neutral", "Short Term", "Wait for Breakout (1 - 4 Weeks)"
        sl = round(cmp_val - 1.5 * atr, 2)
        risk = max(cmp_val - sl, cmp_val * 0.02)
        t1, t2 = round(cmp_val + 1.8 * risk, 2), round(cmp_val + 2.6 * risk, 2)

    # Map total (0..100) to -10..+10 for dashboard gauges
    mapped_score = round((total - 50) / 5, 1)
    result = {
        "asset": query, "ticker": ticker, "cmp": cmp_val,
        "avg_score": mapped_score, "total_score": total,
        "technical": tech, "fundamental": fund,
        "strategy": {"signal": sig, "horizon": hor, "hold_period": hold, "stop_loss": sl, "target_1": t1, "target_2": t2},
        "news": news,
    }
    CACHE[ckey] = (now, result)
    return result


@app.route("/")
def home():
    return render_template("index.html")


@app.route("/api/analyze", methods=["GET"])
def api_analyze():
    q = request.args.get("q", "Tata Motors NSE").strip() or "Tata Motors NSE"
    try:
        fb = float(request.args.get("cmp", 1000))
    except ValueError:
        fb = 1000.0
    return jsonify(analyze_stock(q, fb, include_news=True))


@app.route("/api/screener", methods=["GET"])
def api_screener():
    picks = []
    for sym, label in SCAN_LIST:
        res = analyze_stock(sym, include_news=False)
        picks.append({
            "name": label, "ticker": sym, "cmp": res["cmp"],
            "total_score": res["total_score"],
            "tech_score": res["technical"]["score"],
            "fund_score": res["fundamental"]["score"],
            "rsi": res["technical"]["rsi"],
            "pe": res["fundamental"]["pe"], "roe": res["fundamental"]["roe"],
            "strategy": res["strategy"],
        })
    picks.sort(key=lambda x: x["total_score"], reverse=True)
    return jsonify({
        "long_term": [p for p in picks if p["strategy"]["horizon"] == "Long Term"][:5],
        "short_term": [p for p in picks if p["strategy"]["horizon"] == "Short Term" and p["strategy"]["signal"] == "Bullish"][:5],
        "all_ranked": picks,
    })


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
