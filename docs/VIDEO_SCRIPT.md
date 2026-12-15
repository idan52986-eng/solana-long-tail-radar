# Demo video script — Solana Long Tail Radar (max 3 minutes)

Record against the live dashboard (`python3 server.py`, open
http://127.0.0.1:8000/). One continuous screen recording with voiceover;
no editing tricks, no mocked data — every number on screen is live from
CoinGecko API.

## 0:00–0:20 — Hook + what it is (show the dashboard top)

> "Solana launches thousands of new tokens a week. Most of them die within a
> day — but nobody shows you which ones survive, which narratives are
> rotating, or what any wallet actually holds. Solana Long Tail Radar does,
> live from CoinGecko API. This is my entry for the Long Tail hackathon,
> Analytics, Data and Media track."

On screen: stats strip (SOL price, global market cap, new pools sampled,
trending pools).

## 0:20–0:55 — Trending pools + pool detail

> "First, trending pools on Solana — price, 24-hour change, volume,
> liquidity, transactions, all live from GeckoTerminal, CoinGecko's onchain
> API. Click any pool and you get its 30-day chart."

On screen: scroll the trending table; click the top row; the OHLCV chart
draws. Point at the biggest 24h gainer and loser.

## 0:55–1:30 — Launchpad survival study (the insight)

> "This is the panel I'm proudest of. Every new pool is sampled live, and
> the dashboard computes what share still holds real liquidity — over $1k,
> over $10k — bucketed by age. You can see survival decay hour by hour, and
> which DEX the launches come from. No hard-coded numbers: if the data
> changes, the story changes."

On screen: survival table, top-DEX line, newest-pools table. Read out one
real row (e.g. "<1h: X pools, Y% alive over $10k").

## 1:30–1:55 — Narrative rotation + tokenized stocks

> "Then narrative rotation — which Solana sectors are gaining market share
> today — and tokenized stocks and real-world assets by market cap, the long
> tail beyond crypto."

On screen: narrative bar chart, category table, RWA table.

## 1:55–2:25 — Wallet watch

> "Paste any Solana address and it reads the SOL balance and token accounts
> straight from public Solana RPC, priced live. Read-only — no wallet
> connection, nothing to sign."

On screen: paste an address (e.g. a well-known public address), show the
holdings table and estimated total.

## 2:25–2:50 — Daily recap generator

> "And one click writes today's recap from the same live data — biggest
> movers, survival, rotation — plus a copy-ready X thread. Every figure
> traces back to the panels above."

On screen: click "Generate today's recap", scroll the text, click "Copy as X
thread".

## 2:50–3:00 — Close

> "Solana Long Tail Radar — zero-dependency Python, runs with no API key,
> CoinGecko data at its core. Repo and live demo are linked below. Thanks!"

On screen: footer with the CoinGecko attribution + README link.

---

## Recording checklist

- [ ] `python3 server.py` running; dashboard loaded and refreshed on camera
- [ ] No API key needed — verify the footer / `/api/health` shows keyless mode
- [ ] 1080p, system audio off, microphone on
- [ ] Keep it under 3:00 — cut the wallet demo first if running long
- [ ] Upload to YouTube (unlisted is fine) / Loom / X; paste the link in the
      Superteam Earn submission form
