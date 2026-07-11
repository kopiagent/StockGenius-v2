/**
 * StockGenius v2 — Frontend App Module
 * Uses LOCAL backend API at /api/v1 (relative paths, no external dependencies)
 */

const $ = (id) => document.getElementById(id);

const state = {
  stocks: [],
  currentSymbol: null,
  radar: null,
  kline: null,
};

const fmt = new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 2 });

function setStatus(text) {
  const el = $("status");
  if (el) el.textContent = text;
}

function displayValue(value, suffix = "") {
  if (value === null || value === undefined || Number.isNaN(value)) return "暂无";
  if (typeof value === "number") return `${fmt.format(value)}${suffix}`;
  return `${value}${suffix}`;
}

function formatPrice(value, currency = "USD") {
  if (value === null || value === undefined) return "--";
  return `${currency} ${fmt.format(value)}`;
}

function formatMC(v) {
  if (!v) return "N/A";
  if (v > 1e12) return "$" + (v / 1e12).toFixed(2) + "T";
  if (v > 1e9) return "$" + (v / 1e9).toFixed(1) + "B";
  if (v > 1e6) return "$" + (v / 1e6).toFixed(0) + "M";
  return "$" + v;
}

// ═══════════════════════════════════════════════════════
// API — uses relative paths (served by same FastAPI backend)
// ═══════════════════════════════════════════════════════
const API_BASE = "/api/v1";

async function api(path) {
  const response = await fetch(API_BASE + path);
  if (!response.ok) {
    const detail = await response.json().catch(() => ({}));
    throw new Error(detail.detail || `请求失败：${response.status}`);
  }
  return response.json();
}

// ═══════════════════════════════════════════════════════
// Rendering
// ═══════════════════════════════════════════════════════

function renderStockGrid(stocks) {
  const grid = $("stockGrid");
  if (!grid) return;
  grid.innerHTML = stocks
    .map(
      (stock) => `
    <article class="stock-card" data-symbol="${stock.symbol}" tabindex="0">
      <strong>${stock.symbol}</strong>
      <span>${stock.cn || stock.name || ""}</span>
      <span>${stock.name || ""}</span>
    </article>`
    )
    .join("");

  document.querySelectorAll(".stock-card").forEach((card) => {
    card.addEventListener("click", () => loadStock(card.dataset.symbol));
    card.addEventListener("keydown", (event) => {
      if (event.key === "Enter") loadStock(card.dataset.symbol);
    });
  });
}

function renderSuggestions(results) {
  const el = $("suggestions");
  if (!el) return;
  el.innerHTML = results
    .slice(0, 10)
    .map(
      (stock) =>
        `<button class="chip" data-symbol="${stock.symbol}">${stock.symbol} · ${stock.cn || stock.name || ""}</button>`
    )
    .join("");
  document.querySelectorAll(".chip").forEach((chip) => {
    chip.addEventListener("click", () => loadStock(chip.dataset.symbol));
  });
}

function renderKline(candles) {
  const container = $("klineChart");
  if (!container) return;
  container.innerHTML = "";
  if (!candles || !candles.length) {
    container.innerHTML = '<div class="empty">暂无K线数据</div>';
    return;
  }
  state.kline = LightweightCharts.createChart(container, {
    width: container.clientWidth,
    height: container.clientHeight || 320,
    layout: { background: { color: "#fffdf9" }, textColor: "#5a3e1b" },
    grid: {
      vertLines: { color: "#f0e5d5" },
      horzLines: { color: "#f0e5d5" },
    },
    rightPriceScale: { borderColor: "#eadcc8" },
    timeScale: { borderColor: "#eadcc8" },
  });
  const candleSeries = state.kline.addCandlestickSeries({
    upColor: "#2E7D32",
    downColor: "#C62828",
    borderVisible: false,
    wickUpColor: "#2E7D32",
    wickDownColor: "#C62828",
  });
  candleSeries.setData(
    candles
      .filter((c) => c.o && c.h && c.l && c.c)
      .map((c) => {
        let t = c.t;
        if (t && t.includes("/")) {
          const parts = t.split("/");
          t =
            (parts[0] && parts[0].length === 4 ? parts[0] : "2025") +
            "-" +
            (parts[1] || "01").padStart(2, "0") +
            "-" +
            (parts[2] || "01").padStart(2, "0");
        }
        if (t && t.includes("T")) t = t.split("T")[0];
        return { time: t, open: c.o, high: c.h, low: c.l, close: c.c };
      })
  );
  state.kline.timeScale().fitContent();
}

