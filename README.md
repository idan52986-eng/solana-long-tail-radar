# Solana Long Tail Radar

Live analytics for Solana's long tail — trending pools, launchpad survival,
narrative rotation, tokenized stocks & RWA, wallet watch, and an auto-written
daily market recap.

Built for **Long Tail: a CoinGecko API Hackathon on Solana** (Superteam Earn,
1–15 Dec 2026) — **Analytics, Data & Media** track.

> The bar for this track is insight: show what the numbers mean, not just the
> numbers. This dashboard answers one question per panel, and every figure is
> computed live from CoinGecko data — nothing is hard-coded or invented.

## What it does

| Panel | Question it answers | Live source |
|---|---|---|
| Trending Solana pools | What is hot on Solana DEXs right now? | GeckoTerminal trending pools |
| Pool detail (click any row) | How has this pool traded for 30 days? | GeckoTerminal pool OHLCV |
| Launchpad survival study | Do new Solana tokens keep their liquidity? | GeckoTerminal new pools, survival computed from the sample |
| Narrative rotation | Which Solana narratives gain / lose market share? | CoinGecko categories |
| Tokenized stocks & RWA | How are tokenized real-world assets trading? | CoinGecko markets (RWA category discovered live) |
| Wallet watch | What does any Solana address hold, in USD? | Public Solana RPC + GeckoTerminal prices. Note: some free RPC endpoints restrict `getTokenAccountsByOwner` — if the token list is unavailable the lookup still returns the live SOL balance and says so. |
| Daily market recap | What happened today, in plain words (+ X thread)? | Auto-written from the live overview |
| Trending coins | What is CoinGecko search trending on? | CoinGecko `/search/trending` |

## Quickstart

No dependencies. Python 3.9+ only (standard library).

```bash
git clone <your-repo-url>
cd solana-long-tail-radar
python3 server.py
# open http://127.0.0.1:8000/
```

Options:

```bash
python3 server.py --host 0.0.0.0 --port 8000
PORT=8080 python3 server.py
```

Daily recap from the command line (same text the dashboard generates):

```bash
python3 scripts/recap.py           # plain-text recap
python3 scripts/recap.py --thread  # X-thread version
python3 scripts/recap.py --json    # JSON
```

Run the tests:

```bash
python3 -m unittest discover -s tests -v
# live API smoke test (hits the real CoinGecko / GeckoTerminal APIs):
python3 -m unittest discover -s tests -v -k live
```

## Optional: CoinGecko API key

Everything works **without a key**. The server uses the keyless public
CoinGecko API (`api.coingecko.com/api/v3`) and GeckoTerminal
(`api.geckoterminal.com/api/v2`).

If you have a key — a free Demo key, or the complimentary Analyst key for
hackathon builders (claim via the access form on the Superteam listing by
12 Dec 2026, 23:59 UTC) — the server also unlocks the CoinGecko onchain
endpoints on `api.coingecko.com` and raises the `simple/token_price` batch
limit:

```bash
cp .env.example .env   # then fill in your key; .env is git-ignored
COINGECKO_API_KEY=CG-xxxxxxxxxxxxxxxxxxxx python3 server.py
# paid key: COINGECKO_API_KEY_TYPE=pro
```

**Never commit a real key.** The repo contains no keys; `.env.example` is a
template only.

## How CoinGecko API is used

CoinGecko data is the core of the product — every panel is driven by it:

- **Markets** — `GET /coins/markets` (RWA / tokenized-stocks category, SOL
  ecosystem context), `GET /simple/price` (SOL price).
- **Categories** — `GET /coins/categories` for the narrative-rotation panel
  (Solana Ecosystem, Meme, AI, DePIN, RWA, Gaming, DeFi, Payments, Layer 1).
