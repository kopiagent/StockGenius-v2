// Auto-detect base path for sub-path deployment
const BASE_PATH = window.location.pathname.replace(/\/[^/]*$/, '').replace(/\/$/, '') || '';

// Universal stock data service
const UNIVERSAL_API = 'https://66.42.53.142/stock-api';

function apiUrl(path) {
    return BASE_PATH + path;
}

function universalUrl(path) {
    return UNIVERSAL_API + path;
}
const $ = (id) => document.getElementById(id);

const state = {
  stocks: [],
  currentSymbol: null,
  radar: null,
  kline: null,
};

const fmt = new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 2 });

function setStatus(text) {
  $("status").textContent = text;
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

function renderStockGrid(stocks) {
  $("stockGrid").innerHTML = stocks.map((stock) => `
    <article class="stock-card" data-symbol="${stock.symbol}" tabindex="0">
      <strong>${stock.symbol}</strong>
      <span>${stock.cn}</span>
      <span>${stock.name}</span>
    </article>
  `).join("");

  document.querySelectorAll(".stock-card").forEach((card) => {
    card.addEventListener("click", () => loadStock(card.dataset.symbol));
    card.addEventListener("keydown", (event) => {
      if (event.key === "Enter") loadStock(card.dataset.symbol);
    });
  });
}

function renderSuggestions(results) {
  $("suggestions").innerHTML = results.slice(0, 10).map((stock) => `
    <button class="chip" data-symbol="${stock.symbol}">${stock.symbol} · ${stock.cn}</button>
  `).join("");
  document.querySelectorAll(".chip").forEach((chip) => {
    chip.addEventListener("click", () => loadStock(chip.dataset.symbol));
  });
}

async function api(path) {
  const response = await fetch(apiUrl(path));
  if (!response.ok) {
    const detail = await response.json().catch(() => ({}));
    throw new Error(detail.detail || `请求失败：${response.status}`);
  }
  return response.json();
}

async function init() {
  try {
    setStatus("加载全美股列表");
    const response = await fetch(universalUrl("/api/stocks?limit=500"));
    const data = await response.json();
    state.stocks = data.results;
    renderStockGrid(state.stocks.slice(0, 100));
    renderSuggestions(state.stocks.slice(0, 10));
    bindEvents();
    setStatus(`已加载 ${data.count} 只美股`);
  } catch (error) {
    setStatus(error.message);
  }
}

function bindEvents() {
  $("searchButton").addEventListener("click", runSearch);
  $("searchInput").addEventListener("input", debounce(runSearch, 180));
  $("searchInput").addEventListener("keydown", (event) => {
    if (event.key === "Enter") runSearch(true);
  });
  $("backButton").addEventListener("click", () => {
    $("detail").hidden = true;
    $("stockGrid").classList.remove("collapsed");
    document.querySelector(".search-panel").hidden = false;
    window.scrollTo({ top: 0, behavior: "smooth" });
  });
}

async function runSearch(openFirst = false) {
  const q = $("searchInput").value.trim();
  try {
    const response = await fetch(universalUrl(`/api/search?q=${encodeURIComponent(q)}`));
    const data = await response.json();
    renderSuggestions(data.results);
    renderStockGrid(q ? data.results.slice(0, 100) : state.stocks.slice(0, 100));
    setStatus(data.results.length ? `找到 ${data.results.length} 个结果` : "没有匹配结果");
    if (openFirst === true && data.results.length) loadStock(data.results[0].symbol);
  } catch (error) {
    setStatus(error.message);
  }
}

async function loadStock(symbol) {
  state.currentSymbol = symbol;
  $("detail").hidden = false;
  // Collapse grid to horizontal scroll instead of hiding
  $("stockGrid").classList.add("collapsed");
  document.querySelector(".search-panel").hidden = true;
  $("analysisGrid").innerHTML = "";
  $("newsList").innerHTML = '<div class="empty">正在加载实时数据...</div>';
  setStatus(`加载 ${symbol}`);
  window.scrollTo({ top: 0, behavior: "smooth" });

  // Highlight selected stock in collapsed grid
  document.querySelectorAll(".stock-card").forEach((card) => {
    card.style.border = card.dataset.symbol === symbol
      ? "2px solid var(--gold)"
      : "1px solid var(--line)";
  });

  try {
    const [stockRes, analysisRes] = await Promise.all([
      fetch(universalUrl(`/api/stock/${encodeURIComponent(symbol)}`)),
      fetch(universalUrl(`/api/analysis/${encodeURIComponent(symbol)}`)),
    ]);
    const stock = await stockRes.json();
    const analysis = await analysisRes.json();
    renderDetail(stock, analysis);
    setStatus(`${symbol} 已更新`);
  } catch (error) {
    setStatus(error.message);
    $("newsList").innerHTML = `<div class="empty">${error.message}</div>`;
  }
}

function renderDetail(stock, analysis) {
  $("stockTitle").textContent = `${stock.symbol} · ${stock.name}`;
  $("stockMeta").textContent = `${stock.exchange || "交易所暂无"} · ${stock.sector || "行业暂无"} · ${stock.industry || "细分行业暂无"}`;
  $("price").textContent = formatPrice(stock.price, stock.currency);
  $("change").textContent = `${displayValue(stock.change)} (${displayValue(stock.change_pct, "%")})`;
  $("change").className = (stock.change || 0) >= 0 ? "up" : "down";
  $("updatedAt").textContent = `更新时间 ${stock.updated_at}`;
  $("overallScore").textContent = displayValue(analysis.scores["综合评分"]);
  $("recommendation").textContent = analysis.recommendation;
  $("marketCap").textContent = stock.market_cap_text;
  $("newsTone").textContent = analysis.dimensions.news.items["情绪判断"];
  renderKline(stock.candles);
  renderRadar(analysis.scores);
  renderAnalysis(analysis.dimensions);
  renderNews(analysis.dimensions.news.articles);
}

function renderKline(candles) {
  const container = $("klineChart");
  container.innerHTML = "";
  state.kline = LightweightCharts.createChart(container, {
    width: container.clientWidth,
    height: container.clientHeight,
    layout: { background: { color: "#fffdf9" }, textColor: "#5a3e1b" },
    grid: { vertLines: { color: "#f0e5d5" }, horzLines: { color: "#f0e5d5" } },
    rightPriceScale: { borderColor: "#eadcc8" },
    timeScale: { borderColor: "#eadcc8" },
  });
  const candleSeries = state.kline.addCandlestickSeries({
    upColor: "#087f5b",
    downColor: "#c92a2a",
    borderVisible: false,
    wickUpColor: "#087f5b",
    wickDownColor: "#c92a2a",
  });
  candleSeries.setData(candles.filter((c) => c.open && c.high && c.low && c.close));
  state.kline.timeScale().fitContent();
}

function renderRadar(scores) {
  const ctx = $("radarChart");
  if (state.radar) state.radar.destroy();
  const labels = Object.keys(scores);
  state.radar = new Chart(ctx, {
    type: "radar",
    data: {
      labels,
      datasets: [{
        label: "评分",
        data: labels.map((label) => scores[label]),
        fill: true,
        backgroundColor: "rgba(201, 169, 110, 0.25)",
        borderColor: "#c9a96e",
        pointBackgroundColor: "#5a3e1b",
      }],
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
  const order = ["price_trend", "valuation", "earnings", "momentum", "news", "overall"];
  $("analysisGrid").innerHTML = order.map((key) => {
    const item = dimensions[key];
    const rows = Object.entries(item.items).map(([label, value]) => {
      const suffix = label.includes("涨跌幅") || label.includes("增长") || label.includes("位置") || label.includes("成交量") || label.includes("EPS实际") ? "%" : "";
      return `<div class="metric-row"><span>${label}</span><strong>${displayValue(value, suffix)}</strong></div>`;
    }).join("");
    return `<article class="metric-card"><h3>${item.title}<small>${displayValue(item.score)}分</small></h3>${rows}</article>`;
  }).join("");
}

function renderNews(articles) {
  if (!articles || !articles.length) {
    $("newsList").innerHTML = '<div class="empty">暂无可用新闻。yfinance 有时会限制新闻源返回。</div>';
    return;
  }
  $("newsList").innerHTML = articles.map((article) => `
    <a class="news-item" href="${article.link || "#"}" target="_blank" rel="noreferrer">
      <strong>${article.title}</strong>
      <span>${article.publisher || "未知来源"} · ${article.time || "时间暂无"}</span>
    </a>
  `).join("");
}

function debounce(fn, wait) {
  let timer = null;
  return (...args) => {
    clearTimeout(timer);
    timer = setTimeout(() => fn(...args), wait);
  };
}

window.addEventListener("resize", debounce(() => {
  if (state.kline) {
    const container = $("klineChart");
    state.kline.applyOptions({ width: container.clientWidth, height: container.clientHeight });
  }
}, 120));

init();
