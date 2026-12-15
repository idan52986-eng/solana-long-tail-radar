#!/usr/bin/env python3
"""
Solana Long Tail Radar — Analytics, Data & Media track
Long Tail: a CoinGecko API Hackathon on Solana (Superteam Earn, Dec 2026).

Zero-dependency backend (Python 3 standard library only).

What it does
------------
Serves a live analytics dashboard at http://localhost:8000/ and a small JSON
API under /api/* that aggregates CoinGecko data:

* CoinGecko public API (api.coingecko.com, no key needed):
  /coins/markets, /search/trending, /coins/categories, /global,
  /simple/price, /simple/token_price, /coins/{id}/market_chart
* GeckoTerminal — CoinGecko's onchain API (api.geckoterminal.com, no key):
  /networks/solana/trending_pools, /networks/solana/new_pools,
  /networks/solana/pools/{address}, /networks/solana/tokens/multi/{...}
* Solana public JSON-RPC (no key) for the wallet-watch feature:
  getBalance + getTokenAccountsByOwner.

If COINGECKO_API_KEY is set (demo key from the free Demo plan, or a paid
key — see .env.example), the server additionally unlocks the CoinGecko
Pro/Demo onchain endpoints on api.coingecko.com and raises the
simple/token_price batch limit. Without a key everything still works
through the keyless endpoints above; nothing is faked.

Run:
    python3 server.py [--port 8000] [--host 127.0.0.1]
    COINGECKO_API_KEY=... python3 server.py
"""

import json
import math
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

# ---------------------------------------------------------------- config

APP_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "app")
DEFAULT_PORT = int(os.environ.get("PORT", "8000"))
DEFAULT_HOST = os.environ.get("HOST", "127.0.0.1")

CG_BASE = "https://api.coingecko.com/api/v3"
GT_BASE = "https://api.geckoterminal.com/api/v2"
SOLANA_RPC_URLS = [
    # Publicnode first: it answers getBalance/getHealth fast from most
    # networks (mainnet-beta is often unreachable from sandboxed hosts).
    # getTokenAccountsByOwner is 403 on some free endpoints — see get_wallet:
    # the wallet still returns the SOL balance and says so honestly.
    "https://solana-rpc.publicnode.com",
    "https://solana.api.onfinality.io/public",
    "https://rpc.ankr.com/solana",
    "https://api.mainnet-beta.solana.com",
]

API_KEY = os.environ.get("COINGECKO_API_KEY", "").strip()
API_KEY_TYPE = os.environ.get("COINGECKO_API_KEY_TYPE", "demo").strip().lower()
# demo -> x-cg-demo-api-key, pro -> x-cg-pro-api-key (+ pro base host)
if API_KEY_TYPE == "pro":
    CG_BASE = "https://pro-api.coingecko.com/api/v3"

CACHE_TTL = {
    "trending_pools": 60,
    "new_pools": 120,
    "categories": 300,
    "markets": 120,
    "trending": 300,
    "global": 300,
    "sol_price": 60,
    "rwa": 300,
    "pool_detail": 60,
    "wallet": 60,
    "overview": 60,
    "recap": 300,
}

UA = {"User-Agent": "solana-long-tail-radar/1.0 (+hackathon demo)"}

# ---------------------------------------------------------------- cache

_cache = {}


def cached(key, ttl, loader):
    """Return cached value for key, or call loader() and cache the result."""
    now = time.time()
    hit = _cache.get(key)
    if hit and hit[0] > now:
        return hit[1]
    value = loader()
    _cache[key] = (now + ttl, value)
    return value


# ---------------------------------------------------------------- http util

