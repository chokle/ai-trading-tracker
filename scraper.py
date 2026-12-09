#!/usr/bin/env python3
"""
AI Trading Leaderboard Scraper — core engine

Pulls current standings for AI-model trading competitions (starting with
Nof1's Alpha Arena) and writes a normalized JSON file that any dashboard
(static HTML, React, whatever) can consume.

DESIGN GOAL: this file is the ONE thing that has to change per "seed"
(per niche variant). Everything else (dashboard, publishing, scheduling)
reads the same output schema and doesn't care where the data came from.

Output schema (data.json):
{
  "source": "alpha_arena",
  "fetched_at": "2026-12-09T09:40:00Z",
  "season": "1.5",
  "models": [
    {
      "rank": 1,
      "model": "Grok 4.2",
      "vendor": "xAI",
      "strategy_mode": "Situational Awareness",
      "starting_capital": 10000,
      "current_equity": 13459.00,
      "return_pct": 34.59,
      "status": "profitable",
      "trade_count": null,
      "last_updated": "2026-12-08"
    },
    ...
  ],
  "meta": {
    "notes": "Season 1.5 ran US equities; Season 1 ran crypto perps on Hyperliquid.",
    "source_urls": ["https://nof1.ai/leaderboard"]
  }
}

USAGE:
    python scraper.py --out data.json

NOTE ON LIVE SCRAPING:
Nof1's leaderboard page (nof1.ai/leaderboard) renders client-side data that
changes layout over time, and the competition itself has run in distinct
"seasons" with different venues (crypto perps -> US equities) and modes
(Situational Awareness / New Baseline / Max Leverage / Monk Mode). There is
no stable public API as of this writing. Two realistic data-source options,
in order of robustness:

  1. HTML scrape of nof1.ai/leaderboard (fragile — selectors WILL break
     when they ship a redesign; wrap every field extraction in try/except
     and fall back to the last-known-good value rather than crashing).
  2. Secondary/mirror sources that already republish standings (crypto
     exchanges' blog posts, Forklog, aggregator sites) as a fallback when
     (1) fails — lower freshness, higher resilience.

This script ships with (1) implemented against the current page structure
AS BEST UNDERSTOOD, plus a manual-override path (manual_overrides.json)
so you are never fully blocked if the scrape breaks — you can hand-enter
the day's standings and the dashboard still updates.

Swap in a different `fetch_<source>()` function + SOURCE constant to point
this whole pipeline at a different leaderboard (Chatbot Arena, a different
trading contest, etc) for the "plant more seeds" strategy.
"""

import json
import re
import sys
import argparse
import datetime
from pathlib import Path

try:
    import requests
    from bs4 import BeautifulSoup
except ImportError:
    print("Run: pip install requests beautifulsoup4 --break-system-packages", file=sys.stderr)
    raise

SOURCE = "alpha_arena"
LEADERBOARD_URL = "https://nof1.ai/leaderboard"
USER_AGENT = (
    "Mozilla/5.0 (compatible; LeaderboardTracker/1.0; "
    "+https://example.com/bot-info)"
)


def fetch_alpha_arena(timeout=15):
    """
    Attempt a live scrape of nof1.ai/leaderboard.

    Returns a list of model dicts (possibly empty if the scrape fails /
    the page structure doesn't match what we expect). Never raises —
    callers should treat an empty list as "fall back to manual_overrides".
    """
    try:
        resp = requests.get(
            LEADERBOARD_URL, headers={"User-Agent": USER_AGENT}, timeout=timeout
        )
        resp.raise_for_status()
    except Exception as e:
        print(f"[fetch_alpha_arena] request failed: {e}", file=sys.stderr)
        return []

    soup = BeautifulSoup(resp.text, "html.parser")

    # Modern JS-heavy sites often embed their initial state as JSON in a
    # <script> tag (Next.js __NEXT_DATA__, __NUXT__, etc). Try that first —
    # it's far more stable than parsing rendered DOM / CSS classes.
    models = _try_extract_embedded_json(soup)
    if models:
        return models

    # Fallback: look for an HTML table / list of rows with model names +
    # percentages. This is the part most likely to need hand-fixing after
    # a redesign — adjust the CSS selectors to match what you see in
    # "view source" / devtools on the day you're reading this.
    models = _try_extract_html_table(soup)
    return models


