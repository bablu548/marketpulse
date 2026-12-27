import os
import time
from urllib.parse import quote_plus

import feedparser
import pandas as pd
import yfinance as yf
from flask import Flask, jsonify, render_template, request
from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

app = Flask(__name__)
analyzer = SentimentIntensityAnalyzer()
CACHE = {}
CACHE_TTL = 900  # 15 minutes

ALIAS = {
    "tata motors": "TATAMOTORS.NS",
    "wipro": "WIPRO.NS",
    "infosys": "INFY.NS",
    "hdfc bank": "HDFCBANK.NS",
    "reliance": "RELIANCE.NS",
    "tcs": "TCS.NS",
    "sbi": "SBIN.NS",
    "icici bank": "ICICIBANK.NS",
    "itc": "ITC.NS",
    "lt": "LT.NS",
    "larsen": "LT.NS",
    "bharti airtel": "BHARTIARTL.NS",
    "airtel": "BHARTIARTL.NS",
    "sun pharma": "SUNPHARMA.NS",
    "bajaj finance": "BAJFINANCE.NS",
    "maruti": "MARUTI.NS",
    "hcl tech": "HCLTECH.NS",
    "axis bank": "AXISBANK.NS",
    "titan": "TITAN.NS",
    "ntpc": "NTPC.NS",
    "nifty 50": "^NSEI",
    "bitcoin": "BTC-USD",
    "btc": "BTC-USD",
    "ethereum": "ETH-USD",
    "eth": "ETH-USD",
}

SCAN_LIST = [
    ("RELIANCE.NS", "Reliance"),
    ("TCS.NS", "TCS"),
    ("HDFCBANK.NS", "HDFC Bank"),
    ("INFY.NS", "Infosys"),
    ("ICICIBANK.NS", "ICICI Bank"),
    ("SBIN.NS", "SBI"),
    ("WIPRO.NS", "Wipro"),
    ("ITC.NS", "ITC"),
    ("LT.NS", "L&T"),
    ("BHARTIARTL.NS", "Airtel"),
    ("SUNPHARMA.NS", "Sun Pharma"),
    ("HCLTECH.NS", "HCL Tech"),
    ("AXISBANK.NS", "Axis Bank"),
    ("MARUTI.NS", "Maruti"),
    ("NTPC.NS", "NTPC"),
]


def _is_num(val) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool)


def resolve_ticker(q: str) -> str:
    raw = q.strip()
    clean = raw.lower().replace(" nse", "").replace(" usdt", "").strip()
    if clean in ALIAS:
        return ALIAS[clean]
    if "." in raw or "-" in raw or raw.startswith("^"):
        return raw.upper()
    return clean.replace(" ", "").upper() + ".NS"


def fetch_news(query: str, max_items: int = 5, append_suffix: bool = True):
    search_q = f"{query} stock news" if append_suffix else query
    url = (
        "https://news.google.com/rss/search"
        f"?q={quote_plus(search_q)}&hl=en-IN&gl=IN&ceid=IN:en"
    )
    feed = feedparser.parse(url)
    items = []
    for entry in feed.entries[:max_items]:
        title = entry.get("title", "")
        sc = round(analyzer.polarity_scores(title)["compound"] * 10, 1)
        sig = "Bullish" if sc >= 1.5 else ("Bearish" if sc <= -1.5 else "Neutral")
        src = entry.get("source")
        source_title = (
            src.get("title", "Market News") if isinstance(src, dict) else "Market News"
        )
        items.append({
            "title": title,
            "link": entry.get("link", ""),
            "published": entry.get("published", ""),
            "source": source_title,
            "score": sc,
            "signal": sig,
        })
    return items