- **Trending** — `GET /search/trending` for the trending-coins list.
- **Global** — `GET /global` for the market-cap stats strip.
- **Onchain (GeckoTerminal, CoinGecko's onchain API)** —
  `GET /networks/solana/trending_pools`, `GET /networks/solana/new_pools`,
  `GET /networks/solana/pools/{address}` and `.../ohlcv/day`,
  `GET /networks/solana/tokens/multi/{addresses}` for wallet pricing.
- **Onchain (CoinGecko API, key only)** — when `COINGECKO_API_KEY` is set,
  trending pools switch to `GET /onchain/networks/solana/trending_pools` on
  `api.coingecko.com` (or the Pro host with a paid key).

The server (`server.py`) proxies all of this with per-endpoint in-memory
caching (60–300s TTL) so the dashboard stays inside the free rate limits,
and degrades honestly: if an upstream call fails, the UI shows the error
instead of invented numbers.

Attribution: "Data by CoinGecko API" is shown in the dashboard footer and
in every recap the generator writes, per the CoinGecko attribution guide.

## How Solana is used

Solana is not a label on this project — it is the subject and the data:

- **Onchain Solana data throughout**: every pool, trade, price and holder
  figure is Solana-network data from GeckoTerminal / CoinGecko onchain
  (network id `solana`).
- **Wallet watch**: paste any Solana address; SOL balance and SPL token
  accounts are read from public Solana JSON-RPC (`getBalance`,
  `getTokenAccountsByOwner`) and priced live. Read-only — no wallet
  connection, no signing, no transaction.
- **Tokenized stocks & RWA**: the RWA panel tracks tokenized real-world
  assets, the "from Bitcoin to tokenized stocks" theme of the hackathon.

## Methodology notes (what the numbers mean)

- **Survival study**: "alive" means a sampled new pool still holds reserve
  (liquidity) above $1k / $10k. The sample is the latest pages of
  GeckoTerminal `new_pools` for Solana (up to 60 pools), bucketed by pool
  age (<1h, 1–6h, 6–24h, 24h+). It is a sample, not an exchange-wide census —
  the dashboard says so next to the table.
- **Narrative rotation**: 24h market-cap change per CoinGecko category.
- **Recap**: every sentence is generated from the fetched overview data;
  the generator never invents a figure. If a source is empty, that section
  is omitted rather than filled in.

## Project structure

```
solana-long-tail-radar/
├── server.py            # zero-dependency backend: static files + /api/* proxy + recap
├── app/
│   ├── index.html       # dashboard
│   ├── styles.css
│   └── app.js           # fetches /api/overview, renders tables + charts
├── scripts/
│   └── recap.py         # CLI: print today's recap / X thread / JSON
├── tests/
│   └── test_server.py   # unit tests (mocked) + optional live smoke test
├── docs/
│   └── VIDEO_SCRIPT.md  # 3-minute demo video script
├── .env.example         # API key template (no real keys)
└── README.md
```

## API reference (served by `server.py`)

| Endpoint | Returns |
|---|---|
| `GET /api/health` | server status, key configured or not |
| `GET /api/overview` | everything the dashboard needs in one call |
| `GET /api/pools/trending?page=1` | trending Solana pools |
| `GET /api/pools/new` | newest pools + survival stats |
| `GET /api/pools/{address}` | pool detail + 30d daily OHLCV |
| `GET /api/categories` | narrative categories |
| `GET /api/rwa` | tokenized / RWA markets |
| `GET /api/wallet?address=...` | SOL + SPL holdings, priced |
| `GET /api/recap` / `?format=text` | daily recap (JSON or plain text) |

## Screenshots

Screenshots live in `docs/screenshots/` (capture from a running server at
`http://127.0.0.1:8000/`):

1. `01-overview.png` — stats strip + trending pools
2. `02-survival-narratives.png` — launchpad survival study, narrative rotation chart + tokenized stocks
3. `03-dashboard-narrow.png` — dashboard at a narrow viewport

![Dashboard overview](docs/screenshots/01-overview.png)

![Survival study and narrative rotation](docs/screenshots/02-survival-narratives.png)

## Demo video

Script: [`docs/VIDEO_SCRIPT.md`](docs/VIDEO_SCRIPT.md) — 3-minute walkthrough
(record against the live dashboard; upload to YouTube / Loom / X and link it
in the Superteam submission).

## License

MIT. Data © CoinGecko — see attribution above.
