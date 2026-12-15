/* Solana Long Tail Radar — frontend.
   All data comes from this server's /api/* endpoints (which proxy CoinGecko
   API + GeckoTerminal + public Solana RPC). No keys in the browser. */
"use strict";

const $ = (sel) => document.querySelector(sel);

function fmtUsd(x) {
  if (x == null || isNaN(x)) return "—";
  if (x >= 1e9) return "$" + (x / 1e9).toFixed(2) + "B";
  if (x >= 1e6) return "$" + (x / 1e6).toFixed(2) + "M";
  if (x >= 1e3) return "$" + (x / 1e3).toFixed(1) + "K";
  if (x >= 1) return "$" + x.toLocaleString(undefined, { maximumFractionDigits: 2 });
  if (x > 0) return "$" + x.toPrecision(3);
  return "$0";
}

function fmtPct(x) {
  if (x == null || isNaN(x)) return "—";
  const cls = x >= 0 ? "up" : "down";
  const sign = x >= 0 ? "+" : "";
  return `<span class="${cls}">${sign}${x.toFixed(2)}%</span>`;
}

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
}

async function api(path) {
  const res = await fetch(path);
  const body = await res.json();
  if (!res.ok) throw new Error(body.error || `HTTP ${res.status}`);
  return body;
}

/* ---------------- trending pools ---------------- */

function poolRow(p, clickable) {
  return `<tr class="${clickable ? "clickable" : ""}" ${clickable ? `data-address="${esc(p.address)}" data-name="${esc(p.name)}"` : ""}>
    <td><strong>${esc(p.base_symbol)}</strong> <span class="muted">${esc(p.name || "")}</span></td>
    <td>${esc(p.dex)}</td>
    <td class="num">${fmtUsd(p.price_usd)}</td>
    <td class="num">${fmtPct(p.price_change_24h)}</td>
    <td class="num">${fmtUsd(p.volume_24h_usd)}</td>
    <td class="num">${fmtUsd(p.reserve_usd)}</td>
    <td class="num">${Math.round(p.txns_24h || 0).toLocaleString()}</td>
    <td>${esc(p.age)}</td>
  </tr>`;
}

/* ---------------- charts ---------------- */

let poolChart = null;
let narrativeChart = null;

function drawPoolChart(pool, candles) {
  const ctx = document.getElementById("poolChart");
  const labels = candles.map((c) => new Date(c.time * 1000).toLocaleDateString());
  const closes = candles.map((c) => c.close);
  if (poolChart) poolChart.destroy();
  poolChart = new Chart(ctx, {
    type: "line",
    data: { labels, datasets: [{
      label: `${pool.name} — close (USD)`,
      data: closes, borderColor: "#14f195", backgroundColor: "rgba(20,241,149,0.08)",
      fill: true, tension: 0.2, pointRadius: 0,
    }] },
    options: {
      responsive: true,
      plugins: { legend: { labels: { color: "#e6e9f0" } } },
      scales: {
        x: { ticks: { color: "#9aa3b5" }, grid: { color: "#232a3a" } },
        y: { ticks: { color: "#9aa3b5" }, grid: { color: "#232a3a" } },
      },
    },
  });
  document.getElementById("poolDetailHint").textContent =
    `${pool.name} on ${pool.dex} — ${fmtUsd(pool.price_usd)} (${fmtPct(pool.price_change_24h)} 24h), ` +
    `liquidity ${fmtUsd(pool.reserve_usd)}, volume 24h ${fmtUsd(pool.volume_24h_usd)}. ` +
    `Chart: daily closes, last ${candles.length} days. Source: GeckoTerminal.`;
}

async function loadPoolDetail(address, name) {
  const hint = document.getElementById("poolDetailHint");
  hint.textContent = `Loading ${name}…`;
  try {
    const detail = await api(`/api/pools/${encodeURIComponent(address)}`);
    if (!detail.ohlcv_30d || detail.ohlcv_30d.length === 0) {
      hint.textContent = `${name}: no OHLCV history returned for this pool.`;
      return;
    }
    drawPoolChart(detail.pool, detail.ohlcv_30d);
  } catch (e) {
    hint.textContent = `Could not load ${name}: ${e.message}`;
  }
}