def fetch_json(url, headers=None, timeout=15, retries=3):
    """GET url as JSON, retrying on 429 / 5xx with backoff.

    The keyless CoinGecko tier is rate-limited, so a burst of first-load
    requests can 429; retrying (and respecting Retry-After) is the correct
    behaviour. Raises RuntimeError with a readable message on final failure.
    """
    req = urllib.request.Request(url, headers={**UA, **(headers or {})})
    last_err = None
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")[:300]
            retryable = e.code == 429 or e.code >= 500
            if retryable and attempt < retries:
                wait = 5 * (2 ** attempt)
                try:
                    wait = max(wait, int(e.headers.get("Retry-After", wait)))
                except (TypeError, ValueError):
                    pass
                sys.stderr.write(
                    f"[retry] HTTP {e.code} from {url} — waiting {wait}s "
                    f"(attempt {attempt + 1}/{retries})\n")
                time.sleep(wait)
                last_err = RuntimeError(f"HTTP {e.code} from {url}: {body}")
                continue
            raise RuntimeError(f"HTTP {e.code} from {url}: {body}")
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            last_err = RuntimeError(f"request to {url} failed: {e}")
            if attempt < retries:
                time.sleep(5 * (2 ** attempt))
                continue
            raise last_err
    raise last_err or RuntimeError(f"request to {url} failed")


def cg_headers():
    if not API_KEY:
        return {}
    name = "x-cg-pro-api-key" if API_KEY_TYPE == "pro" else "x-cg-demo-api-key"
    return {name: API_KEY}


def cg_get(path):
    return fetch_json(CG_BASE + path, headers=cg_headers())


def gt_get(path):
    return fetch_json(GT_BASE + path)


# ---------------------------------------------------------------- helpers

def num(x, default=0.0):
    try:
        if x is None:
            return default
        return float(x)
    except (TypeError, ValueError):
        return default


def fmt_usd(x):
    x = num(x)
    if x >= 1_000_000_000:
        return f"${x / 1e9:.2f}B"
    if x >= 1_000_000:
        return f"${x / 1e6:.2f}M"
    if x >= 1_000:
        return f"${x / 1e3:.1f}K"
    if x >= 1:
        return f"${x:,.2f}"
    if x > 0:
        return f"${x:.6g}"
    return "$0"


def pct(x):
    x = num(x)
    sign = "+" if x >= 0 else ""
    return f"{sign}{x:.2f}%"


def age_hours(iso_ts):
    """Hours since an ISO-8601 timestamp, or None."""
    if not iso_ts:
        return None
    try:
        ts = time.mktime(time.strptime(iso_ts[:19], "%Y-%m-%dT%H:%M:%S"))
        # strptime treats it as local time; correct with the UTC offset.
        ts -= time.timezone if time.localtime().tm_isdst == 0 else time.altzone
        return max(0.0, (time.time() - ts) / 3600.0)
    except (ValueError, TypeError):
        return None


def age_label(iso_ts):
    h = age_hours(iso_ts)
    if h is None:
        return "—"
    if h < 1:
        return f"{int(h * 60)}m"
    if h < 24:
        return f"{h:.1f}h"
    return f"{h / 24:.1f}d"


# ---------------------------------------------------------------- CoinGecko data

def get_trending_pools(page=1):
    """Trending Solana pools. CoinGecko onchain endpoint when a key is set,
    otherwise GeckoTerminal (keyless, same data family)."""
    def load():
        if API_KEY:
            data = cg_get(
                f"/onchain/networks/solana/trending_pools"
                f"?include=base_token,quote_token,dex&page={page}"
            )
        else:
            data = gt_get(
                f"/networks/solana/trending_pools"
                f"?include=base_token,quote_token,dex&page={page}"
            )
        return [normalize_pool(p, data.get("included", [])) for p in data.get("data", [])]
    return cached(f"trending_pools:{page}", CACHE_TTL["trending_pools"], load)