function renderRadar(scores) {
  const ctx = $("radarChart");
  if (!ctx) return;
  if (state.radar) state.radar.destroy();
  const labels = Object.keys(scores);
  const values = Object.values(scores).map((v) =>
    typeof v === "number" ? v : 0
  );
  if (!labels.length) return;
  state.radar = new Chart(ctx, {
    type: "radar",
    data: {
      labels,
      datasets: [
        {
          label: "评分",
          data: values,
          fill: true,
          backgroundColor: "rgba(201, 169, 110, 0.25)",
          borderColor: "#c9a96e",
          pointBackgroundColor: "#5a3e1b",
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      scales: {
        r: {
          min: 0,
          max: 100,
          ticks: { stepSize: 20, color: "#7b6a58" },
          grid: { color: "#eadcc8" },
          angleLines: { color: "#eadcc8" },
          pointLabels: { color: "#5a3e1b", font: { size: 13 } },
        },
      },
      plugins: { legend: { display: false } },
    },
  });
}

function renderAnalysis(dimensions) {
  const grid = $("analysisGrid");
  if (!grid || !dimensions) return;
  const order = ["price_trend", "valuation", "earnings", "momentum", "news", "overall"];
  grid.innerHTML = order
    .map((key) => {
      const item = dimensions[key];
      if (!item) return "";
      const rows = Object.entries(item.items || {})
        .map(([label, value]) => {
          return `<div class="metric-row"><span>${label}</span><strong>${displayValue(value)}</strong></div>`;
        })
        .join("");
      return `<article class="metric-card"><h3>${item.title || key}<small>${displayValue(item.score)}分</small></h3>${rows}</article>`;
    })
    .join("");
}

function renderNews(articles) {
  const el = $("newsList");
  if (!el) return;
  if (!articles || !articles.length) {
    el.innerHTML = '<div class="empty">暂无可用新闻</div>';
    return;
  }
  el.innerHTML = articles
    .map(
      (article) => `
    <a class="news-item" href="${article.link || "#"}" target="_blank" rel="noreferrer">
      <strong>${article.title}</strong>
      <span>${article.publisher || "未知来源"} · ${article.time || "时间暂无"}</span>
    </a>`
    )
    .join("");
}

function renderDetail(stock, analysis) {
  // stock = quote data, analysis = full analysis report
  $("stockTitle").textContent = `${stock.symbol} · ${stock.longName || stock.name || ""}`;
  const fund = stock._fund || {};
  $("stockMeta").textContent = `${fund.exchange || "交易所暂无"} · ${fund.sector || ""} · ${fund.industry || ""}`;
  $("price").textContent = formatPrice(stock.price, stock.currency);
  const chg = stock.pct || stock.change_pct || stock.change || 0;
  $("change").textContent = `${chg >= 0 ? "+" : ""}${chg.toFixed(2)}%`;
  $("change").className = "change " + (chg >= 0 ? "up" : "down");

  const scores = analysis.scores || {};
  $("overallScore").textContent = displayValue(
    scores.composite != null ? scores.composite.toFixed(0) : scores["综合评分"]
  );
  $("recommendation").textContent = scores.verdict || analysis.recommendation || "--";
  $("marketCap").textContent = fund.marketCap && fund.marketCap !== 'N/A' ? formatMC(fund.marketCap) : '--';

  renderKline(stock.candles || []);

  // Build radar scores from analysis
  const radarScores = {};
  if (scores.dimensions) {
    Object.entries(scores.dimensions).forEach(([k, v]) => {
      radarScores[k] = typeof v === "object" ? v.score : v;
    });
  } else if (analysis.dimensions) {
    Object.entries(analysis.dimensions).forEach(([k, v]) => {
      if (v && v.score != null) radarScores[v.title || k] = v.score;
    });
  }
  renderRadar(radarScores);

  renderAnalysis(analysis.dimensions || {});

  const news = analysis.dimensions?.news?.articles || [];
  renderNews(news);
}

// ═══════════════════════════════════════════════════════
// Data Loading — LOCAL API endpoints
// ═══════════════════════════════════════════════════════

async function loadScreener() {
  setStatus("加载选股器...");
  try {
    const data = await api("/screener?sort=pct");
    state.stocks = data.stocks || [];
    renderStockGrid(state.stocks.slice(0, 100));
    renderSuggestions(state.stocks.slice(0, 10));
    setStatus(`已加载 ${data.total || state.stocks.length} 只美股`);
  } catch (error) {
    setStatus(error.message);
  }
}

async function loadWatchlist() {
  try {
    const data = await api("/market-overview");
    const stocks = data.watchlist || [];
    renderStockGrid(stocks);
    renderSuggestions(stocks.slice(0, 10));
    setStatus(`关注列表 ${stocks.length} 只`);
  } catch (error) {
    setStatus(error.message);
  }
}

function bindEvents() {
  const searchBtn = $("searchButton");
  const searchInput = $("searchInput");
  const backBtn = $("backButton");

  if (searchBtn) searchBtn.addEventListener("click", () => runSearch(true));
  if (searchInput) {
    searchInput.addEventListener("input", debounce(() => runSearch(false), 180));
    searchInput.addEventListener("keydown", (event) => {
      if (event.key === "Enter") runSearch(true);
    });
  }
  if (backBtn) {
    backBtn.addEventListener("click", () => {
      $("detail").classList.remove("active");
      const searchPanel = $("searchPanel");
      if (searchPanel) searchPanel.style.display = "block";
      const overviewSection = $("overviewSection");
      if (overviewSection) overviewSection.style.display = "block";
      window.scrollTo({ top: 0, behavior: "smooth" });
    });
  }
}

async function runSearch(openFirst = false) {
  const q = $("searchInput").value.trim().toUpperCase();
  if (!q) return;
  const el = $("suggestions");
  if (el) el.innerHTML = `<button class="chip" data-symbol="${q}" onclick="loadStock('${q}')">${q}</button>`;
  if (openFirst) loadStock(q);
}

async function loadStock(symbol) {
  symbol = symbol.toUpperCase();
  state.currentSymbol = symbol;

  const detail = $("detail");
  if (detail) {
    detail.classList.add("active");
    detail.style.display = "block";
  }
  const searchPanel = $("searchPanel");
  if (searchPanel) searchPanel.style.display = "none";
  const overviewSection = $("overviewSection");
  if (overviewSection) overviewSection.style.display = "none";
  const screenerSection = $("screenerSection");
  if (screenerSection) screenerSection.style.display = "none";

  const analysisGrid = $("analysisGrid");
  if (analysisGrid) analysisGrid.innerHTML = '<div class="empty">正在加载实时数据...</div>';
  setStatus(`加载 ${symbol}`);
  window.scrollTo({ top: 0, behavior: "smooth" });

  try {
    const [quoteRes, fundRes, analysisRes] = await Promise.all([
      api(`/quote/${encodeURIComponent(symbol)}`),
      api(`/fundamentals/${encodeURIComponent(symbol)}`).catch(() => ({})),
      api(`/ai-analysis/${encodeURIComponent(symbol)}`).catch(() => ({
        scores: {},
        dimensions: {},
        agents: {},
      })),
    ]);
    quoteRes._fund = fundRes;
    renderDetail(quoteRes, analysisRes);
    setStatus(`${symbol} 已更新`);
  } catch (error) {
    setStatus(error.message);
    if (analysisGrid) analysisGrid.innerHTML = `<div class="empty">${error.message}</div>`;
  }
}

function debounce(fn, wait) {
  let timer = null;
  return (...args) => {
    clearTimeout(timer);
    timer = setTimeout(() => fn(...args), wait);
  };
}

window.addEventListener(
  "resize",
  debounce(() => {
    if (state.kline) {
      const container = $("klineChart");
      if (container) {
        state.kline.applyOptions({
          width: container.clientWidth,
          height: container.clientHeight || 320,
        });
      }
    }
  }, 120)
);

// Make loadStock globally accessible for onclick handlers
window.loadStock = loadStock;

// Init
bindEvents();
loadWatchlist();
