/* PriceLens 前端：调用本地 API，渲染 KPI / 推荐 / 图表 / 对比表 */

const PLATFORMS = {
  jd: { label: "京东", color: "#e5484d" },
  taobao: { label: "淘宝", color: "#f76b15" },
  pdd: { label: "拼多多", color: "#e93d82" },
};

const state = {
  data: null,
  sortKey: "price",
  sortDir: "asc",
  logOpen: false,
  loading: false,
};

const $ = (sel) => document.querySelector(sel);

/* ---------------- 格式化 ---------------- */
function esc(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function fmtPrice(value) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "—";
  const num = Number(value);
  const digits = Math.abs(num - Math.round(num)) < 0.005 ? 0 : 2;
  return "¥" + num.toLocaleString("zh-CN", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

function fmtNumber(value) {
  return Number(value || 0).toLocaleString("zh-CN");
}

function fmtSales(value) {
  const num = Number(value || 0);
  if (num >= 100000000) return (num / 100000000).toFixed(1).replace(/\.0$/, "") + "亿";
  if (num >= 10000) return (num / 10000).toFixed(1).replace(/\.0$/, "") + "万";
  return fmtNumber(num);
}

function fmtPct(value, digits = 1) {
  if (value === null || value === undefined) return "—";
  const num = Number(value);
  return (num > 0 ? "+" : "") + num.toFixed(digits) + "%";
}

function clip(text, length) {
  const str = String(text || "");
  return str.length > length ? str.slice(0, length) + "…" : str;
}

function fmtAxisPrice(value) {
  return "¥" + Math.round(Number(value)).toLocaleString("zh-CN");
}

function niceStep(span, target) {
  const rough = Math.max(span, 1) / Math.max(target, 1);
  const power = Math.pow(10, Math.floor(Math.log10(rough)));
  const norm = rough / power;
  let mult = 10;
  if (norm <= 1) mult = 1;
  else if (norm <= 2) mult = 2;
  else if (norm <= 3) mult = 2.5;
  else if (norm <= 7) mult = 5;
  return mult * power;
}

function axisTicks(min, max, target = 4) {
  const span = max - min;
  if (!(span > 0)) return [min, max];
  const step = niceStep(span, target);
  const start = Math.ceil(min / step) * step;
  const ticks = [];
  for (let value = start; value <= max + step * 1e-6; value += step) {
    ticks.push(Math.round(value * 100) / 100);
    if (ticks.length > 12) break;
  }
  return ticks.length >= 2 ? ticks : [min, max];
}

function platformColor(key) {
  return (PLATFORMS[key] || {}).color || "#4f46e5";
}

function platformLabel(key) {
  return (PLATFORMS[key] || {}).label || key;
}

const BADGE_CLASS = {
  性价比之王: "gold",
  全网低价: "green",
  销量冠军: "blue",
  口碑之选: "purple",
  大额优惠: "orange",
};

function badgeClass(text) {
  return BADGE_CLASS[text] || "green";
}

const ICONS = {
  tag: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M20.6 13.4 13.4 20.6a2 2 0 0 1-2.8 0L3 13V3h10l7.6 7.6a2 2 0 0 1 0 2.8Z"/><circle cx="7.5" cy="7.5" r="1.2" fill="currentColor" stroke="none"/></svg>',
  chart: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M4 19V5"/><path d="M4 19h16"/><path d="m7 15 4-5 3 3 5-7"/></svg>',
  expand: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="m8 4-4 4 4 4"/><path d="m16 20 4-4-4-4"/><path d="M4 8h13a3 3 0 0 1 3 3v1"/><path d="M20 16H7a3 3 0 0 1-3-3v-1"/></svg>',
  layers: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="m12 3 9 5-9 5-9-5 9-5Z"/><path d="m3 13 9 5 9-5"/><path d="m3 17 9 5 9-5"/></svg>',
  arrow: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12h14"/><path d="m13 6 6 6-6 6"/></svg>',
};

/* ---------------- 搜索 ---------------- */
async function runSearch(keyword, provider, options = {}) {
  if (state.loading) return;
  const query = String(keyword || "").trim();
  if (!query) {
    showError("请输入搜索关键词", "例如：无线降噪耳机、智能手机、机械键盘");
    $("#keyword").focus();
    return;
  }

  state.loading = true;
  setLoading(true);
  hideNotice();

  try {
    const response = await fetch("/api/search", {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify({ q: query, provider, limit: 30 }),
    });
    let data;
    try {
      data = await response.json();
    } catch {
      throw { message: "服务返回了无法解析的内容", hint: "请确认本地服务正常运行" };
    }
    if (!response.ok || !data.ok) {
      throw {
        message: data.error || `请求失败（HTTP ${response.status}）`,
        hint: data.hint || "",
      };
    }
    render(data);
    document.title = `PriceLens · ${data.query}`;
    if (!options.initial) {
      setLogOpen(true);
    }
  } catch (err) {
    const message = err && err.message ? err.message : "网络请求失败";
    const hint =
      err && err.hint
        ? err.hint
        : "请确认已执行 python -m pricehunter serve，并使用演示数据模式。";
    showError(message, hint);
    if (state.data) {
      $("#result").hidden = false;
    }
  } finally {
    state.loading = false;
    setLoading(false);
  }
}

function setLoading(on) {
  $("#loading").hidden = !on;
  $("#run-btn").disabled = on;
  const label = $("#run-btn .btn-label");
  label.textContent = on ? "采集中…" : "开始采集";
  if (on) $("#result").hidden = true;
}

function showError(message, hint) {
  const notice = $("#notice");
  notice.innerHTML = `
    <div>
      <p class="notice-title">采集失败</p>
      <p>${esc(message)}</p>
      ${hint ? `<p style="margin-top:4px">${esc(hint)}</p>` : ""}
    </div>
    <button type="button" id="fallback-demo">改用演示数据</button>
  `;
  notice.hidden = false;
  const btn = $("#fallback-demo");
  if (btn) {
    btn.addEventListener("click", () => {
      $("#provider").value = "demo";
      runSearch($("#keyword").value, "demo");
    });
  }
}

function hideNotice() {
  $("#notice").hidden = true;
}

/* ---------------- 渲染总控 ---------------- */
function render(data) {
  state.data = data;
  state.sortKey = "price";
  state.sortDir = "asc";

  $("#meta-query").textContent = data.query;
  $("#meta-provider").textContent = data.provider_label;
  $("#meta-time").textContent = data.generated_at_display;
  $("#meta-elapsed").textContent = data.elapsed_ms + " ms";
  $("#log-steps").textContent = `${data.logs.length} 步`;

  renderKpis(data);
  renderPicks(data);
  renderTable(data);
  $("#note").textContent = data.note;
  $("#result").hidden = false;
  renderLogs(data);

  // 图表在结果可见后渲染，便于 tooltip 定位
  requestAnimationFrame(() => {
    renderScatter(data);
    renderTrend(data);
  });

  const hasWarnings = (data.stats.warnings || []).length > 0;
  if (hasWarnings) setLogOpen(true);
}

/* ---------------- KPI ---------------- */
function renderKpis(data) {
  const s = data.summary;
  const stats = data.stats;
  const lowest = data.products[0];
  const cards = [
    {
      label: "最低报价",
      value: fmtPrice(s.lowest_price),
      sub: `${s.lowest_model} · ${lowest ? lowest.platform_label : ""}`,
      icon: ICONS.tag,
      color: "#047857",
      bg: "#ecfdf3",
      tint: "rgba(5,150,105,.07)",
      valueColor: "#047857",
    },
    {
      label: "平均价",
      value: fmtPrice(s.avg_price),
      sub: `中位数 ${fmtPrice(s.median_price)} · 覆盖 ${stats.groups} 款`,
      icon: ICONS.chart,
      color: "#4f46e5",
      bg: "#eef2ff",
      tint: "rgba(79,70,229,.07)",
      valueColor: "#12141d",
    },
    {
      label: "价格跨度",
      value: `${s.spread_pct}%`,
      sub: `最高 ${fmtPrice(s.highest_price)} · ${clip(s.highest_model, 16)}`,
      icon: ICONS.expand,
      color: "#b45309",
      bg: "#fff7e6",
      tint: "rgba(245,158,11,.08)",
      valueColor: "#b45309",
    },
    {
      label: "采集覆盖",
      value: `${stats.groups}<small>款</small>`,
      sub: `${stats.listings} 条报价 · 合并同款 ${stats.duplicates_merged} 条`,
      icon: ICONS.layers,
      color: "#0e7490",
      bg: "#ecfeff",
      tint: "rgba(13,148,136,.07)",
      valueColor: "#12141d",
    },
  ];

  $("#kpis").innerHTML = cards
    .map(
      (card) => `
      <article class="kpi" style="--tint:${card.tint}">
        <div class="kpi-top">
          <span>${card.label}</span>
          <span class="kpi-icon" style="--icon-color:${card.color};--icon-bg:${card.bg}">${card.icon}</span>
        </div>
        <div class="kpi-value" style="--value-color:${card.valueColor}">${card.value}</div>
        <div class="kpi-sub" title="${esc(card.sub)}">${esc(card.sub)}</div>
      </article>`
    )
    .join("");
}

/* ---------------- 推荐卡片 ---------------- */
function renderPicks(data) {
  const top = [...data.products].sort((a, b) => b.score - a.score).slice(0, 3);
  $("#picks").innerHTML = top
    .map((p, index) => {
      const trend = p.trend || {};
      const change = trend.change_7d;
      const trendCls = change === null || change === undefined ? "" : change < 0 ? "down" : change > 0 ? "up" : "";
      const color = index === 0 ? "#5eead4" : platformColor(p.platform);
      return `
      <article class="pick">
        ${index === 0 ? '<div class="pick-glow"></div>' : ""}
        <div class="pick-top">
          <span class="rank">NO.${index + 1} / VALUE PICK</span>
          ${
            p.badges && p.badges.length
              ? `<span class="badge ${badgeClass(p.badges[0])}">${esc(p.badges[0])}</span>`
              : ""
          }
        </div>
        <div class="pick-main">
          <div class="pick-info">
            <h3 title="${esc(p.title)}">${esc(p.model)}</h3>
            <div class="pick-price">
              <b>${fmtPrice(p.price)}</b>
              ${p.original_price ? `<s>${fmtPrice(p.original_price)}</s>` : ""}
              ${p.discount_pct ? `<span class="save">省 ${Math.round(p.discount_pct)}%</span>` : ""}
            </div>
          </div>
          <div class="score-ring" style="--p:${p.score}" title="性价比分 ${p.score}">
            <span>${Number(p.score).toFixed(1)}</span><em>SCORE</em>
          </div>
        </div>
        ${sparkline(trend.points || [], color)}
        <p class="pick-reason">${esc(p.reason)}</p>
        <div class="pick-foot">
          <span class="advice ${trendCls}" title="${esc(trend.advice || "")}">
            <i></i>${esc(clip(trend.advice || "暂无趋势", 24))}
          </span>
          <a class="pick-link" href="${esc(p.url)}" target="_blank" rel="noopener">
            去${esc(p.platform_label)} ${ICONS.arrow}
          </a>
        </div>
      </article>`;
    })
    .join("");
}

function sparkline(points, color) {
  const width = 280;
  const height = 38;
  const pad = 3;
  if (!points || points.length < 2) {
    return `<svg class="sparkline" viewBox="0 0 ${width} ${height}" preserveAspectRatio="none">
      <line x1="${pad}" y1="${height / 2}" x2="${width - pad}" y2="${height / 2}" stroke="${color}" stroke-width="1.4" stroke-dasharray="3 4" opacity=".5"/>
    </svg>`;
  }
  const values = points.map((p) => Number(p.price));
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min || 1;
  const coords = values.map((value, i) => {
    const x = pad + (i * (width - pad * 2)) / (values.length - 1);
    const y = height - pad - ((value - min) / span) * (height - pad * 2);
    return [x, y];
  });
  const line = coords.map(([x, y], i) => `${i === 0 ? "M" : "L"}${x.toFixed(1)},${y.toFixed(1)}`).join(" ");
  const area = `${line} L${coords[coords.length - 1][0].toFixed(1)},${height} L${coords[0][0].toFixed(1)},${height} Z`;
  const last = coords[coords.length - 1];
  return `<svg class="sparkline" viewBox="0 0 ${width} ${height}" preserveAspectRatio="none" aria-hidden="true">
    <path d="${area}" fill="${color}" opacity=".09"/>
    <path d="${line}" fill="none" stroke="${color}" stroke-width="1.7" stroke-linejoin="round" stroke-linecap="round"/>
    <circle cx="${last[0].toFixed(1)}" cy="${last[1].toFixed(1)}" r="2.4" fill="${color}" stroke="#fff" stroke-width="1.1"/>
  </svg>`;
}

/* ---------------- 散点图 ---------------- */
function renderScatter(data) {
  const el = $("#scatter-chart");
  const products = data.products || [];
  if (!products.length) {
    el.innerHTML = '<div class="chart-empty">暂无商品数据</div>';
    return;
  }

  const W = 680;
  const H = 332;
  const m = { top: 24, right: 24, bottom: 42, left: 56 };
  const plotW = W - m.left - m.right;
  const plotH = H - m.top - m.bottom;

  const prices = products.map((p) => p.price);
  let minPrice = Math.min(...prices);
  let maxPrice = Math.max(...prices);
  if (minPrice === maxPrice) {
    minPrice *= 0.9;
    maxPrice *= 1.1;
  } else {
    const pad = (maxPrice - minPrice) * 0.09;
    minPrice = Math.max(0, minPrice - pad);
    maxPrice += pad;
  }

  const rawMaxSales = Math.max(...products.map((p) => p.sales || 0), 1);
  const salesStep = niceStep(rawMaxSales, 4);
  const salesMax = Math.ceil(rawMaxSales / salesStep) * salesStep;
  const sqrtMax = Math.sqrt(salesMax);

  const x = (price) => m.left + ((price - minPrice) / (maxPrice - minPrice)) * plotW;
  const y = (sales) => m.top + plotH - (Math.sqrt(Math.max(sales, 0)) / sqrtMax) * plotH;

  let svg = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="价格与销量散点图">`;

  // Y 轴网格（销量，平方根刻度）
  for (let sales = 0; sales <= salesMax + 1; sales += salesStep) {
    const yy = y(sales);
    svg += `<line class="grid-line" x1="${m.left}" y1="${yy}" x2="${W - m.right}" y2="${yy}"/>`;
    svg += `<text x="${m.left - 9}" y="${yy + 3.5}" text-anchor="end">${fmtSales(sales)}</text>`;
  }

  // X 轴网格（价格）
  axisTicks(minPrice, maxPrice, 7).forEach((price) => {
    const xx = x(price);
    svg += `<line class="grid-line" x1="${xx}" y1="${m.top}" x2="${xx}" y2="${m.top + plotH}"/>`;
    svg += `<text x="${xx}" y="${H - m.bottom + 18}" text-anchor="middle">${fmtAxisPrice(price)}</text>`;
  });

  svg += `<line class="axis-line" x1="${m.left}" y1="${m.top + plotH}" x2="${W - m.right}" y2="${m.top + plotH}"/>`;
  svg += `<text x="${W - m.right}" y="${H - 8}" text-anchor="end" fill="#98a2b3">价格 →</text>`;
  svg += `<text x="${m.left - 42}" y="${m.top - 10}" fill="#98a2b3">销量</text>`;

  const sorted = [...products].sort((a, b) => a.score - b.score);
  const topThree = new Set(
    [...products]
      .sort((a, b) => b.score - a.score)
      .slice(0, 3)
      .map((p) => p.id)
  );

  sorted.forEach((p) => {
    const cx = x(p.price);
    const cy = y(p.sales);
    const color = platformColor(p.platform);
    const r = 5 + (Number(p.score) / 100) * 4.5;
    if (topThree.has(p.id)) {
      svg += `<circle cx="${cx}" cy="${cy}" r="${r + 4}" fill="none" stroke="#f59e0b" stroke-width="1.2" stroke-dasharray="3 3" opacity=".9"/>`;
    }
    svg += `<circle class="scatter-dot" data-id="${p.id}" cx="${cx}" cy="${cy}" r="${r}" fill="${color}" fill-opacity=".86" stroke="#fff" stroke-width="1.6" style="cursor:pointer"/>`;
  });

  // 标注 Top3 的短名，避免重叠
  const labeled = [];
  [...products]
    .sort((a, b) => b.score - a.score)
    .slice(0, 3)
    .forEach((p) => {
      const cx = x(p.price);
      const cy = y(p.sales);
      const label = clip(p.model, 12);
      const above = !labeled.some((pos) => Math.abs(pos - cy) < 18);
      labeled.push(cy + (above ? -14 : 18));
      svg += `<text class="dot-label" x="${cx}" y="${cy + (above ? -13 : 19)}" text-anchor="middle" paint-order="stroke" stroke="#fff" stroke-width="3" stroke-linejoin="round">${esc(label)}</text>`;
    });

  svg += `<text x="${W - m.right}" y="${m.top - 10}" text-anchor="end" fill="#b0b5bd">气泡大小 = 性价比分</text>`;
  svg += "</svg>";
  el.innerHTML = svg + '<div class="chart-tooltip"></div>';

  const tip = el.querySelector(".chart-tooltip");
  el.querySelectorAll(".scatter-dot").forEach((dot) => {
    const product = products.find((p) => p.id === dot.dataset.id);
    if (!product) return;
    dot.addEventListener("mouseenter", (event) => {
      tip.innerHTML = `
        <b>${esc(clip(product.model, 22))}</b>
        <div class="tt-muted">${esc(product.platform_label)} · ${esc(product.shop || "")}</div>
        <div class="tt-row"><span>最低价</span><b>${fmtPrice(product.price)}</b></div>
        <div class="tt-row"><span>销量</span><span>${fmtSales(product.sales)}</span></div>
        <div class="tt-row"><span>性价比</span><span>${Number(product.score).toFixed(1)} 分</span></div>`;
      tip.classList.add("show");
      positionTooltip(tip, el, event);
    });
    dot.addEventListener("mousemove", (event) => positionTooltip(tip, el, event));
    dot.addEventListener("mouseleave", () => tip.classList.remove("show"));
  });
}

function positionTooltip(tip, container, event) {
  const rect = container.getBoundingClientRect();
  tip.style.left = event.clientX - rect.left + "px";
  tip.style.top = event.clientY - rect.top + "px";
}

/* ---------------- 趋势图 ---------------- */
function renderTrend(data) {
  const el = $("#trend-chart");
  const rows = data.platform_trend || [];
  const keys = ["jd", "taobao", "pdd"];
  const hasData = rows.length && keys.some((key) => rows.some((row) => row[key] != null));
  if (!hasData) {
    el.innerHTML = '<div class="chart-empty">历史样本不足，多采集几次即可生成趋势</div>';
    return;
  }

  const W = 620;
  const H = 304;
  const m = { top: 16, right: 22, bottom: 38, left: 52 };
  const plotW = W - m.left - m.right;
  const plotH = H - m.top - m.bottom;

  const values = [];
  rows.forEach((row) => keys.forEach((key) => {
    if (row[key] != null) values.push(row[key]);
  }));
  const rawMin = Math.min(...values);
  const rawMax = Math.max(...values);
  const step = niceStep(Math.max(rawMax - rawMin, 1), 4);
  let min = Math.floor(rawMin / step) * step;
  let max = Math.ceil(rawMax / step) * step;
  if (min === max) {
    min = Math.max(0, min - step);
    max += step;
  }

  const n = rows.length;
  const x = (i) => m.left + (n === 1 ? plotW / 2 : (i * plotW) / (n - 1));
  const y = (value) => m.top + plotH - ((value - min) / (max - min)) * plotH;

  let svg = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="平台价格趋势图">`;
  for (let value = min; value <= max + step * 1e-6; value += step) {
    const yy = y(value);
    svg += `<line class="grid-line" x1="${m.left}" y1="${yy}" x2="${W - m.right}" y2="${yy}"/>`;
    svg += `<text x="${m.left - 9}" y="${yy + 3.5}" text-anchor="end">${fmtAxisPrice(value)}</text>`;
  }

  const tickIdx = new Set([0, Math.round((n - 1) * 0.25), Math.round((n - 1) * 0.5), Math.round((n - 1) * 0.75), n - 1]);
  tickIdx.forEach((i) => {
    svg += `<text x="${x(i)}" y="${H - m.bottom + 18}" text-anchor="middle">${esc(rows[i].date)}</text>`;
  });

  keys.forEach((key) => {
    const points = [];
    rows.forEach((row, i) => {
      if (row[key] != null) points.push([x(i), y(row[key])]);
    });
    if (!points.length) return;
    const path = points.map(([px, py], i) => `${i === 0 ? "M" : "L"}${px.toFixed(1)},${py.toFixed(1)}`).join(" ");
    svg += `<path d="${path}" fill="none" stroke="${platformColor(key)}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>`;
    const [lx, ly] = points[points.length - 1];
    svg += `<circle cx="${lx.toFixed(1)}" cy="${ly.toFixed(1)}" r="3.2" fill="#fff" stroke="${platformColor(key)}" stroke-width="2"/>`;
  });

  // hover 辅助线
  svg += `<line id="trend-guide" x1="0" y1="${m.top}" x2="0" y2="${m.top + plotH}" stroke="#cbd5e1" stroke-width="1" stroke-dasharray="3 3" opacity="0"/>`;
  keys.forEach((key) => {
    svg += `<circle class="hover-dot" data-key="${key}" cx="-20" cy="-20" r="3.4" fill="${platformColor(key)}" stroke="#fff" stroke-width="1.4" opacity="0"/>`;
  });
  svg += `<rect id="trend-hit" x="${m.left}" y="${m.top}" width="${plotW}" height="${plotH}" fill="transparent" pointer-events="all"/>`;
  svg += "</svg>";

  const latest = rows[n - 1] || {};
  const legend = `<div class="trend-legend">` +
    keys.map((key) => {
      const value = latest[key];
      return `<span><i style="--c:${platformColor(key)}"></i>${platformLabel(key)} ${value != null ? `<b>${fmtPrice(value)}</b>` : '<b>—</b>'}</span>`;
    }).join("") +
    `</div>`;

  el.innerHTML = legend + svg + '<div class="chart-tooltip"></div>';

  const svgEl = el.querySelector("svg");
  const tip = el.querySelector(".chart-tooltip");
  const guide = el.querySelector("#trend-guide");
  const hit = el.querySelector("#trend-hit");
  const dots = el.querySelectorAll(".hover-dot");
  const stepX = n > 1 ? plotW / (n - 1) : 1;

  hit.addEventListener("mousemove", (event) => {
    const rect = svgEl.getBoundingClientRect();
    const svgX = ((event.clientX - rect.left) / rect.width) * W;
    let idx = n > 1 ? Math.round((svgX - m.left) / stepX) : 0;
    idx = Math.max(0, Math.min(n - 1, idx));
    const row = rows[idx];
    guide.setAttribute("x1", x(idx));
    guide.setAttribute("x2", x(idx));
    guide.setAttribute("opacity", "1");
    dots.forEach((dot) => {
      const key = dot.dataset.key;
      if (row[key] == null) {
        dot.setAttribute("opacity", "0");
        return;
      }
      dot.setAttribute("cx", x(idx));
      dot.setAttribute("cy", y(row[key]));
      dot.setAttribute("opacity", "1");
    });
    tip.innerHTML = `
      <b>${esc(row.full_date || row.date)}</b>` +
      keys.map((key) => `
        <div class="tt-row"><span class="tt-muted">${platformLabel(key)}</span><b>${row[key] != null ? fmtPrice(row[key]) : "—"}</b></div>`
      ).join("");
    tip.classList.add("show");
    positionTooltip(tip, el, event);
  });

  hit.addEventListener("mouseleave", () => {
    tip.classList.remove("show");
    guide.setAttribute("opacity", "0");
    dots.forEach((dot) => dot.setAttribute("opacity", "0"));
  });
}

/* ---------------- 对比表 ---------------- */
const SORT_LABELS = {
  price: "最低价",
  sales: "销量",
  rating: "评分",
  score: "性价比",
  trend: "7日走势",
};

function sortValue(product, key) {
  switch (key) {
    case "sales":
      return product.sales;
    case "rating":
      return product.rating || 0;
    case "score":
      return product.score;
    case "trend":
      return product.trend && product.trend.change_7d != null ? product.trend.change_7d : -999;
    default:
      return product.price;
  }
}

function renderTable(data) {
  const table = $("#compare-table");
  const thead = table.querySelector("thead");
  const tbody = table.querySelector("tbody");
  const dir = state.sortDir === "asc" ? 1 : -1;
  const products = [...data.products].sort(
    (a, b) => (sortValue(a, state.sortKey) - sortValue(b, state.sortKey)) * dir
  );

  const columns = [
    { key: "", label: "商品", sortable: false },
    { key: "", label: "平台报价（最低价高亮）", sortable: false },
    { key: "price", label: "最低价", sortable: true },
    { key: "sales", label: "总销量", sortable: true },
    { key: "rating", label: "评分", sortable: true },
    { key: "score", label: "性价比", sortable: true },
    { key: "trend", label: "7日走势", sortable: true },
    { key: "", label: "链接", sortable: false },
  ];

  thead.innerHTML = `<tr>${columns
    .map((col) => {
      if (!col.sortable) return `<th>${col.label}</th>`;
      const active = state.sortKey === col.key;
      const ind = active ? (state.sortDir === "asc" ? "▲" : "▼") : "↕";
      return `<th>
        <button type="button" class="sort-btn ${active ? "active" : ""}" data-sort="${col.key}">
          ${col.label}<span class="sort-ind">${ind}</span>
        </button>
      </th>`;
    })
    .join("")}</tr>`;

  tbody.innerHTML = products
    .map((p) => {
      const trend = p.trend || {};
      const change = trend.change_7d;
      const trendCls = change == null ? "flat" : change < 0 ? "down" : change > 0 ? "up" : "flat";
      const arrow = change == null ? "·" : change < 0 ? "▼" : change > 0 ? "▲" : "·";
      const offers = (p.offers || [])
        .map((offer) => {
          const color = platformColor(offer.platform);
          return `<a class="offer ${offer.is_best ? "best" : ""}" style="--pc:${color}" href="${esc(offer.url)}" target="_blank" rel="noopener" title="${esc(offer.title)}">
            <span class="p"><i></i>${esc(offer.platform_label)}</span>
            <b>${fmtPrice(offer.price)}</b>
            <span class="d">${offer.is_best ? "最低价" : "+" + Number(offer.delta_pct).toFixed(1) + "%"}</span>
          </a>`;
        })
        .join("");

      return `<tr>
        <td>
          <div class="p-name" title="${esc(p.title)}">${esc(p.model)}</div>
          <div class="p-shop" title="${esc(p.shop)}">${esc(p.shop || "—")}</div>
          <div class="p-badges">${(p.badges || [])
            .map((badge) => `<span class="badge ${badgeClass(badge)}">${esc(badge)}</span>`)
            .join("")}</div>
        </td>
        <td><div class="offers">${offers}</div></td>
        <td class="price-cell">
          <b>${fmtPrice(p.price)}</b>
          ${p.original_price ? `<s>${fmtPrice(p.original_price)}</s>` : ""}
        </td>
        <td class="muted-cell">${fmtSales(p.sales)}</td>
        <td class="rating-cell">${p.rating ? `<span class="star">★</span>${Number(p.rating).toFixed(1)}` : "—"}</td>
        <td>
          <div class="score-cell ${p.score < 60 ? "low" : ""}">
            <b>${Number(p.score).toFixed(1)}</b>
            <span class="bar"><i style="width:${Math.max(4, Math.min(100, p.score))}%"></i></span>
          </div>
        </td>
        <td class="trend-cell">
          <span class="tag ${trendCls}" title="${esc(trend.advice || "")}">${arrow} ${change == null ? "—" : fmtPct(change)}</span>
        </td>
        <td class="link-cell">
          <a href="${esc(p.url)}" target="_blank" rel="noopener" aria-label="打开商品链接" title="打开最低价链接">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <path d="M7 17 17 7"/><path d="M8 7h9v9"/>
            </svg>
          </a>
        </td>
      </tr>`;
    })
    .join("");

  const sortLabel = SORT_LABELS[state.sortKey] || "最低价";
  const dirLabel = state.sortDir === "asc" ? "升序" : "降序";
  $("#table-sub").textContent = `共 ${data.products.length} 款 · 按${sortLabel}${dirLabel} · 点击表头可重新排序`;

  thead.querySelectorAll(".sort-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const key = btn.dataset.sort;
      if (state.sortKey === key) {
        state.sortDir = state.sortDir === "asc" ? "desc" : "asc";
      } else {
        state.sortKey = key;
        state.sortDir = key === "price" ? "asc" : "desc";
      }
      renderTable(state.data);
    });
  });
}