function drawNarrativeChart(categories) {
  const ctx = document.getElementById("narrativeChart");
  const sorted = [...categories].sort((a, b) => b.market_cap_change_24h_pct - a.market_cap_change_24h_pct);
  if (narrativeChart) narrativeChart.destroy();
  narrativeChart = new Chart(ctx, {
    type: "bar",
    data: {
      labels: sorted.map((c) => c.name),
      datasets: [{
        label: "Market-cap change 24h (%)",
        data: sorted.map((c) => +c.market_cap_change_24h_pct.toFixed(2)),
        backgroundColor: sorted.map((c) => c.market_cap_change_24h_pct >= 0 ? "#14f195" : "#ff5c7a"),
      }],
    },
    options: {
      responsive: true,
      plugins: { legend: { display: false } },
      scales: {
        x: { ticks: { color: "#9aa3b5" }, grid: { color: "#232a3a" } },
        y: { ticks: { color: "#9aa3b5" }, grid: { color: "#232a3a" } },
      },
    },
  });
}

/* ---------------- overview ---------------- */

async function loadOverview() {
  const errBox = $("#error");
  errBox.classList.add("hidden");
  try {
    const ov = await api("/api/overview");

    $("#statSol").textContent = fmtUsd(ov.sol.price_usd);
    $("#statSolChg").innerHTML = fmtPct(ov.sol.change_24h_pct) + " · 24h";
    $("#statGlobal").textContent = fmtUsd(ov.global.total_market_cap_usd);
    $("#statGlobalVol").textContent = "Vol 24h " + fmtUsd(ov.global.total_volume_24h_usd);
    $("#statNew").textContent = String(ov.survival.sampled_pools);
    $("#statSurvival").innerHTML =
      `${ov.survival.overall.alive_10k ?? "—"}% still hold $10k+ reserve`;
    $("#statTrending").textContent = String(ov.trending_pools.length);
    $("#updated").textContent = "Updated " + new Date(ov.generated_at).toLocaleTimeString();

    $("#trendingTable tbody").innerHTML =
      ov.trending_pools.map((p) => poolRow(p, true)).join("") ||
      `<tr><td colspan="8">No trending pools returned.</td></tr>`;
    document.querySelectorAll("#trendingTable tr.clickable").forEach((row) => {
      row.addEventListener("click", () => loadPoolDetail(row.dataset.address, row.dataset.name));
    });

    const surv = ov.survival;
    const order = ["<1h", "1-6h", "6-24h", "24h+"];
    $("#survivalTable tbody").innerHTML = order.map((k) => {
      const b = surv.by_age[k];
      return `<tr><td>${k}</td><td class="num">${b.n}</td>
        <td class="num">${b.alive_1k == null ? "—" : b.alive_1k + "%"}</td>
        <td class="num">${b.alive_10k == null ? "—" : b.alive_10k + "%"}</td>
        <td class="num">${fmtUsd(b.median_reserve_usd)}</td></tr>`;
    }).join("");
    $("#survivalMethod").textContent = surv.method;
    $("#topDexes").textContent = surv.top_dexes.map(([d, n]) => `${d} (${n})`).join(", ") || "—";

    $("#newTable tbody").innerHTML =
      ov.new_pools.map((p) => `<tr>
        <td><strong>${esc(p.base_symbol)}</strong> <span class="muted">${esc(p.name || "")}</span></td>
        <td>${esc(p.dex)}</td><td class="num">${fmtUsd(p.price_usd)}</td>
        <td class="num">${fmtPct(p.price_change_24h)}</td>
        <td class="num">${fmtUsd(p.reserve_usd)}</td><td class="num">${fmtUsd(p.fdv_usd)}</td>
        <td>${esc(p.age)}</td></tr>`).join("") ||
      `<tr><td colspan="7">No new pools returned.</td></tr>`;

    drawNarrativeChart(ov.categories);
    $("#categoryTable tbody").innerHTML = ov.categories.map((c) => `<tr>
      <td>${esc(c.name)}</td><td class="num">${fmtUsd(c.market_cap_usd)}</td>
      <td class="num">${fmtPct(c.market_cap_change_24h_pct)}</td>
      <td class="num">${fmtUsd(c.volume_24h_usd)}</td></tr>`).join("");

    const rwa = ov.rwa;
    $("#rwaCategory").textContent = rwa.category
      ? `category “${rwa.category.name}” (${rwa.category.id})`
      : (rwa.note || "category not found");
    $("#rwaTable tbody").innerHTML = (rwa.coins || []).map((c) => `<tr>
      <td><strong>${esc(c.symbol)}</strong> <span class="muted">${esc(c.name)}</span></td>
      <td class="num">${fmtUsd(c.price_usd)}</td><td class="num">${fmtPct(c.change_24h_pct)}</td>
      <td class="num">${fmtUsd(c.market_cap_usd)}</td><td class="num">${fmtUsd(c.volume_24h_usd)}</td></tr>`).join("") ||
      `<tr><td colspan="5">${esc(rwa.note || "No RWA coins returned.")}</td></tr>`;

    $("#trendingCoins").innerHTML = ov.trending_coins.map((c) => `<li>
      ${c.thumb ? `<img src="${esc(c.thumb)}" alt="">` : ""}<strong>${esc(c.name)}</strong> (${esc(c.symbol)})
      ${c.market_cap_rank ? `· rank #${c.market_cap_rank}` : ""} · ${fmtUsd(c.price_usd)}
      ${c.change_24h_pct ? fmtPct(c.change_24h_pct) : ""}</li>`).join("");
  } catch (e) {
    errBox.textContent = "Could not load live data: " + e.message +
      " — the CoinGecko API or network may be unreachable. Try Refresh in a minute.";
    errBox.classList.remove("hidden");
  }
}

/* ---------------- wallet ---------------- */

async function checkWallet(address) {
  const box = $("#walletResult");
  box.innerHTML = `<p class="muted">Looking up ${esc(address)}…</p>`;
  try {
    const w = await api(`/api/wallet?address=${encodeURIComponent(address)}`);
    const rows = w.tokens.map((t) => `<tr>
      <td><strong>${esc(t.symbol || "—")}</strong> <span class="muted">${esc(t.name || t.mint.slice(0, 8) + "…")}</span></td>
      <td class="num">${Number(t.amount).toLocaleString(undefined, { maximumFractionDigits: 4 })}</td>
      <td class="num">${t.price_usd == null ? "no live price" : fmtUsd(t.price_usd)}</td>
      <td class="num">${t.value_usd == null ? "—" : fmtUsd(t.value_usd)}</td></tr>`).join("");
    box.innerHTML = `
      <p class="wallet-summary">SOL balance: <strong>${w.sol_balance.toLocaleString(undefined, { maximumFractionDigits: 4 })} SOL</strong>
        (${fmtUsd(w.sol_value_usd)}) · Tokens: ${fmtUsd(w.tokens_total_value_usd)}
        ${w.tokens_unpriced ? `· ${w.tokens_unpriced} holding(s) without a live price` : ""}<br>
        Estimated total: <strong>${fmtUsd(w.estimated_total_usd)}</strong>
        <span class="muted">(SOL at ${fmtUsd(w.sol_price_usd)}; token prices via GeckoTerminal)</span>
        ${w.tokens_note ? `<p class="muted">${esc(w.tokens_note)}</p>` : ""}</p>
      ${rows ? `<div class="table-wrap"><table>
        <thead><tr><th>Token</th><th class="num">Amount</th><th class="num">Price</th><th class="num">Value</th></tr></thead>
        <tbody>${rows}</tbody></table></div>`
        : `<p class="muted">No SPL token holdings found for this address.</p>`}`;
  } catch (e) {
    box.innerHTML = `<p class="error" style="margin-top:0">Wallet lookup failed: ${esc(e.message)}</p>`;
  }
}

/* ---------------- recap ---------------- */

let lastRecap = null;

async function generateRecap() {
  const pre = $("#recapText");
  pre.textContent = "Generating from live data…";
  try {
    lastRecap = await api("/api/recap");
    pre.textContent = lastRecap.text;
    $("#copyRecapBtn").disabled = false;
    $("#copyThreadBtn").disabled = false;
  } catch (e) {
    pre.textContent = "Recap failed: " + e.message;
  }
}

async function copyText(text, btn) {
  try {
    await navigator.clipboard.writeText(text);
    const old = btn.textContent;
    btn.textContent = "Copied ✓";
    setTimeout(() => { btn.textContent = old; }, 1500);
  } catch {
    btn.textContent = "Copy failed — select manually";
  }
}

/* ---------------- boot ---------------- */

document.getElementById("refreshBtn").addEventListener("click", loadOverview);
document.getElementById("walletForm").addEventListener("submit", (ev) => {
  ev.preventDefault();
  const addr = document.getElementById("walletInput").value.trim();
  if (addr) checkWallet(addr);
});
document.getElementById("recapBtn").addEventListener("click", generateRecap);
document.getElementById("copyRecapBtn").addEventListener("click", (ev) => {
  if (lastRecap) copyText(lastRecap.text, ev.currentTarget);
});
document.getElementById("copyThreadBtn").addEventListener("click", (ev) => {
  if (lastRecap) copyText(lastRecap.thread.join("\n\n"), ev.currentTarget);
});

loadOverview();