def _try_extract_embedded_json(soup):
    for script in soup.find_all("script"):
        text = script.string or ""
        if "__NEXT_DATA__" in (script.get("id") or "") or "leaderboard" in text.lower():
            match = re.search(r"\{.*\}", text, re.DOTALL)
            if not match:
                continue
            try:
                blob = json.loads(match.group(0))
            except json.JSONDecodeError:
                continue
            # Structure is unknown until you inspect a live page — this is
            # a placeholder search for anything that looks like standings.
            found = _search_for_model_list(blob)
            if found:
                return found
    return []


def _search_for_model_list(obj, depth=0):
    """Recursively hunt a parsed JSON blob for a list of dict entries that
    look like leaderboard rows (has a name-like key + a number-like key)."""
    if depth > 6:
        return []
    if isinstance(obj, list):
        if obj and all(isinstance(x, dict) for x in obj):
            keys = set(obj[0].keys())
            name_keys = {"model", "name", "modelName", "model_name"}
            num_keys = {"return", "returnPct", "pnl", "equity", "balance"}
            if keys & name_keys and keys & num_keys:
                return obj
        for item in obj:
            found = _search_for_model_list(item, depth + 1)
            if found:
                return found
    elif isinstance(obj, dict):
        for v in obj.values():
            found = _search_for_model_list(v, depth + 1)
            if found:
                return found
    return []


def _try_extract_html_table(soup):
    rows = []
    # Generic heuristic: any row-like element containing both a known
    # model-name substring and a percentage. Adjust selectors as needed.
    candidates = soup.select("tr, li, div[class*='row'], div[class*='card']")
    known_models = [
        "grok", "qwen", "deepseek", "gpt", "gemini", "claude", "kimi",
    ]
    for el in candidates:
        txt = el.get_text(" ", strip=True)
        if not txt:
            continue
        lower = txt.lower()
        if any(m in lower for m in known_models):
            pct_match = re.search(r"(-?\d+(?:\.\d+)?)\s*%", txt)
            if pct_match:
                rows.append({
                    "model_raw_text": txt,
                    "return_pct": float(pct_match.group(1)),
                })
    return rows


def load_manual_overrides(path="manual_overrides.json"):
    p = Path(path)
    if not p.exists():
        return None
    with open(p) as f:
        return json.load(f)


def normalize(raw_models, manual=None):
    """Turn whatever fetch_alpha_arena() got (or manual overrides) into the
    stable output schema. If raw_models is empty/unreliable, prefer manual."""
    if manual:
        return manual.get("models", [])

    normalized = []
    for i, m in enumerate(raw_models, start=1):
        normalized.append({
            "rank": m.get("rank", i),
            "model": m.get("model") or m.get("name") or m.get("model_raw_text", "unknown"),
            "vendor": m.get("vendor"),
            "strategy_mode": m.get("strategy_mode") or m.get("mode"),
            "starting_capital": m.get("starting_capital", 10000),
            "current_equity": m.get("equity") or m.get("current_equity"),
            "return_pct": m.get("return_pct") or m.get("returnPct"),
            "status": _status_from_return(m.get("return_pct") or m.get("returnPct")),
            "trade_count": m.get("trade_count"),
            "last_updated": m.get("last_updated"),
        })
    normalized.sort(key=lambda x: (x["return_pct"] is None, -(x["return_pct"] or -9999)))
    for i, m in enumerate(normalized, start=1):
        m["rank"] = i
    return normalized


def _status_from_return(pct):
    if pct is None:
        return "unknown"
    return "profitable" if pct > 0 else "unprofitable"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="data.json")
    parser.add_argument("--manual", default="manual_overrides.json")
    args = parser.parse_args()

    manual = load_manual_overrides(args.manual)
    raw = [] if manual else fetch_alpha_arena()
    models = normalize(raw, manual)

    output = {
        "source": SOURCE,
        "fetched_at": datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
        "season": "1.5",
        "models": models,
        "meta": {
            "notes": (
                "Season 1 (Oct-Nov 2025) traded crypto perpetuals on "
                "Hyperliquid; Season 1.5 (late Nov-Dec 2025) traded US "
                "equities across four parallel strategy modes."
            ),
            "source_urls": [LEADERBOARD_URL],
            "data_quality": "manual_override" if manual else (
                "scraped" if models else "empty_scrape_check_selectors"
            ),
        },
    }

    with open(args.out, "w") as f:
        json.dump(output, f, indent=2)

    print(f"Wrote {len(models)} model rows to {args.out}")
    if not models:
        print(
            "WARNING: zero rows. Either the scrape selectors are stale, "
            "or fall back to manual_overrides.json.",
            file=sys.stderr,
        )


if __name__ == "__main__":
    main()
