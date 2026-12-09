# Distribution playbook

## 1. Hosting (free, 10 min)
- Push `dashboard/` + `data.json` to a GitHub repo.
- Enable GitHub Pages on that repo (Settings → Pages → deploy from `main`/`dashboard`).
- You now have a public URL: `https://<you>.github.io/<repo>/`

## 2. Keep it updated without touching it (free)
Add `.github/workflows/update.yml` to the repo:

```yaml
name: update-leaderboard
on:
  schedule:
    - cron: "0 */4 * * *"   # every 4 hours
  workflow_dispatch: {}
jobs:
  scrape:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: "3.12" }
      - run: pip install requests beautifulsoup4
      - run: python scraper.py --out dashboard/data.json
      - run: |
          git config user.name "leaderboard-bot"
          git config user.email "bot@users.noreply.github.com"
          git add dashboard/data.json
          git diff --staged --quiet || git commit -m "auto-update standings"
          git push
```
This is your "agent that updates it on its own" — no paid infra needed for this piece. If your own startup infra runs agents already, just point a scheduled job there at `scraper.py` instead and skip GitHub Actions entirely.

## 3. Distribution channels (cheapest first)
- **X/Twitter thread**: "Which AI model is winning at trading right now" + screenshot of the dashboard, link in reply. This topic already goes viral organically (Musk retweeted it, Bloomberg/Yahoo covered it) — ride existing search/social volume, don't invent demand.
- **Reddit**: r/algotrading, r/artificial, r/singularity — post as "I built a live tracker for X" (transparency about it being your project gets upvoted; stealth self-promo gets removed).
- **A short post on Indie Hackers / Product Hunt** once it has a few days of real data — "launched" framing works better once there's something to show, not day one.
- **SEO**: title the page something like "AI Trading Competition Live Leaderboard — Alpha Arena Standings" — this is a long-tail phrase with real, recent search volume and almost no dedicated competing pages yet.
- **Affiliate/ad layer**: once there's traffic, add a simple banner ("want to try AI-assisted trading research? [affiliate link]") — don't build this before there's traffic to monetize.

## 4. Seeding variants (the "plant it everywhere" part)
Each variant = same `scraper.py` pattern, new `fetch_<source>()` function, new repo, new domain-ish name. Suggested first three:
1. `alpha-arena-tracker` (this one)
2. `llm-benchmark-tracker` (Chatbot Arena / lmarena.ai — has a documented dataset, easiest to build next)
3. `crypto-bot-leaderboard` (any copycat AI-crypto-trading contest that spins up — watch for these, they appear fast once a format is proven)

Keep each one as its own tiny repo so one breaking (site redesign, contest ending) doesn't take down the others.