def analyze_stock(query: str, fallback_cmp: float = 1000.0, include_news: bool = True):
    ticker = resolve_ticker(query)
    ckey = f"{ticker}:{int(include_news)}"
    now = time.time()
    if ckey in CACHE and (now - CACHE[ckey][0]) < CACHE_TTL:
        return CACHE[ckey][1]

    # 1. Technicals (0-40 points)
    tech = {
        "cmp": fallback_cmp, "ema20": None, "ema50": None, "ema200": None,
        "rsi": None, "atr": None, "vol_ratio": None, "score": 0,
    }
    try:
        df = yf.download(
            ticker, period="1y", interval="1d",
            progress=False, auto_adjust=True, threads=False,
        )
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        if not df.empty and all(col in df.columns for col in ("High", "Low", "Close", "Volume")):
            sub = df[["High", "Low", "Close", "Volume"]].dropna()
            if len(sub) >= 20:
                c, h, l, v = sub["Close"], sub["High"], sub["Low"], sub["Volume"]
                cmp_val = float(c.iloc[-1])
                ema20 = float(c.ewm(span=20, adjust=False).mean().iloc[-1])
                ema50 = float(c.ewm(span=50, adjust=False).mean().iloc[-1])
                ema200 = float(c.ewm(span=200, adjust=False).mean().iloc[-1]) if len(c) >= 120 else ema50

                delta = c.diff()
                avg_gain = delta.clip(lower=0).rolling(14).mean().iloc[-1]
                avg_loss = (-delta.clip(upper=0)).rolling(14).mean().iloc[-1]
                if pd.isna(avg_gain) or pd.isna(avg_loss):
                    rsi = 50.0
                elif avg_loss == 0:
                    rsi = 100.0 if avg_gain > 0 else 50.0
                else:
                    rsi = 100.0 - (100.0 / (1.0 + (float(avg_gain) / float(avg_loss))))

                prev_c = c.shift(1)
                tr = pd.concat([h - l, (h - prev_c).abs(), (l - prev_c).abs()], axis=1).max(axis=1)
                atr_val = tr.rolling(14).mean().iloc[-1]
                atr = float(atr_val) if pd.notna(atr_val) and float(atr_val) > 0 else cmp_val * 0.025

                if len(v) >= 21:
                    vol_avg = float(v.iloc[-21:-1].mean())
                elif len(v) >= 2:
                    vol_avg = float(v.iloc[:-1].mean())
                else:
                    vol_avg = 0.0
                vol_ratio = round(float(v.iloc[-1]) / vol_avg, 2) if vol_avg > 0 else 1.0

                t_score = 0
                if cmp_val > ema200:
                    t_score += 12
                if cmp_val > ema50:
                    t_score += 8
                if cmp_val > ema20:
                    t_score += 6
                if 50 <= rsi <= 70:
                    t_score += 8
                elif 40 <= rsi < 50:
                    t_score += 4
                if vol_ratio >= 1.2:
                    t_score += 6

                tech = {
                    "cmp": round(cmp_val, 2), "ema20": round(ema20, 2),
                    "ema50": round(ema50, 2), "ema200": round(ema200, 2),
                    "rsi": round(rsi, 1), "atr": round(atr, 2),
                    "vol_ratio": vol_ratio, "score": t_score,
                }
    except Exception:
        pass

    # 2. Fundamentals (0-40 points, equities only)
    is_equity = not ticker.startswith("^") and "-USD" not in ticker
    fund = {"pe": None, "roe": None, "de": None, "rev_growth": None, "earn_growth": None, "score": 0}
    if is_equity:
        try:
            info = yf.Ticker(ticker).info or {}
            pe = info.get("trailingPE")
            roe = info.get("returnOnEquity")
            de = info.get("debtToEquity")
            rev_g = info.get("revenueGrowth")
            earn_g = info.get("earningsGrowth")

            roe_pct = round(roe * 100, 1) if _is_num(roe) else None
            de_ratio = round(de / 100, 2) if _is_num(de) else None
            rev_pct = round(rev_g * 100, 1) if _is_num(rev_g) else None
            earn_pct = round(earn_g * 100, 1) if _is_num(earn_g) else None

            f_score = 0
            if roe_pct is not None:
                f_score += 12 if roe_pct >= 15 else (6 if roe_pct >= 10 else 0)
            if de_ratio is not None:
                f_score += 10 if de_ratio <= 1.0 else (5 if de_ratio <= 1.5 else 0)
            if _is_num(pe) and pe > 0:
                f_score += 8 if 5 <= pe <= 35 else (4 if pe <= 55 else 0)
            if rev_pct is not None and rev_pct >= 8:
                f_score += 5
            if earn_pct is not None and earn_pct >= 10:
                f_score += 5

            fund = {
                "pe": round(pe, 1) if _is_num(pe) else None,
                "roe": roe_pct, "de": de_ratio,
                "rev_growth": rev_pct, "earn_growth": earn_pct,
                "score": f_score,
            }
        except Exception:
            pass

    # 3. News Sentiment (0-20 points)
    news = fetch_news(query) if include_news else []
    avg_news = round(sum(n["score"] for n in news) / len(news), 1) if news else 0.0
    news_pts = round(avg_news + 10.0, 1)

    total = (
        round(tech["score"] + fund["score"] + news_pts, 1)
        if is_equity
        else round(tech["score"] * 2 + news_pts, 1)
    )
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

    result = {
        "asset": query,
        "ticker": ticker,
        "cmp": cmp_val,
        "avg_score": round((total - 50) / 5, 1),
        "total_score": total,
        "technical": tech,
        "fundamental": fund,
        "strategy": {
            "signal": sig, "horizon": hor, "hold_period": hold,
            "stop_loss": sl, "target_1": t1, "target_2": t2,
        },
        "news": news,
    }
    if tech["ema20"] is not None or (include_news and news):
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
        if not (0 < fb < float("inf")):
            fb = 1000.0
    except (TypeError, ValueError):
        fb = 1000.0
    return jsonify(analyze_stock(q, fb, include_news=True))