def get_new_pools(pages=3):
    """Newest Solana pools (GeckoTerminal, keyless), plus survival stats
    computed from the sampled pools themselves — no invented numbers."""
    def load():
        pools = []
        for page in range(1, pages + 1):
            data = gt_get(
                f"/networks/solana/new_pools?include=base_token,dex&page={page}"
            )
            pools.extend(normalize_pool(p, data.get("included", []))
                         for p in data.get("data", []))
            if len(data.get("data", [])) < 20:
                break
        return pools
    return cached("new_pools", CACHE_TTL["new_pools"], load)


def survival_stats(pools):
    """Survival of newly launched pools, computed from live data.

    A pool counts as 'alive' if it still holds reserve (liquidity) above a
    threshold. Pools are bucketed by age so the reader can see decay.
    """
    def alive(pool, threshold):
        return num(pool.get("reserve_usd")) >= threshold

    def bucket_stats(subset):
        if not subset:
            return {"n": 0, "alive_1k": None, "alive_10k": None, "median_reserve_usd": None}
        reserves = sorted(num(p.get("reserve_usd")) for p in subset)
        return {
            "n": len(subset),
            "alive_1k": round(100 * sum(1 for p in subset if alive(p, 1_000)) / len(subset), 1),
            "alive_10k": round(100 * sum(1 for p in subset if alive(p, 10_000)) / len(subset), 1),
            "median_reserve_usd": reserves[len(reserves) // 2],
        }

    buckets = {
        "<1h": [p for p in pools if (age_hours(p.get("pool_created_at")) or 999) < 1],
        "1-6h": [p for p in pools if 1 <= (age_hours(p.get("pool_created_at")) or 999) < 6],
        "6-24h": [p for p in pools if 6 <= (age_hours(p.get("pool_created_at")) or 999) < 24],
        "24h+": [p for p in pools if (age_hours(p.get("pool_created_at")) or 0) >= 24],
    }
    dex_counts = {}
    for p in pools:
        dex_counts[p.get("dex", "unknown")] = dex_counts.get(p.get("dex", "unknown"), 0) + 1
    return {
        "sampled_pools": len(pools),
        "overall": bucket_stats(pools),
        "by_age": {k: bucket_stats(v) for k, v in buckets.items()},
        "top_dexes": sorted(dex_counts.items(), key=lambda kv: -kv[1])[:5],
        "method": ("Share of sampled new pools (latest pages of GeckoTerminal "
                   "new_pools, Solana) still holding reserve above $1k / $10k, "
                   "bucketed by pool age. Sampled, not exchange-wide."),
    }


def normalize_pool(pool, included):
    """Flatten a GeckoTerminal / CoinGecko-onchain pool object."""
    a = pool.get("attributes", {})
    rel = pool.get("relationships", {})
    base_id = rel.get("base_token", {}).get("data", {}).get("id", "")
    dex_id = rel.get("dex", {}).get("data", {}).get("id", "")
    base = next((i for i in included
                 if i.get("type") == "token" and i.get("id") == base_id), None)
    dex = next((i for i in included
                if i.get("type") == "dex" and i.get("id") == dex_id), None)
    base_attr = (base or {}).get("attributes", {})
    dex_attr = (dex or {}).get("attributes", {})
    price_changes = a.get("price_change_percentage", {}) or {}
    txns = a.get("transactions", {}) or {}
    h24 = txns.get("h24", {}) or {}
    vol = a.get("volume_usd", {}) or {}
    return {
        "address": a.get("address"),
        "name": a.get("name"),
        "dex": dex_attr.get("name") or dex_id or "—",
        "base_symbol": base_attr.get("symbol") or (a.get("name", "").split(" / ")[0] if a.get("name") else "—"),
        "base_address": base_attr.get("address"),
        "price_usd": num(a.get("base_token_price_usd")),
        "price_change_24h": num(price_changes.get("h24")),
        "price_change_1h": num(price_changes.get("h1")),
        "price_change_5m": num(price_changes.get("m5")),
        "volume_24h_usd": num(vol.get("h24")),
        "reserve_usd": num(a.get("reserve_in_usd")),
        "fdv_usd": num(a.get("fdv_usd")),
        "market_cap_usd": num(a.get("market_cap_usd")),
        "txns_24h": (num(h24.get("buys")) + num(h24.get("sells"))),
        "buys_24h": num(h24.get("buys")),
        "sells_24h": num(h24.get("sells")),
        "pool_created_at": a.get("pool_created_at"),
        "age": age_label(a.get("pool_created_at")),
        "url": f"https://www.geckoterminal.com/solana/pools/{a.get('address')}",
    }


def get_raw_categories():
    """Raw CoinGecko category list, cached — shared by the narrative panel
    and the RWA category discovery so we never fetch it twice per cycle."""
    return cached("raw_categories", CACHE_TTL["categories"],
                  lambda: cg_get("/coins/categories?order=market_cap_desc"))


def get_categories():
    """CoinGecko categories, narrowed to the Solana narratives we track."""
    def load():
        cats = get_raw_categories()
        wanted = {
            "solana-ecosystem": "Solana Ecosystem",
            "meme-token": "Meme",
            "artificial-intelligence": "AI",
            "depin": "DePIN",
            "real-world-assets": "RWA",
            "real-world-assets-rwa": "RWA",
            "gaming": "Gaming",
            "decentralized-finance-defi": "DeFi",
            "payments": "Payments",
            "layer-1": "Layer 1",
        }
        out = []
        for c in cats:
            cid = c.get("id", "")
            if cid in wanted:
                out.append({
                    "id": cid,
                    "name": wanted[cid],
                    "market_cap_usd": num(c.get("market_cap")),
                    "market_cap_change_24h_pct": num(c.get("market_cap_change_24h")),
                    "volume_24h_usd": num(c.get("volume_24h")),
                    "top_3_coins": c.get("top_3_coins") or [],
                })
        return out
    return cached("categories", CACHE_TTL["categories"], load)


def find_rwa_category_id():
    """CoinGecko category ids drift; discover the RWA / tokenized-stocks one
    from the live category list instead of hardcoding a guess."""
    cats = get_raw_categories()
    for needle in ("real-world-assets", "tokenized", "rwa"):
        for c in cats:
            cid = (c.get("id") or "").lower()
            name = (c.get("name") or "").lower()
            if needle in cid or needle in name:
                return c.get("id"), c.get("name")
    return None, None


def get_rwa_markets():
    """Tokenized stocks / RWA coins by market cap (CoinGecko markets)."""
    def load():
        cat_id, cat_name = find_rwa_category_id()
        if not cat_id:
            return {"category": None, "coins": [], "note": "No RWA/tokenized category found in the live CoinGecko category list."}
        coins = cg_get(
            f"/coins/markets?vs_currency=usd&category={urllib.parse.quote(cat_id)}"
            f"&order=market_cap_desc&per_page=15&page=1&price_change_percentage=24h"
        )
        return {
            "category": {"id": cat_id, "name": cat_name},
            "coins": [{
                "id": c.get("id"),
                "symbol": (c.get("symbol") or "").upper(),
                "name": c.get("name"),
                "image": c.get("image"),
                "price_usd": num(c.get("current_price")),
                "market_cap_usd": num(c.get("market_cap")),
                "volume_24h_usd": num(c.get("total_volume")),
                "change_24h_pct": num(c.get("price_change_percentage_24h")),
            } for c in coins],
            "note": None,
        }
    return cached("rwa", CACHE_TTL["rwa"], load)


def get_trending_coins():
    def load():
        data = cg_get("/search/trending")
        return [{
            "id": i["item"].get("id"),
            "name": i["item"].get("name"),
            "symbol": i["item"].get("symbol"),
            "thumb": i["item"].get("thumb"),
            "market_cap_rank": i["item"].get("market_cap_rank"),
            "price_usd": num((i["item"].get("data") or {}).get("price")),
            "change_24h_pct": num((i["item"].get("data") or {}).get("price_change_percentage_24h", {}).get("usd")),
        } for i in data.get("coins", [])]
    return cached("trending", CACHE_TTL["trending"], load)


def get_sol_price():
    def load():
        data = cg_get("/simple/price?ids=solana&vs_currencies=usd&include_24hr_change=true")
        sol = data.get("solana", {})
        return {"price_usd": num(sol.get("usd")),
                "change_24h_pct": num(sol.get("usd_24h_change"))}
    return cached("sol_price", CACHE_TTL["sol_price"], load)


def get_global():
    def load():
        data = cg_get("/global")
        d = data.get("data", {})
        return {
            "total_market_cap_usd": num(d.get("total_market_cap", {}).get("usd")),
            "total_volume_24h_usd": num(d.get("total_volume", {}).get("usd")),
            "btc_dominance_pct": num(d.get("market_cap_percentage", {}).get("btc")),
            "active_cryptocurrencies": d.get("active_cryptocurrencies"),
        }
    return cached("global", CACHE_TTL["global"], load)


def get_pool_detail(address):
    """Single pool + 24h OHLCV (GeckoTerminal, keyless)."""
    def load():
        pool = gt_get(f"/networks/solana/pools/{address}?include=base_token,quote_token,dex")
        ohlcv = gt_get(f"/networks/solana/pools/{address}/ohlcv/day?aggregate=1&limit=30")
        rows = (ohlcv.get("data", {}).get("attributes", {}).get("ohlcv_list") or [])
        candles = [{
            "time": r[0],
            "open": num(r[1]), "high": num(r[2]),
            "low": num(r[3]), "close": num(r[4]),
            "volume_usd": num(r[5]),
        } for r in rows]
        data = pool.get("data", {})
        return {
            "pool": normalize_pool(data, pool.get("included", [])),
            "ohlcv_30d": candles,
        }
    return cached(f"pool_detail:{address}", CACHE_TTL["pool_detail"], load)


# ---------------------------------------------------------------- Solana wallet

_B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def b58decode(s):
    """Decode a base58 string to bytes (stdlib only)."""
    n = 0
    for ch in s:
        if ch not in _B58:
            raise ValueError(f"invalid base58 character: {ch!r}")
        n = n * 58 + _B58.index(ch)
    raw = n.to_bytes((n.bit_length() + 7) // 8, "big") if n else b""
    pad = len(s) - len(s.lstrip("1"))
    return b"\x00" * pad + raw


def is_solana_address(addr):
    try:
        return len(b58decode(addr)) == 32
    except (ValueError, TypeError):
        return False


def _rpc_call(url, payload, timeout):
    req = urllib.request.Request(
        url, data=payload, headers={**UA, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = json.loads(resp.read().decode())
    if body.get("error"):
        raise RuntimeError(str(body["error"]))
    return body.get("result")


def solana_rpc(method, params, timeout=8):
    """Query public Solana RPC, trying all endpoints in parallel and taking
    the first success. Free endpoints differ in which methods they allow
    (e.g. publicnode answers getBalance fast but 403s getTokenAccountsByOwner),
    so racing them beats trying them one by one."""
    from concurrent.futures import ThreadPoolExecutor, as_completed
    payload = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method,
                          "params": params}).encode()
    errors = []
    pool = ThreadPoolExecutor(max_workers=len(SOLANA_RPC_URLS))
    try:
        futures = {pool.submit(_rpc_call, url, payload, timeout): url
                   for url in SOLANA_RPC_URLS}
        for fut in as_completed(futures):
            try:
                return fut.result()
            except Exception as e:  # noqa: BLE001 - collect, keep waiting
                errors.append(f"{futures[fut]}: {e}")
    finally:
        # Do NOT wait for stragglers: a dead endpoint must not hold up an
        # answer we already have. (shutdown(wait=True) would do exactly that.)
        pool.shutdown(wait=False, cancel_futures=True)
    raise RuntimeError(
        "Solana RPC failed on all public endpoints: " + "; ".join(errors))


def get_wallet(address):
    """SOL balance + SPL token holdings for a Solana address, priced live.

    Onchain balances come from public Solana RPC; prices come from
    GeckoTerminal's multi-token endpoint (keyless). Nothing is estimated:
    tokens without a live price are listed with price null.
    """
    def load():
        if not is_solana_address(address):
            raise ValueError("not a valid Solana address (expected base58, 32 bytes)")
        bal = solana_rpc("getBalance", [address])
        sol_balance = num(bal.get("value")) / 1e9
        # Token accounts are a bonus: some free RPC endpoints restrict
        # getTokenAccountsByOwner (403) or time out. If it fails everywhere,
        # still return the SOL balance and say so — never fail the lookup.
        tokens_note = None
        try:
            accounts = solana_rpc("getTokenAccountsByOwner", [
                address,
                {"programId": "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"},
                {"encoding": "jsonParsed"},
            ])
        except RuntimeError as e:
            accounts = {"value": []}
            tokens_note = ("SPL token list unavailable from the public RPC "
                           f"endpoints tried ({e}). SOL balance below is live.")
        holdings = []
        for acc in (accounts or {}).get("value", []):
            info = acc.get("account", {}).get("data", {}).get("parsed", {}).get("info", {})
            amount = info.get("tokenAmount", {})
            ui = num(amount.get("uiAmount"))
            if ui <= 0:
                continue
            holdings.append({
                "mint": info.get("mint"),
                "decimals": amount.get("decimals"),
                "amount": ui,
            })
        # Price the top holdings (by amount order is not value order, so price
        # up to 25 mints, then rank by USD value).
        priced = []
        mints = [h["mint"] for h in holdings[:25]]
        prices = {}
        if mints:
            try:
                data = gt_get("/networks/solana/tokens/multi/" + ",".join(mints))
                for t in data.get("data", []):
                    a = t.get("attributes", {})
                    prices[a.get("address")] = {
                        "symbol": a.get("symbol"),
                        "name": a.get("name"),
                        "price_usd": num(a.get("price_usd")),
                    }
            except RuntimeError:
                prices = {}
        for h in holdings:
            p = prices.get(h["mint"], {})
            price = p.get("price_usd")
            priced.append({
                **h,
                "symbol": p.get("symbol"),
                "name": p.get("name"),
                "price_usd": price,
                "value_usd": (price * h["amount"]) if price else None,
            })
        priced.sort(key=lambda h: num(h.get("value_usd")), reverse=True)
        total_tokens_usd = sum(num(h.get("value_usd")) for h in priced)
        sol = get_sol_price()
        return {
            "address": address,
            "sol_balance": sol_balance,
            "sol_price_usd": sol["price_usd"],
            "sol_value_usd": sol_balance * sol["price_usd"],
            "tokens": priced[:15],
            "tokens_total_value_usd": total_tokens_usd,
            "tokens_unpriced": sum(1 for h in priced if h.get("value_usd") is None),
            "tokens_note": tokens_note,
            "estimated_total_usd": sol_balance * sol["price_usd"] + total_tokens_usd,
        }
    return cached(f"wallet:{address}", CACHE_TTL["wallet"], load)


# ---------------------------------------------------------------- overview + recap

def get_overview():
    def load():
        trending = get_trending_pools()
        new = get_new_pools()
        return {
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "sol": get_sol_price(),
            "global": get_global(),
            "trending_pools": trending[:15],
            "new_pools": new[:15],
            "survival": survival_stats(new),
            "categories": get_categories(),
            "trending_coins": get_trending_coins()[:10],
            "rwa": get_rwa_markets(),
            "api_key_configured": bool(API_KEY),
        }
    return cached("overview", CACHE_TTL["overview"], load)


def build_recap():
    """Auto-written daily market recap from the live overview data.

    Returns {"text": ..., "thread": [...]} — a readable recap plus an
    X-thread version. Every figure comes from the fetched data; the text
    says so and never invents a number.
    """
    ov = get_overview()
    sol = ov["sol"]
    surv = ov["survival"]
    cats = ov["categories"]
    pools = ov["trending_pools"]
    new = ov["new_pools"]
    rwa = ov["rwa"]

    gainers = sorted([p for p in pools if p["price_change_24h"] > 0],
                     key=lambda p: -p["price_change_24h"])[:3]
    losers = sorted([p for p in pools if p["price_change_24h"] < 0],
                    key=lambda p: p["price_change_24h"])[:3]
    top_cat = max(cats, key=lambda c: c["market_cap_change_24h_pct"]) if cats else None
    bot_cat = min(cats, key=lambda c: c["market_cap_change_24h_pct"]) if cats else None
    top_vol = max(pools, key=lambda p: p["volume_24h_usd"]) if pools else None
    date_s = time.strftime("%d %b %Y", time.gmtime())

    lines = [
        f"Solana Long Tail — daily recap, {date_s} (data: CoinGecko API).",
        "",
        f"SOL is {fmt_usd(sol['price_usd'])} ({pct(sol['change_24h_pct'])} 24h). "
        f"Global crypto market cap {fmt_usd(ov['global']['total_market_cap_usd'])}.",
        "",
        f"New pools: {surv['sampled_pools']} sampled from the latest Solana launches. "
        f"{surv['overall']['alive_10k']}% still hold over $10k in reserve; "
        f"{surv['overall']['alive_1k']}% hold over $1k. "
        f"Median reserve in the sample: {fmt_usd(surv['overall']['median_reserve_usd'])}.",
    ]
    if gainers:
        lines.append("")
        lines.append("Biggest trending-pool gainers (24h): " + "; ".join(
            f"{g['base_symbol']} {pct(g['price_change_24h'])} "
            f"(vol {fmt_usd(g['volume_24h_usd'])}, {g['dex']})" for g in gainers) + ".")
    if losers:
        lines.append("Biggest trending-pool losers (24h): " + "; ".join(
            f"{g['base_symbol']} {pct(g['price_change_24h'])}" for g in losers) + ".")
    if top_vol:
        lines.append("")
        lines.append(f"Most traded trending pool: {top_vol['name']} on {top_vol['dex']} — "
                     f"{fmt_usd(top_vol['volume_24h_usd'])} volume in 24h, "
                     f"{int(top_vol['txns_24h']):,} transactions.")
    if top_cat and bot_cat:
        lines.append("")
        lines.append(f"Narrative rotation: {top_cat['name']} leads the tracked Solana "
                     f"narratives at {pct(top_cat['market_cap_change_24h_pct'])} (24h), "
                     f"while {bot_cat['name']} lags at "
                     f"{pct(bot_cat['market_cap_change_24h_pct'])}.")
    if rwa.get("coins"):
        top_rwa = max(rwa["coins"], key=lambda c: c["change_24h_pct"])
        lines.append("")
        lines.append(f"Tokenized / RWA ({rwa['category']['name']}): top mover "
                     f"{top_rwa['name']} ({top_rwa['symbol']}) "
                     f"{pct(top_rwa['change_24h_pct'])} at {fmt_usd(top_rwa['price_usd'])}.")
    lines.append("")
    lines.append("Method: figures are computed live from CoinGecko API "
                 "(GeckoTerminal onchain pools + CoinGecko markets/categories) "
                 "by Solana Long Tail Radar. Not financial advice.")

    text = "\n".join(lines)

    # X thread: split the recap into <=280-char posts, sentence-aware.
    thread = ["🧵 Solana Long Tail — daily recap " + date_s
              + f"\n\nSOL {fmt_usd(sol['price_usd'])} ({pct(sol['change_24h_pct'])} 24h). "
              + f"{surv['sampled_pools']} new pools sampled; "
              + f"{surv['overall']['alive_10k']}% still hold $10k+ reserve. "
              + "Data: @coingecko API. 👇"]
    chunks = []
    body = " ".join(l for l in lines[2:] if l.strip())
    for sentence in body.split(". "):
        sentence = sentence.strip()
        if not sentence:
            continue
        if not sentence.endswith("."):
            sentence += "."
        if chunks and len(chunks[-1]) + 1 + len(sentence) <= 270:
            chunks[-1] += " " + sentence
        else:
            chunks.append(sentence)
    thread.extend(chunks)
    thread.append("Full dashboard + methodology: Solana Long Tail Radar. "
                  "Built for the Long Tail hackathon with @coingecko_api data. /end")
    return {"text": text, "thread": thread, "generated_at": ov["generated_at"]}


# ---------------------------------------------------------------- HTTP server

class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=APP_DIR, **kwargs)

    def log_message(self, fmt, *args):  # keep stdout clean
        sys.stderr.write("[%s] %s\n" % (time.strftime("%H:%M:%S"), fmt % args))

    def _send_json(self, obj, status=200):
        body = json.dumps(obj, indent=2).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def _send_error_json(self, status, message):
        self._send_json({"error": message}, status=status)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        query = urllib.parse.parse_qs(parsed.query)

        try:
            if path == "/api/health":
                return self._send_json({
                    "ok": True,
                    "api_key_configured": bool(API_KEY),
                    "api_key_type": API_KEY_TYPE if API_KEY else None,
                    "time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                })
            if path == "/api/overview":
                return self._send_json(get_overview())
            if path == "/api/pools/trending":
                page = int(query.get("page", ["1"])[0])
                return self._send_json({"pools": get_trending_pools(page)})
            if path == "/api/pools/new":
                pools = get_new_pools()
                return self._send_json({"pools": pools, "survival": survival_stats(pools)})
            if path.startswith("/api/pools/"):
                address = path.split("/api/pools/")[1].strip("/")
                if not address:
                    return self._send_error_json(400, "pool address required")
                return self._send_json(get_pool_detail(address))
            if path == "/api/categories":
                return self._send_json({"categories": get_categories()})
            if path == "/api/rwa":
                return self._send_json(get_rwa_markets())
            if path == "/api/wallet":
                address = (query.get("address", [""])[0] or "").strip()
                if not address:
                    return self._send_error_json(400, "query param ?address=<solana address> required")
                return self._send_json(get_wallet(address))
            if path == "/api/recap":
                fmt = (query.get("format", ["json"])[0] or "json").lower()
                recap = cached("recap", CACHE_TTL["recap"], build_recap)
                if fmt == "text":
                    body = recap["text"].encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "text/plain; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                return self._send_json(recap)
        except ValueError as e:
            return self._send_error_json(400, str(e))
        except RuntimeError as e:
            return self._send_error_json(502, str(e))
        except Exception as e:  # noqa: BLE001 - never crash the server on a bad request
            return self._send_error_json(500, f"unexpected error: {e}")

        # Static files (index.html, styles.css, app.js) from ./app
        if path == "/":
            self.path = "/index.html"
        return super().do_GET()


def main():
    import argparse
    ap = argparse.ArgumentParser(description="Solana Long Tail Radar server")
    ap.add_argument("--host", default=DEFAULT_HOST)
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    args = ap.parse_args()

    print("Solana Long Tail Radar — Analytics, Data & Media track")
    print(f"Serving http://{args.host}:{args.port}/  (app dir: {APP_DIR})")
    print(f"CoinGecko API key configured: {bool(API_KEY)}"
          + (f" ({API_KEY_TYPE})" if API_KEY else " — running keyless, all features work"))
    print("Press Ctrl+C to stop.")
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping.")


if __name__ == "__main__":
    main()