/* ---------------- 运行日志 ---------------- */
function renderLogs(data) {
  const log = $("#runlog");
  log.innerHTML = (data.logs || [])
    .map((line) => {
      const cls = line.status === "warn" ? "warn" : line.step === "完成" ? "done" : "";
      return `<div class="log-line ${cls}">
        <span class="log-step">${esc(line.step)}</span>
        <span class="log-detail">${esc(line.detail)}</span>
        <span class="log-ms">${line.ms} ms</span>
      </div>`;
    })
    .join("");
  log.scrollTop = 0;
}

function setLogOpen(open) {
  state.logOpen = open;
  $("#runlog").hidden = !open;
  $("#toggle-log").setAttribute("aria-expanded", String(open));
}

/* ---------------- 事件绑定 ---------------- */
document.addEventListener("DOMContentLoaded", () => {
  const form = $("#search-form");
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    runSearch($("#keyword").value, $("#provider").value);
  });

  document.querySelectorAll(".chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      $("#keyword").value = chip.dataset.q || "";
      $("#provider").value = "demo";
      runSearch(chip.dataset.q, "demo");
    });
  });

  $("#toggle-log").addEventListener("click", () => setLogOpen(!state.logOpen));

  $("#export-json").addEventListener("click", () => {
    if (!state.data) return;
    const blob = new Blob([JSON.stringify(state.data, null, 2)], {
      type: "application/json;charset=utf-8",
    });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    const safeQuery = String(state.data.query).replace(/[^\w\u4e00-\u9fa5-]+/g, "_");
    link.href = url;
    link.download = `pricehunter-${safeQuery}-${Date.now()}.json`;
    link.click();
    URL.revokeObjectURL(url);
  });

  runSearch("无线降噪耳机", "demo", { initial: true });
});