@app.route("/api/screener", methods=["GET"])
def api_screener():
    ckey = "screener_v2"
    now = time.time()
    if ckey in CACHE and (now - CACHE[ckey][0]) < CACHE_TTL:
        return jsonify(CACHE[ckey][1])

    picks = []
    for sym, label in SCAN_LIST:
        try:
            res = analyze_stock(sym, include_news=False)
            if res["technical"]["ema20"] is None:
                continue
            picks.append({
                "name": label,
                "ticker": sym,
                "cmp": res["cmp"],
                "total_score": res["total_score"],
                "tech_score": res["technical"]["score"],
                "fund_score": res["fundamental"]["score"],
                "rsi": res["technical"]["rsi"],
                "pe": res["fundamental"]["pe"],
                "roe": res["fundamental"]["roe"],
                "strategy": res["strategy"],
            })
        except Exception:
            continue

    picks.sort(key=lambda x: x["total_score"], reverse=True)
    data = {
        "long_term": [p for p in picks if p["strategy"]["horizon"] == "Long Term"][:5],
        "short_term": [
            p for p in picks
            if p["strategy"]["horizon"] == "Short Term" and p["strategy"]["signal"] == "Bullish"
        ][:5],
        "all_ranked": picks,
    }
    if picks:
        CACHE[ckey] = (now, data)
    return jsonify(data)


@app.route("/api/smart-money", methods=["GET"])
def api_smart_money():
    ckey = "smart_money_v2"
    now = time.time()
    if ckey in CACHE and (now - CACHE[ckey][0]) < CACHE_TTL:
        return jsonify(CACHE[ckey][1])

    tickers = [sym for sym, _ in SCAN_LIST]
    activity = []
    try:
        raw = yf.download(
            tickers, period="2mo", interval="1d",
            group_by="ticker", progress=False,
            auto_adjust=True, threads=False,
        )
    except Exception:
        raw = pd.DataFrame()

    if not raw.empty:
        level0 = set(raw.columns.get_level_values(0)) if isinstance(raw.columns, pd.MultiIndex) else set()
        for sym, label in SCAN_LIST:
            try:
                df = raw[sym] if sym in level0 else (raw if len(SCAN_LIST) == 1 else None)
                if df is None or not all(col in df.columns for col in ("High", "Low", "Close", "Volume")):
                    continue
                sub = df[["High", "Low", "Close", "Volume"]].dropna()
                if len(sub) < 21:
                    continue

                cmp_val = float(sub["Close"].iloc[-1])
                prev_close = float(sub["Close"].iloc[-2])
                if prev_close <= 0:
                    continue

                chg_pct = round(((cmp_val - prev_close) / prev_close) * 100, 2)
                rng = float(sub["High"].iloc[-1] - sub["Low"].iloc[-1])
                close_pos = round(((cmp_val - float(sub["Low"].iloc[-1])) / rng) * 100, 1) if rng > 0 else 50.0

                vol_today = float(sub["Volume"].iloc[-1])
                vol_avg = float(sub["Volume"].iloc[-21:-1].mean())
                vol_ratio = round(vol_today / vol_avg, 2) if vol_avg > 0 else 1.0
                flow_score = round(chg_pct * vol_ratio, 2)

                if chg_pct > 0.5 and vol_ratio >= 1.3 and close_pos >= 60:
                    status = "Heavy Buying"
                elif chg_pct < -0.5 and vol_ratio >= 1.3 and close_pos <= 40:
                    status = "Heavy Selling"
                elif chg_pct > 0:
                    status = "Mild Buying"
                elif chg_pct < 0:
                    status = "Mild Selling"
                else:
                    status = "Flat"

                activity.append({
                    "name": label,
                    "ticker": sym,
                    "cmp": round(cmp_val, 2),
                    "change_pct": chg_pct,
                    "vol_ratio": vol_ratio,
                    "close_pos_pct": close_pos,
                    "flow_score": flow_score,
                    "status": status,
                })
            except Exception:
                continue

    buying = sorted([x for x in activity if x["flow_score"] > 0], key=lambda x: x["flow_score"], reverse=True)[:5]
    selling = sorted([x for x in activity if x["flow_score"] < 0], key=lambda x: x["flow_score"])[:5]
    bulk_news = fetch_news("NSE (bulk deal OR block deal OR FII DII)", max_items=8, append_suffix=False)

    data = {
        "heavy_buying": buying,
        "heavy_selling": selling,
        "bulk_deals_feed": bulk_news,
    }
    if activity:
        CACHE[ckey] = (now, data)
    return jsonify(data)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
