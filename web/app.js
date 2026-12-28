(() => {
  const STORAGE_KEY = "cb_radar_annotations_v2";
  const SAVED_RULES_KEY = "cb_radar_saved_rules_v2";
  const ACTIVE_RULE_KEY = "cb_radar_active_rule_v2";
  const FLOAT_CALIBER_KEY = "cb_radar_float_caliber_v2";
  const THEME_KEY = "cb_radar_theme_v2";
  const DENSITY_KEY = "cb_radar_density_v2";

  // 15 Metrics (including NEW convert date countdown & downward-revision days!)
  const METRICS = [
    { key: "volume", label: "成交量(手)", defaultDir: "desc" },
    { key: "amount_wan", label: "成交额(万)", defaultDir: "desc" },
    { key: "net_inflow_wan", label: "主力资金净流入(万)", defaultDir: "desc" },
    { key: "net_inflow_ratio", label: "净流入占比(%)", defaultDir: "desc" },
    { key: "premium_rt", label: "转股溢价率(%)", defaultDir: "asc" },
    { key: "dblow", label: "双低值(现价+溢价率)", defaultDir: "asc" },
    { key: "days_to_convert", label: "距转股天数(负数=已进入)", defaultDir: "asc" },
    { key: "redeem_real_days", label: "满足强赎天数", defaultDir: "desc" },
    { key: "adjust_real_days", label: "满足下修天数", defaultDir: "desc" },
    { key: "remaining_scale", label: "剩余规模余额(亿)", defaultDir: "asc" },
    { key: "actual_float_scale", label: "实际流通余额(亿)", defaultDir: "asc" },
    { key: "price", label: "现价(元)", defaultDir: "asc" },
    { key: "change_pct", label: "涨跌幅(%)", defaultDir: "desc" },
    { key: "turnover_rt", label: "换手率(%)", defaultDir: "desc" },
    { key: "risk_score", label: "潜在风险评分", defaultDir: "desc" },
  ];
  const METRIC_MAP = Object.fromEntries(METRICS.map((m) => [m.key, m]));

  const BUILTIN_RULES = [
    {
      id: "builtin_volume_50",
      name: "成交量前 50（默认）",
      mode: "multi",
      limit: 50,
      sortItems: [{ metric: "volume", dir: "desc", weight: 100 }],
      filters: [],
      excludeRedeemed: false,
      excludeHighRisk: false,
      excludeST: false,
      excludeAdjustCooling: false,
      builtin: true,
    },
    {
      id: "builtin_inflow_50",
      name: "资金净流入前 50",
      mode: "multi",
      limit: 50,
      sortItems: [
        { metric: "net_inflow_wan", dir: "desc", weight: 70 },
        { metric: "volume", dir: "desc", weight: 30 },
      ],
      filters: [],
      excludeRedeemed: false,
      excludeHighRisk: false,
      excludeST: false,
      excludeAdjustCooling: false,
      builtin: true,
    },
    {
      id: "builtin_adjust_50",
      name: "下修博弈前 50（满足下修天数）",
      mode: "multi",
      limit: 50,
      sortItems: [
        { metric: "adjust_real_days", dir: "desc", weight: 70 },
        { metric: "price", dir: "asc", weight: 30 },
      ],
      filters: [{ metric: "adjust_real_days", op: ">=", value: 1 }],
      excludeRedeemed: true,
      excludeHighRisk: false,
      excludeST: true,
      excludeAdjustCooling: true,
      builtin: true,
    },
    {
      id: "builtin_redeem_50",
      name: "强赎天数预警榜前 50",
      mode: "multi",
      limit: 50,
      sortItems: [
        { metric: "redeem_real_days", dir: "desc", weight: 75 },
        { metric: "premium_rt", dir: "desc", weight: 25 },
      ],
      filters: [],
      excludeRedeemed: false,
      excludeHighRisk: false,
      excludeST: false,
      excludeAdjustCooling: false,
      builtin: true,
    },
    {
      id: "builtin_pre_convert",
      name: "未到转股期次新榜（按转股日期）",
      mode: "multi",
      limit: 50,
      sortItems: [{ metric: "days_to_convert", dir: "asc", weight: 100 }],
      filters: [{ metric: "days_to_convert", op: ">", value: 0 }],
      excludeRedeemed: false,
      excludeHighRisk: false,
      excludeST: false,
      excludeAdjustCooling: false,
      builtin: true,
    },
    {
      id: "builtin_dblow_50",
      name: "双低策略前 50",
      mode: "multi",
      limit: 50,
      sortItems: [{ metric: "dblow", dir: "asc", weight: 100 }],
      filters: [],
      excludeRedeemed: true,
      excludeHighRisk: false,
      excludeST: true,
      excludeAdjustCooling: false,
      builtin: true,
    },
    {
      id: "builtin_low_prem_50",
      name: "低溢价活跃前 50",
      mode: "multi",
      limit: 50,
      sortItems: [
        { metric: "premium_rt", dir: "asc", weight: 60 },
        { metric: "net_inflow_wan", dir: "desc", weight: 40 },
      ],
      filters: [{ metric: "premium_rt", op: "<=", value: 30 }],
      excludeRedeemed: true,
      excludeHighRisk: false,
      excludeST: true,
      excludeAdjustCooling: false,
      builtin: true,
    },
    {
      id: "builtin_weighted_balanced",
      name: "加权综合榜（资金+活跃+低溢价）",
      mode: "weighted",
      limit: 50,
      sortItems: [
        { metric: "net_inflow_wan", dir: "desc", weight: 40 },
        { metric: "volume", dir: "desc", weight: 30 },
        { metric: "premium_rt", dir: "asc", weight: 30 },
      ],
      filters: [],
      excludeRedeemed: true,
      excludeHighRisk: false,
      excludeST: true,
      excludeAdjustCooling: false,
      builtin: true,
    },
    {
      id: "builtin_small_float_50",
      name: "小流通高换手前 50",
      mode: "multi",
      limit: 50,
      sortItems: [
        { metric: "turnover_rt", dir: "desc", weight: 60 },
        { metric: "actual_float_scale", dir: "asc", weight: 40 },
      ],
      filters: [{ metric: "actual_float_scale", op: "<=", value: 4 }],
      excludeRedeemed: true,
      excludeHighRisk: false,
      excludeST: true,
      excludeAdjustCooling: false,
      builtin: true,
    },
    {
      id: "builtin_all_market",
      name: "全市场全部转债（按成交量）",
      mode: "multi",
      limit: 0,
      sortItems: [{ metric: "volume", dir: "desc", weight: 100 }],
      filters: [],
      excludeRedeemed: false,
      excludeHighRisk: false,
      excludeST: false,
      excludeAdjustCooling: false,
      builtin: true,
    },
  ];

  const clone = (x) => JSON.parse(JSON.stringify(x));
  const loadLS = (k, fb) => {
    try {
      const r = localStorage.getItem(k);
      return r ? JSON.parse(r) : fb;
    } catch {
      return fb;
    }
  };

  const state = {
    activeTab: "bonds",
    staticMode: false,
    isAdmin: false,
    hasAi: false,
    selectedDate: "",
    dates: [],
    snapshot: null,
    announcements: [],
    bondFilter: "all",
    bondSearch: "",
    headerSortKey: null,
    headerSortDir: "desc",
    annScope: "top50",
    annTag: "all",
    annSearch: "",
    annotations: loadLS(STORAGE_KEY, {}),
    savedRules: loadLS(SAVED_RULES_KEY, []),
    activeRule: loadLS(ACTIVE_RULE_KEY, clone(BUILTIN_RULES[0])),
    floatCaliber: localStorage.getItem(FLOAT_CALIBER_KEY) || "major",
    theme: localStorage.getItem(THEME_KEY) || "light",
    compact: localStorage.getItem(DENSITY_KEY) === "1",
    draftRule: null,
    rankedBonds: [],
    editingBondCode: null,
    pollTimer: null,
  };

  const $ = (id) => document.getElementById(id);

  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function fmtNum(v, d = 2, suf = "") {
    if (v === null || v === undefined || Number.isNaN(Number(v))) return "--";
    return Number(v).toFixed(d) + suf;
  }

  function fmtSigned(v, d = 2, suf = "") {
    if (v === null || v === undefined || Number.isNaN(Number(v))) return "--";
    const n = Number(v);
    return (n > 0 ? "+" : "") + n.toFixed(d) + suf;
  }

  function fmtVol(v) {
    if (!v && v !== 0) return "--";
    return v >= 10000 ? (v / 10000).toFixed(2) + "万手" : v + "手";
  }

  function fmtAmt(wan) {
    if (wan === null || wan === undefined) return "--";
    return Math.abs(wan) >= 10000 ? (wan / 10000).toFixed(2) + "亿" : Number(wan).toFixed(0) + "万";
  }

  let toastTimer = null;
  function showToast(msg, ms = 2600) {
    const el = $("toast");
    el.textContent = msg;
    el.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { el.hidden = true; }, ms);
  }

  async function apiGet(url) {
    const res = await fetch(url, { credentials: "same-origin" });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
    return data;
  }

  async function apiPost(url, body = {}) {
    const res = await fetch(url, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
    return data;
  }

  // ---------- Annotations & Float Helpers ----------
  function getNote(code) { return state.annotations[code] || null; }

  function hasNoteContent(n) {
    if (!n) return false;
    return Boolean(
      n.star ||
      (n.tags && n.tags.length > 0) ||
      (n.note && n.note.trim()) ||
      (n.custom_float !== null && n.custom_float !== undefined && n.custom_float !== "")
    );
  }

  function getEffectiveFloat(b) {
    const note = getNote(b.bond_code);
    if (note && note.custom_float !== null && note.custom_float !== undefined && note.custom_float !== "") {
      return { value: Number(note.custom_float), custom: true, sub: "手动校准", source: "手动校准值" };
    }
    if (state.floatCaliber === "top10" && b.non_top10_float_scale != null) {
      const r = b.top10_hold_ratio ? `扣前十${Number(b.top10_hold_ratio).toFixed(1)}%` : "扣前十大";
      return { value: b.non_top10_float_scale, custom: false, sub: r, source: `扣前十大(${b.holder_report_date || ""})` };
    }
    const mr = Number(b.major_hold_ratio || 0);
    const sub = mr > 0 ? `扣大股东${mr.toFixed(1)}%` : (b.holder_report_date ? "无大股东锁仓" : "待披露持有人");
    return { value: b.actual_float_scale, custom: false, sub, source: b.actual_float_source || "扣大股东持仓" };
  }

  function getMetricVal(b, key) {
    if (key === "actual_float_scale") return getEffectiveFloat(b).value;
    if (key === "dblow") {
      if (b.dblow != null) return Number(b.dblow);
      if (b.price != null && b.premium_rt != null) return Number(b.price) + Number(b.premium_rt);
      return null;
    }
    const v = b[key];
    return v === null || v === undefined || Number.isNaN(Number(v)) ? null : Number(v);
  }

  // ---------- Custom Rule Evaluation ----------
  function applyCustomRule(allBonds, rule) {
    if (!allBonds || !allBonds.length) return [];

    const pool = allBonds.filter((b) => {
      if (rule.excludeRedeemed && (b.redeem_flag === "Y" || b.redeem_status === "已公告强赎")) return false;
      if (rule.excludeHighRisk && b.risk_level === "high") return false;
      if (rule.excludeST && (b.stock_name || "").toUpperCase().includes("ST")) return false;
      if (rule.excludeAdjustCooling && b.adjust_cooling) return false;

      for (const f of rule.filters || []) {
        if (f.value === "" || f.value === null || f.value === undefined) continue;
        const v = getMetricVal(b, f.metric);
        const target = Number(f.value);
        if (v === null || Number.isNaN(target)) return false;
        if (f.op === ">=" && !(v >= target)) return false;
        if (f.op === "<=" && !(v <= target)) return false;
        if (f.op === ">" && !(v > target)) return false;
        if (f.op === "<" && !(v < target)) return false;
      }
      return true;
    });

    const items = rule.sortItems?.length ? rule.sortItems : [{ metric: "volume", dir: "desc", weight: 100 }];

    let ranked;
    if (rule.mode === "weighted") {
      const totalW = items.reduce((s, it) => s + Math.max(0, Number(it.weight) || 0), 0) || 1;
      const pctMaps = items.map((it) => {
        const valid = pool
          .map((b) => ({ code: b.bond_code, val: getMetricVal(b, it.metric) }))
          .filter((x) => x.val !== null);
        valid.sort((a, b) => (it.dir === "asc" ? b.val - a.val : a.val - b.val));
        const map = new Map();
        const denom = Math.max(1, valid.length - 1);
        valid.forEach((x, i) => map.set(x.code, valid.length === 1 ? 100 : (i / denom) * 100));
        return map;
      });
      ranked = pool.map((b) => {
        let score = 0;
        items.forEach((it, i) => {
          const w = Math.max(0, Number(it.weight) || 0) / totalW;
          score += (pctMaps[i].get(b.bond_code) ?? 0) * w;
        });
        return { ...b, _score: Math.round(score * 10) / 10 };
      });
      ranked.sort((a, b) => b._score - a._score);
    } else {
      ranked = pool.map((b) => ({ ...b, _score: null }));
      ranked.sort((a, b) => {
        for (const it of items) {
          const va = getMetricVal(a, it.metric);
          const vb = getMetricVal(b, it.metric);
          if (va === null && vb === null) continue;
          if (va === null) return 1;
          if (vb === null) return -1;
          if (va !== vb) return it.dir === "asc" ? va - vb : vb - va;
        }
        return (b.volume || 0) - (a.volume || 0);
      });
    }

    const lim = Number(rule.limit) || 0;
    const sliced = lim > 0 ? ranked.slice(0, lim) : ranked;
    return sliced.map((b, i) => ({ ...b, _display_rank: i + 1 }));
  }

  function summarizeRule(rule) {
    const items = rule.sortItems || [];
    const totalW = items.reduce((s, it) => s + Math.max(0, Number(it.weight) || 0), 0) || 1;
    const sortStr =
      rule.mode === "weighted"
        ? "加权分：" +
          items
            .map((it) => {
              const lbl = (METRIC_MAP[it.metric]?.label || it.metric).replace(/\(.*\)/, "");
              const pct = Math.round(((Math.max(0, Number(it.weight) || 0) / totalW) * 100));
              return `${lbl}${it.dir === "asc" ? "↑" : "↓"}${pct}%`;
            })
            .join(" + ")
        : items
            .map((it) => {
              const lbl = (METRIC_MAP[it.metric]?.label || it.metric).replace(/\(.*\)/, "");
              return `${lbl}${it.dir === "asc" ? "↑" : "↓"}`;
            })
            .join(" → ");

    const conds = [];
    if (rule.excludeRedeemed) conds.push("除已强赎");
    if (rule.excludeHighRisk) conds.push("除高危");
    if (rule.excludeST) conds.push("除ST");
    if (rule.excludeAdjustCooling) conds.push("除暂不下修");
    for (const f of rule.filters || []) {
      if (f.value !== "" && f.value !== null && f.value !== undefined) {
        const lbl = (METRIC_MAP[f.metric]?.label || f.metric).replace(/\(.*\)/, "");
        conds.push(`${lbl}${f.op}${f.value}`);
      }
    }
    const limStr = Number(rule.limit) > 0 ? `前 ${rule.limit} 只` : "全部";
    return [conds.length ? conds.join("·") : "", sortStr, limStr].filter(Boolean).join(" | ");
  }

  // ---------- Load Public Data & Meta (Auto-supports both Cloud Server & Free Static Hosting) ----------
  async function loadMeta() {
    // 1. Try dynamic server API first; if unavailable (404 / static host), seamlessly switch to Static Mode!
    if (!state.staticMode) {
      try {
        const m = await apiGet("/api/public/meta");
        state.isAdmin = Boolean(m.is_admin);
        state.hasAi = Boolean(m.has_ai);
        $("siteTitle").textContent = m.site_title || "可转债每日雷达";
        document.title = `${m.site_title || "可转债每日雷达"} · 投研终端`;

        if (m.site_notice) {
          $("siteNoticeText").textContent = m.site_notice;
          $("siteNoticeBar").hidden = false;
        } else {
          $("siteNoticeBar").hidden = true;
        }

        $("adminBtn").hidden = false;
        $("adminBtnLabel").textContent = state.isAdmin ? "后台设置" : "管理";
        $("adminRefreshBtn").hidden = !state.isAdmin;
        $("aiAnalyzeBtn").hidden = !state.isAdmin;

        if (m.running) {
          $("marketPulse").textContent = m.status_message || "正在抓取...";
          $("adminRefreshBtn").disabled = true;
          if (!state.pollTimer) state.pollTimer = setInterval(pollMeta, 1500);
        } else {
          $("adminRefreshBtn").disabled = false;
          if (state.pollTimer) {
            clearInterval(state.pollTimer);
            state.pollTimer = null;
            await loadSnapshot("");
            await loadAnnouncements();
            showToast("最新全市场数据已刷新");
          }
        }
        return;
      } catch {
        state.staticMode = true;
      }
    }

    // Static Hosting Mode (Netlify / Cloudflare Pages / GitHub Pages)
    try {
      const m = await apiGet("./data/meta.json");
      state.isAdmin = false;
      state.hasAi = Boolean(m.has_ai);
      $("siteTitle").textContent = m.site_title || "可转债每日雷达";
      document.title = `${m.site_title || "可转债每日雷达"} · 投研终端`;
      if (m.site_notice) {
        $("siteNoticeText").textContent = m.site_notice;
        $("siteNoticeBar").hidden = false;
      } else {
        $("siteNoticeBar").hidden = true;
      }
      // Hide server-only admin controls on static site for a super clean visitor experience
      $("adminBtn").hidden = true;
      $("adminRefreshBtn").hidden = true;
      $("aiAnalyzeBtn").hidden = true;
      $("sourceFooterText").textContent =
        "免费静态云端托管（每日定时自动更新）· 标注与自定义排序仅存本机浏览器，互不干扰 · 点击任意行展开详情与标注抽屉";
    } catch {
      // Ignore
    }
  }

  async function pollMeta() {
    if (!state.staticMode) await loadMeta();
  }

  async function loadSnapshot(dateStr = "") {
    let data;
    if (state.staticMode) {
      const dates = await apiGet("./data/dates.json").catch(() => []);
      const url = dateStr ? `./data/snapshots/${encodeURIComponent(dateStr)}.json` : "./data/latest.json";
      const snap = await apiGet(url).catch(() => null);
      data = { has_data: Boolean(snap), dates, snapshot: snap };
    } else {
      const q = dateStr ? `?date=${encodeURIComponent(dateStr)}` : "";
      data = await apiGet(`/api/public/snapshot${q}`);
    }
    state.dates = data.dates || [];
    state.snapshot = data.snapshot || null;
    if (state.snapshot) state.selectedDate = state.snapshot.trade_date;
    renderDateSelect();
    renderRuleBar();
    renderBondsView();
  }

  async function loadAnnouncements() {
    let items = [];
    if (state.staticMode) {
      const all = await apiGet("./data/announcements.json").catch(() => ({ items: [] }));
      items = all.items || [];
      if (state.annScope === "top50" && state.rankedBonds.length) {
        const curSet = new Set(state.rankedBonds.slice(0, 120).map((b) => b.bond_code));
        items = items.filter((a) => curSet.has(a.bond_code));
      }
    } else {
      const q = new URLSearchParams({ scope: state.annScope, date: state.selectedDate || "" });
      if (state.annScope === "top50" && state.rankedBonds.length) {
        q.set("codes", state.rankedBonds.slice(0, 120).map((b) => b.bond_code).join(","));
      }
      const data = await apiGet(`/api/public/announcements?${q.toString()}`);
      items = data.items || [];
    }
    state.announcements = items;
    renderAnnouncementsView();
    updateAnnRiskBadge();
  }

  // ---------- Render Helpers ----------
  function renderDateSelect() {
    const sel = $("dateSelect");
    if (!state.dates.length) {
      sel.innerHTML = `<option value="">暂无日期</option>`;
      return;
    }
    sel.innerHTML = state.dates
      .map((d) => `<option value="${esc(d.trade_date)}" ${d.trade_date === state.selectedDate ? "selected" : ""}>${esc(d.trade_date)}</option>`)
      .join("");
  }

  function getAllRules() { return [...BUILTIN_RULES, ...state.savedRules]; }

  function renderRuleBar() {
    const sel = $("rulePresetSelect");
    const all = getAllRules();
    const activeId = state.activeRule.id || "custom_temp";
    const exists = all.some((r) => r.id === activeId);

    const bOpts = BUILTIN_RULES.map((r) => `<option value="${esc(r.id)}" ${r.id === activeId ? "selected" : ""}>${esc(r.name)}</option>`).join("");
    const sOpts = state.savedRules.length
      ? `<optgroup label="我的自定义方案">${state.savedRules.map((r) => `<option value="${esc(r.id)}" ${r.id === activeId ? "selected" : ""}>★ ${esc(r.name)}</option>`).join("")}</optgroup>`
      : "";
    const tOpt = !exists ? `<option value="custom_temp" selected>自定义规则（未保存）</option>` : "";
    sel.innerHTML = `<optgroup label="内置规则模板">${bOpts}</optgroup>${sOpts}${tOpt}`;
    $("ruleSummaryText").textContent = summarizeRule(state.activeRule);
    $("resetRuleBtn").hidden = activeId === BUILTIN_RULES[0].id && !state.headerSortKey;
  }

  function renderConvertDateCell(b) {
    const dt = b.convert_dt || "";
    const days = b.days_to_convert;
    if (!dt) return `<span class="status-badge b-muted">--</span>`;
    if (days !== null && days !== undefined && days > 0) {
      const cls = days <= 15 ? "b-warn" : "b-accent";
      const lbl = days <= 15 ? `即将转股 ${days}天` : `距转股 ${days}天`;
      return `
        <div><span class="status-badge ${cls}">${lbl}</span></div>
        <div class="val-sub">${esc(dt)}</div>
      `;
    }
    return `
      <div class="val-main" style="font-weight:550">${esc(dt)}</div>
      <div class="val-sub c-down">已入转股期</div>
    `;
  }

  function renderRedeemCell(b) {
    const d = b.redeem_real_days || 0;
    const need = b.redeem_count_days || 15;
    const pct = Math.min(100, Math.round((d / need) * 100));
    let cls = "b-muted", lbl = "未触发";
    if (b.redeem_flag === "Y" || b.redeem_status === "已公告强赎") { cls = "b-danger"; lbl = "已公告强赎"; }
    else if (b.redeem_satisfied) { cls = "b-danger"; lbl = `已满足 ${d}/${need}天`; }
    else if (b.redeem_flag === "N" || b.redeem_status === "暂不行使强赎") { cls = "b-safe"; lbl = "暂不强赎"; }
    else if (b.redeem_status === "临近到期") { cls = "b-danger"; lbl = "临近到期"; }
    else if (b.redeem_status === "未到转股期") { cls = "b-muted"; lbl = "未到转股期"; }
    else if (b.redeem_status === "暂无数据") { cls = "b-muted"; lbl = "暂缺"; }
    else if (d >= 10) { cls = "b-danger"; lbl = `满足 ${d}/${need}天`; }
    else if (d > 0) { cls = "b-warn"; lbl = `满足 ${d}/${need}天`; }

    const showBar = d > 0 && b.redeem_flag !== "N";
    const sub = b.redeem_dt
      ? `强赎日 ${b.redeem_dt}`
      : b.recount_dt && b.redeem_flag === "N"
      ? `${b.recount_dt} 重算`
      : b.force_redeem_price
      ? `触发价 ${b.force_redeem_price}`
      : "";
    return `
      <div><span class="status-badge ${cls}">${esc(lbl)}</span></div>
      ${showBar ? `<div class="mini-progress"><div class="mini-progress-fill ${d >= 10 ? "fill-danger" : "fill-warn"}" style="width:${pct}%"></div></div>` : ""}
      ${sub ? `<div class="val-sub">${esc(sub)}</div>` : ""}
    `;
  }

  function renderAdjustCell(b) {
    const d = b.adjust_real_days || 0;
    const need = b.adjust_count_days || 15;
    const pct = Math.min(100, Math.round((d / need) * 100));
    let cls = "b-muted", lbl = "未触发";
    if (b.adjust_satisfied) { cls = "b-indigo"; lbl = `已满足 ${d}/${need}天`; }
    else if (b.adjust_cooling) {
      cls = "b-muted";
      lbl = b.adjust_cooling_days > 0 ? `暂不下修(${b.adjust_cooling_days}天)` : "暂不下修";
    } else if (b.adjust_status === "暂无数据") { cls = "b-muted"; lbl = "暂缺"; }
    else if (d > 0) { cls = "b-indigo"; lbl = `下修 ${d}/${need}天`; }

    const showBar = d > 0 && !b.adjust_cooling;
    const pbWarn = b.pb != null && b.pb < 1.0 && d > 0 ? ` · 破净` : "";
    const sub = b.adjust_trig_price ? `触发 ${b.adjust_trig_price}(${b.adjust_ratio || 85}%)${pbWarn}` : "";

    return `
      <div><span class="status-badge ${cls}">${esc(lbl)}</span></div>
      ${showBar ? `<div class="mini-progress"><div class="mini-progress-fill fill-indigo" style="width:${pct}%"></div></div>` : ""}
      ${sub ? `<div class="val-sub">${esc(sub)}</div>` : ""}
    `;
  }

  function renderBondsView() {
    const tbody = $("bondsTbody");
    if (!state.snapshot || !state.snapshot.bonds?.length) {
      tbody.innerHTML = `<tr><td colspan="13" class="empty-cell">服务器暂无当日快照，正在自动抓取中...</td></tr>`;
      return;
    }

    const allPool = state.snapshot.bonds;
    const ranked = applyCustomRule(allPool, state.activeRule);
    state.rankedBonds = ranked;

    $("marketPulse").textContent = `${state.snapshot.trade_date} · 更新 ${state.snapshot.fetched_at.slice(11, 16)}`;
    $("metaSubtitle").textContent = `全市场 ${allPool.length} 只活跃转债 · 强赎与下修双进度 · 大股东锁仓已扣减 ${state.snapshot.source_meta?.major_deducted_count ?? "--"} 只`;
    $("kpiTotalLabel").textContent = state.activeRule.name || "当前规则入选";

    // Bento KPIs
    const inflowCnt = ranked.filter((b) => (b.net_inflow_wan ?? 0) > 0).length;
    const highRisks = ranked.filter((b) => b.risk_level === "high");
    const medRisks = ranked.filter((b) => b.risk_level === "medium");
    const redeemActive = ranked.filter((b) => b.redeem_satisfied || (b.redeem_real_days || 0) > 0 || b.redeem_flag === "Y");
    const redeemHit = ranked.filter((b) => b.redeem_satisfied || b.redeem_flag === "Y");
    const adjustActive = ranked.filter((b) => b.adjust_satisfied || (b.adjust_real_days || 0) > 0);
    const adjustHit = ranked.filter((b) => b.adjust_satisfied);
    const annotatedCnt = ranked.filter((b) => hasNoteContent(getNote(b.bond_code))).length;

    $("kpiTotal").textContent = ranked.length;
    $("kpiInflowMeta").textContent = `主力净流入 ${inflowCnt} 只`;
    $("kpiHighRisk").textContent = highRisks.length;
    $("kpiMedRiskMeta").textContent = `中度关注 ${medRisks.length} 只`;
    $("kpiRedeem").textContent = redeemActive.length;
    $("kpiRedeemMeta").textContent = `已满足 / 公告 ${redeemHit.length} 只`;
    $("kpiAdjust").textContent = adjustActive.length;
    $("kpiAdjustMeta").textContent = `已满足下修 ${adjustHit.length} 只`;
    $("kpiAnnotated").textContent = annotatedCnt;

    // High-risk ticker strip
    const banner = $("highRiskBanner");
    if (highRisks.length > 0) {
      banner.hidden = false;
      $("highRiskBannerItems").innerHTML = highRisks
        .slice(0, 9)
        .map((b) => {
          const topF = (b.risk_flags || []).find((f) => f.level === "high") || b.risk_flags[0];
          return `<button class="alert-chip" data-open-drawer="${esc(b.bond_code)}">${esc(b.bond_name)} · ${esc(topF?.tag || "高风险")}</button>`;
        })
        .join("");
    } else {
      banner.hidden = true;
    }

    // Toolbar filtering & search
    const kw = state.bondSearch.trim().toLowerCase();
    let rows = ranked.filter((b) => {
      if (state.bondFilter === "high_risk" && b.risk_level !== "high") return false;
      if (state.bondFilter === "redeem" && !(b.redeem_satisfied || (b.redeem_real_days || 0) > 0 || b.redeem_flag === "Y")) return false;
      if (state.bondFilter === "adjust" && !(b.adjust_satisfied || (b.adjust_real_days || 0) > 0)) return false;
      if (state.bondFilter === "pre_convert" && !((b.days_to_convert ?? 0) > 0)) return false;
      if (state.bondFilter === "inflow" && !((b.net_inflow_wan ?? -1) > 0)) return false;
      if (state.bondFilter === "neg_premium" && !((b.premium_rt ?? 999) < 0)) return false;
      if (state.bondFilter === "annotated" && !hasNoteContent(getNote(b.bond_code))) return false;

      if (kw) {
        const note = getNote(b.bond_code);
        const hay = [
          b.bond_code, b.bond_name, b.stock_code, b.stock_name,
          b.redeem_status, b.adjust_status, b.convert_dt,
          ...(b.risk_flags || []).map((f) => f.tag),
          note?.note || "", ...(note?.tags || []),
        ].join(" ").toLowerCase();
        if (!hay.includes(kw)) return false;
      }
      return true;
    });

    if (state.headerSortKey) {
      const key = state.headerSortKey;
      const dir = state.headerSortDir === "asc" ? 1 : -1;
      rows.sort((a, b) => {
        let va = key === "rank" ? a._display_rank : getMetricVal(a, key);
        let vb = key === "rank" ? b._display_rank : getMetricVal(b, key);
        if (va === null || va === undefined) va = -Infinity;
        if (vb === null || vb === undefined) vb = -Infinity;
        return (va - vb) * dir;
      });
    }

    document.querySelectorAll("#bondsTable th.sortable").forEach((th) => {
      th.classList.remove("sort-asc", "sort-desc");
      if (state.headerSortKey && th.dataset.sort === state.headerSortKey) {
        th.classList.add(state.headerSortDir === "asc" ? "sort-asc" : "sort-desc");
      }
    });

    if (!rows.length) {
      tbody.innerHTML = `<tr><td colspan="13" class="empty-cell">当前筛选条件下暂无匹配转债</td></tr>`;
      $("tableCountInfo").textContent = `显示 0 / 入选 ${ranked.length} 只`;
      return;
    }

    // Max absolute net inflow for clean proportional flow intensity bars
    const maxAbsFlow = Math.max(100, ...rows.map((r) => Math.abs(r.net_inflow_wan || 0)));

    tbody.innerHTML = rows.map((b) => {
      const chgCls = (b.change_pct ?? 0) > 0 ? "c-up" : (b.change_pct ?? 0) < 0 ? "c-down" : "muted";
      const infCls = (b.net_inflow_wan ?? 0) > 0 ? "c-up" : (b.net_inflow_wan ?? 0) < 0 ? "c-down" : "muted";
      const premCls = (b.premium_rt ?? 0) < 0 ? "c-down" : (b.premium_rt ?? 0) >= 60 ? "c-warn" : "";
      const fl = getEffectiveFloat(b);
      const note = getNote(b.bond_code);

      const flowPct = b.net_inflow_wan != null ? Math.min(100, Math.round((Math.abs(b.net_inflow_wan) / maxAbsFlow) * 100)) : 0;
      const flowBar = b.net_inflow_wan != null
        ? `<div class="flow-bar-track"><div class="flow-bar-fill ${b.net_inflow_wan >= 0 ? "pos" : "neg"}" style="width:${flowPct}%"></div></div>`
        : "";

      const riskHtml = b.risk_flags?.length
        ? `<div class="risk-list">${b.risk_flags.slice(0, 3).map((f) => `<span class="risk-tag risk-${esc(f.level)}" title="${esc(f.detail)}">${esc(f.tag)}</span>`).join("")}</div>`
        : `<span class="muted small">正常</span>`;

      let noteHtml = `<span class="muted small">+ 点击标注</span>`;
      if (hasNoteContent(note)) {
        const star = note.star ? `<span style="color:#f59e0b">★</span>` : "";
        const tags = (note.tags || []).map((t) => `<span class="user-tag">${esc(t)}</span>`).join("");
        noteHtml = `<div class="note-tags-row">${star}${tags}</div>${note.note ? `<div class="note-preview">${esc(note.note)}</div>` : ""}`;
      }

      const scoreHtml = b._score != null ? `<div><span class="score-pill">${b._score.toFixed(1)}</span></div>` : "";

      return `
        <tr class="${b.risk_level === "high" ? "row-high-risk" : ""}" data-open-drawer="${esc(b.bond_code)}">
          <td class="num sticky-rank">
            <div style="font-weight:650;color:var(--muted)">${b._display_rank}</div>
            ${scoreHtml}
          </td>
          <td class="sticky-name">
            <div class="bond-title">
              <span>${esc(b.bond_name)}</span>
              ${b.rating ? `<span class="rating-chip">${esc(b.rating)}</span>` : ""}
            </div>
            <div class="bond-sub">
              <span>${esc(b.bond_code)}</span>
              <span>${esc(b.stock_name || "")}</span>
              ${b.recent_ann_count > 0 ? `<span class="c-warn">公(${b.recent_ann_count})</span>` : ""}
            </div>
          </td>
          <td class="num">
            <div class="val-main ${chgCls}">${fmtNum(b.price, 2)}</div>
            <div class="val-sub ${chgCls}">${fmtSigned(b.change_pct, 2, "%")}</div>
          </td>
          <td class="num">
            <div class="val-main">${fmtVol(b.volume)}</div>
            <div class="val-sub">${fmtAmt(b.amount_wan)} · 换${fmtNum(b.turnover_rt, 0, "%")}</div>
          </td>
          <td class="num">
            <div class="val-main ${infCls}">${fmtSigned(b.net_inflow_wan, 1)}</div>
            <div class="val-sub">${b.net_inflow_ratio != null ? `占比 ${fmtSigned(b.net_inflow_ratio, 2, "%")}` : "--"}</div>
            ${flowBar}
          </td>
          <td class="num">
            <div class="val-main ${premCls}">${fmtNum(b.premium_rt, 2, "%")}</div>
            <div class="val-sub">双低 ${fmtNum(getMetricVal(b, "dblow"), 1)}</div>
          </td>
          <td>${renderConvertDateCell(b)}</td>
          <td>${renderRedeemCell(b)}</td>
          <td>${renderAdjustCell(b)}</td>
          <td class="num">
            <div class="val-main">${fmtNum(b.remaining_scale, 2)}</div>
            <div class="val-sub">${b.orig_scale ? `发 ${fmtNum(b.orig_scale, 2)}` : ""}</div>
          </td>
          <td class="num">
            <div class="val-main ${fl.custom ? "c-accent" : ""}">${fmtNum(fl.value, 2)}</div>
            <div class="val-sub ${(b.major_hold_ratio || 0) >= 15 && !fl.custom && state.floatCaliber === "major" ? "c-warn" : ""}">${esc(fl.sub)}</div>
          </td>
          <td>${riskHtml}</td>
          <td class="col-note">${noteHtml}</td>
        </tr>
      `;
    }).join("");

    $("tableCountInfo").textContent = `显示 ${rows.length} / 规则入选 ${ranked.length} 只（全市场池 ${allPool.length} 只）`;
    renderRuleBar();
  }

  // ---------- Slide-Over Detail & Annotation Drawer ----------
  function openDrawer(code) {
    const b = (state.snapshot?.bonds || []).find((x) => x.bond_code === code);
    if (!b) return;
    state.editingBondCode = code;

    $("drawerTitle").textContent = `${b.bond_name} · ${b.bond_code}`;
    if (b.rating) {
      $("drawerRating").textContent = b.rating;
      $("drawerRating").hidden = false;
    } else {
      $("drawerRating").hidden = true;
    }
    $("drawerSub").textContent = `正股 ${b.stock_name || "--"}(${b.stock_code || "--"}) · 现价 ${fmtNum(b.price, 2)} (${fmtSigned(b.change_pct, 2, "%")}) · 溢价率 ${fmtNum(b.premium_rt, 2, "%")}`;

    // 3 Clause Tiles: Convert Date / Redeem / Adjust
    const convSub = b.days_to_convert > 0 ? `距转股还有 ${b.days_to_convert} 天` : "已进入转股期";
    $("drawerClauses").innerHTML = `
      <div class="clause-tile">
        <div class="clause-tile-lbl">转股日期</div>
        <div class="clause-tile-val">${esc(b.convert_dt || "--")}</div>
        <div class="clause-tile-sub">${convSub}</div>
      </div>
      <div class="clause-tile">
        <div class="clause-tile-lbl">强赎进度 (${esc(b.redeem_source || "主源")})</div>
        <div class="clause-tile-val">${esc(b.redeem_status)}</div>
        <div class="clause-tile-sub">触发价 ${fmtNum(b.force_redeem_price, 2)} · ${b.redeem_real_days || 0}/${b.redeem_count_days || 15}天</div>
      </div>
      <div class="clause-tile">
        <div class="clause-tile-lbl">下修进度 (${esc(b.adjust_source || "主源")})</div>
        <div class="clause-tile-val">${esc(b.adjust_status)}</div>
        <div class="clause-tile-sub">触发价 ${fmtNum(b.adjust_trig_price, 2)} (${b.adjust_ratio || 85}%) · PB ${fmtNum(b.pb, 2)}</div>
      </div>
    `;

    // Actual Circulating Balance Visual Breakdown
    const rem = b.remaining_scale || 0;
    const majorAmt = Math.min(b.major_hold_amt || 0, rem);
    const otherTop = Math.max(0, Math.min(b.top10_hold_amt || 0, rem) - majorAmt);
    const freePct = rem > 0 ? Math.max(0, ((rem - majorAmt - otherTop) / rem) * 100) : 100;
    const majPct = rem > 0 ? (majorAmt / rem) * 100 : 0;
    const othPct = rem > 0 ? (otherTop / rem) * 100 : 0;
    const mHolders = (b.major_holders || []).map((h) => `${esc(h.name)} (${fmtNum(h.ratio, 1, "%")} / ${fmtNum(h.amt, 2)}亿)`).join("；");

    $("drawerFloatCard").innerHTML = `
      <div class="card-head-row">
        <h3>实际流通余额拆解</h3>
        <span class="muted small">持有人报告期 ${esc(b.holder_report_date || "--")}</span>
      </div>
      <div class="float-stack-bar" title="蓝：前十大以外自由流通 | 橙：正股大股东锁仓 | 灰：其他前十大机构">
        <div class="fs-free" style="width:${freePct.toFixed(1)}%"></div>
        <div class="fs-major" style="width:${majPct.toFixed(1)}%"></div>
        <div class="fs-other" style="width:${othPct.toFixed(1)}%"></div>
      </div>
      <div style="font-size:12.5px;display:flex;justify-content:space-between;flex-wrap:wrap;gap:6px">
        <span>剩余规模 <strong>${fmtNum(b.remaining_scale, 2)}亿</strong></span>
        <span>扣大股东 <strong class="c-accent">${fmtNum(b.actual_float_scale, 2)}亿</strong></span>
        <span>扣前十大 <strong>${fmtNum(b.non_top10_float_scale, 2)}亿</strong></span>
      </div>
      <div class="muted small" style="margin-top:6px">
        ${mHolders ? `匹配正股大股东：${mHolders}` : "最新持有人披露中无正股前十大非机构大股东锁仓。"}
      </div>
    `;

    // Risk Card
    const rc = $("drawerRiskCard");
    if (b.risk_flags?.length) {
      rc.hidden = false;
      rc.innerHTML = `
        <h3 style="color:var(--up)">潜在风险归因（${b.risk_flags.length} 项）</h3>
        <ul>${b.risk_flags.map((f) => `<li><strong>${esc(f.tag)}</strong>：${esc(f.detail)}</li>`).join("")}</ul>
      `;
    } else {
      rc.hidden = true;
    }

    // Annotation Form
    const note = getNote(code) || { star: false, tags: [], note: "", custom_float: "" };
    $("noteStar").checked = Boolean(note.star);
    $("noteUpdatedAt").textContent = note.updated_at ? `编辑于 ${note.updated_at}` : "";
    $("noteText").value = note.note || "";
    $("noteCustomFloat").value = note.custom_float != null ? note.custom_float : "";
    $("noteFloatHint").textContent = `自动值：${fmtNum(b.actual_float_scale, 2)} 亿`;

    const presetBtns = Array.from(document.querySelectorAll("#presetTags .tag-opt"));
    const presetSet = new Set(presetBtns.map((x) => x.dataset.tag));
    const curSet = new Set(note.tags || []);
    presetBtns.forEach((btn) => btn.classList.toggle("selected", curSet.has(btn.dataset.tag)));
    $("noteCustomTags").value = (note.tags || []).filter((t) => !presetSet.has(t)).join(", ");

    $("bondDrawer").hidden = false;
  }

  function closeDrawer() {
    $("bondDrawer").hidden = true;
    state.editingBondCode = null;
  }

  function saveDrawerNote() {
    const code = state.editingBondCode;
    if (!code) return;
    const selectedPresets = Array.from(document.querySelectorAll("#presetTags .tag-opt.selected")).map((b) => b.dataset.tag);
    const customTags = $("noteCustomTags").value.split(/[,，\s]+/).map((s) => s.trim()).filter(Boolean);
    const tags = Array.from(new Set([...selectedPresets, ...customTags]));
    const cfRaw = $("noteCustomFloat").value.trim();

    const rec = {
      star: $("noteStar").checked,
      tags,
      note: $("noteText").value.trim(),
      custom_float: cfRaw === "" ? null : Number(cfRaw),
      updated_at: new Date().toLocaleString("zh-CN", { hour12: false }).slice(0, 16),
    };
    if (hasNoteContent(rec)) state.annotations[code] = rec;
    else delete state.annotations[code];

    localStorage.setItem(STORAGE_KEY, JSON.stringify(state.annotations));
    closeDrawer();
    renderBondsView();
    showToast("标注已保存至本机浏览器");
  }

  // ---------- Announcements ----------
  function updateAnnRiskBadge() {
    const curSet = new Set(state.rankedBonds.map((b) => b.bond_code));
    const cnt = state.announcements.filter((a) => (a.risk_level === "high" || a.risk_level === "medium") && (!curSet.size || curSet.has(a.bond_code))).length;
    const badge = $("annRiskBadge");
    badge.hidden = cnt <= 0;
    badge.textContent = cnt > 99 ? "99+" : String(cnt);
  }

  function renderAnnouncementsView() {
    const box = $("annList");
    const curSet = new Set(state.rankedBonds.map((b) => b.bond_code));
    const kw = state.annSearch.trim().toLowerCase();

    const list = state.announcements.filter((a) => {
      const tags = a.event_tags || [];
      if (state.annTag === "risk" && !(a.risk_level === "high" || a.risk_level === "medium")) return false;
      if (state.annTag === "down" && !tags.some((t) => t.includes("下修"))) return false;
      if (state.annTag === "reduce" && !tags.some((t) => t.includes("减持"))) return false;
      if (kw && !`${a.title} ${a.bond_name} ${a.bond_code} ${a.stock_name} ${tags.join(" ")}`.toLowerCase().includes(kw)) return false;
      return true;
    });

    if (!list.length) {
      box.innerHTML = `<div class="empty-card">暂无匹配的新发公告（可切换「全市场转债公告」）</div>`;
      return;
    }

    box.innerHTML = list.map((a) => {
      const tags = (a.event_tags || []).map((t) => {
        const cls = a.risk_level === "high" ? "risk-high" : a.risk_level === "medium" ? "risk-medium" : "risk-low";
        return `<span class="risk-tag ${cls}">${esc(t)}</span>`;
      }).join("");
      const aiHtml = a.ai_summary
        ? `<div class="ann-ai-box"><span class="status-badge b-accent">AI · ${esc(a.ai_sentiment || "解读")}</span><span>${esc(a.ai_summary)}</span></div>`
        : "";
      return `
        <article class="ann-card ann-${esc(a.risk_level || "info")}">
          <div class="ann-meta">
            <div class="ann-meta-left">
              <span class="muted small">${esc(a.notice_date)}</span>
              ${a.bond_name || a.bond_code ? `<span class="ann-bond-pill">${esc(a.bond_name || a.bond_code)} ${esc(a.bond_code)}</span>` : ""}
              ${curSet.has(a.bond_code) ? `<span class="ann-cur-pill">当前榜单</span>` : ""}
              ${tags}
            </div>
            <span class="muted small">${esc(a.category || "")}</span>
          </div>
          <a class="ann-title" href="${esc(a.url)}" target="_blank" rel="noopener noreferrer">${esc(a.title)}</a>
          ${aiHtml}
        </article>
      `;
    }).join("");
  }

  // ---------- Custom Rule Builder Modal ----------
  function openRuleModal() {
    state.draftRule = clone(state.activeRule);
    if (!state.draftRule.sortItems?.length) state.draftRule.sortItems = [{ metric: "volume", dir: "desc", weight: 100 }];
    if (!state.draftRule.filters) state.draftRule.filters = [];
    $("ruleSaveName").value = state.draftRule.builtin ? "" : (state.draftRule.name || "");
    renderRuleModalContent();
    $("ruleModal").hidden = false;
  }

  function renderRuleModalContent() {
    const r = state.draftRule;
    if (!r) return;

    document.querySelectorAll("#ruleModeToggle .seg-btn").forEach((b) => b.classList.toggle("active", b.dataset.mode === r.mode));
    $("ruleCriteriaTitle").textContent = r.mode === "weighted" ? "2. 加权综合打分指标（百分位归一化 0–100 分）" : "2. 多级排序优先级（从上到下生效）";
    $("ruleCriteriaHint").textContent = r.mode === "weighted" ? "不同单位指标自动转成百分位得分按权重加总。" : "优先按第 1 项排序，同值时依次按后续指标排序。";

    const lim = Number(r.limit) || 0;
    document.querySelectorAll("#ruleLimitChips .chip-btn").forEach((b) => b.classList.toggle("active", Number(b.dataset.limit) === lim));
    $("ruleLimitInput").value = lim;

    $("ruleExcludeRedeemed").checked = Boolean(r.excludeRedeemed);
    $("ruleExcludeHighRisk").checked = Boolean(r.excludeHighRisk);
    $("ruleExcludeST").checked = Boolean(r.excludeST);
    $("ruleExcludeAdjustCooling").checked = Boolean(r.excludeAdjustCooling);

    const totalW = r.sortItems.reduce((s, it) => s + Math.max(0, Number(it.weight) || 0), 0) || 1;
    $("ruleSortRows").innerHTML = r.sortItems.map((it, idx) => {
      const opts = METRICS.map((m) => `<option value="${m.key}" ${m.key === it.metric ? "selected" : ""}>${esc(m.label)}</option>`).join("");
      const dirOpts = r.mode === "weighted"
        ? `<option value="desc" ${it.dir === "desc" ? "selected" : ""}>越大越优 ↓</option><option value="asc" ${it.dir === "asc" ? "selected" : ""}>越小越优 ↑</option>`
        : `<option value="desc" ${it.dir === "desc" ? "selected" : ""}>从大到小 ↓</option><option value="asc" ${it.dir === "asc" ? "selected" : ""}>从小到大 ↑</option>`;
      const pct = Math.round(((Math.max(0, Number(it.weight) || 0) / totalW) * 100));
      const wCtrl = r.mode === "weighted"
        ? `<div class="rule-weight-wrap"><span>权重</span><input type="number" min="1" max="100" value="${Number(it.weight) || 20}" data-sort-weight="${idx}" /><span class="muted">(${pct}%)</span></div>`
        : "";
      return `
        <div class="rule-item-row">
          <span class="rule-item-idx">${idx + 1}</span>
          <select class="grow" data-sort-metric="${idx}">${opts}</select>
          <select data-sort-dir="${idx}">${dirOpts}</select>
          ${wCtrl}
          <div class="rule-row-actions">
            ${r.mode === "multi" ? `<button type="button" class="mini-icon-btn" data-sort-up="${idx}">↑</button><button type="button" class="mini-icon-btn" data-sort-down="${idx}">↓</button>` : ""}
            <button type="button" class="mini-icon-btn del" data-sort-del="${idx}">&times;</button>
          </div>
        </div>
      `;
    }).join("");

    $("ruleFilterRows").innerHTML = r.filters.length
      ? r.filters.map((f, idx) => {
          const opts = METRICS.map((m) => `<option value="${m.key}" ${m.key === f.metric ? "selected" : ""}>${esc(m.label)}</option>`).join("");
          return `
            <div class="rule-item-row">
              <select class="grow" data-flt-metric="${idx}">${opts}</select>
              <select data-flt-op="${idx}">
                <option value="<=" ${f.op === "<=" ? "selected" : ""}>≤ 小于等于</option>
                <option value=">=" ${f.op === ">=" ? "selected" : ""}>≥ 大于等于</option>
                <option value="<" ${f.op === "<" ? "selected" : ""}>&lt; 小于</option>
                <option value=">" ${f.op === ">" ? "selected" : ""}>&gt; 大于</option>
              </select>
              <input type="number" step="any" style="width:94px" value="${esc(f.value ?? "")}" placeholder="数值" data-flt-val="${idx}" />
              <button type="button" class="mini-icon-btn del" data-flt-del="${idx}">&times;</button>
            </div>
          `;
        }).join("")
      : `<div class="muted small">暂未添加数值阈值过滤（点击「+ 添加阈值」可限定溢价率、下修天数、实际流通等）</div>`;

    $("savedRulesList").innerHTML = state.savedRules.length
      ? state.savedRules.map((sr) => `<span class="saved-rule-chip"><button type="button" data-load-saved="${esc(sr.id)}">${esc(sr.name)}</button><button type="button" data-del-saved="${esc(sr.id)}">&times;</button></span>`).join("")
      : `<span class="muted small">尚未保存自定义方案</span>`;
  }

  function applyRule(ruleObj, msg = "") {
    state.activeRule = clone(ruleObj);
    state.headerSortKey = null;
    localStorage.setItem(ACTIVE_RULE_KEY, JSON.stringify(state.activeRule));
    renderRuleBar();
    renderBondsView();
    if (state.activeTab === "announcements" || state.annScope === "top50") loadAnnouncements();
    if (msg) showToast(msg);
  }

  // ---------- Export / Import ----------
  function exportCsv() {
    const bonds = state.rankedBonds || [];
    if (!bonds.length) return showToast("暂无数据可导出");
    const headers = [
      "当前排名", "综合评分", "转债代码", "转债简称", "正股简称", "评级", "现价", "涨跌幅(%)",
      "成交量(手)", "成交额(万)", "换手率(%)", "资金净流入(万)", "净流入占比(%)", "溢价率(%)", "双低值",
      "转股日期", "强赎状态", "强赎满足天数", "下修状态", "下修满足天数", "剩余规模(亿)", "实际流通(亿)",
      "潜在风险", "我的标签", "我的标注",
    ];
    const lines = [headers.join(",")];
    for (const b of bonds) {
      const n = getNote(b.bond_code);
      const fl = getEffectiveFloat(b);
      lines.push([
        b._display_rank, b._score ?? "", b.bond_code, b.bond_name, b.stock_name || "", b.rating || "",
        b.price ?? "", b.change_pct ?? "", b.volume ?? "", b.amount_wan ?? "", b.turnover_rt ?? "",
        b.net_inflow_wan ?? "", b.net_inflow_ratio ?? "", b.premium_rt ?? "", getMetricVal(b, "dblow") ?? "",
        b.convert_dt || "", b.redeem_status || "", `${b.redeem_real_days || 0}/${b.redeem_count_days || 15}`,
        b.adjust_status || "", `${b.adjust_real_days || 0}/${b.adjust_count_days || 15}`,
        b.remaining_scale ?? "", fl.value ?? "",
        (b.risk_flags || []).map((f) => f.tag).join(" | "), (n?.tags || []).join(" "), n?.note || "",
      ].map((c) => `"${String(c).replace(/"/g, '""')}"`).join(","));
    }
    const blob = new Blob(["\ufeff" + lines.join("\n")], { type: "text/csv;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `可转债_${(state.activeRule.name || "自定义").replace(/[^\w\u4e00-\u9fa5]/g, "")}_${state.selectedDate || "latest"}.csv`;
    a.click();
    URL.revokeObjectURL(a.href);
    showToast("CSV 表格已导出");
  }

  function exportNotesJson() {
    const payload = { app: "cb-radar", version: 2, exported_at: new Date().toISOString(), annotations: state.annotations, saved_rules: state.savedRules };
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `cb-radar-notes-rules-${new Date().toISOString().slice(0, 10)}.json`;
    a.click();
    URL.revokeObjectURL(a.href);
    showToast("本地标注与自定义规则已导出");
  }

  function importNotesFile(file) {
    const reader = new FileReader();
    reader.onload = () => {
      try {
        const parsed = JSON.parse(String(reader.result || "{}"));
        const incoming = parsed.annotations || parsed;
        if (!incoming || typeof incoming !== "object") throw new Error("invalid");
        state.annotations = { ...state.annotations, ...incoming };
        localStorage.setItem(STORAGE_KEY, JSON.stringify(state.annotations));
        let rc = 0;
        if (Array.isArray(parsed.saved_rules)) {
          const ids = new Set(state.savedRules.map((x) => x.id));
          for (const r of parsed.saved_rules) {
            if (r?.id && !ids.has(r.id)) { state.savedRules.push(r); rc++; }
          }
          localStorage.setItem(SAVED_RULES_KEY, JSON.stringify(state.savedRules));
        }
        renderRuleBar();
        renderBondsView();
        showToast(`已导入 ${Object.keys(incoming).length} 条标注${rc ? `与 ${rc} 套规则` : ""}`);
      } catch {
        showToast("导入失败：请选择有效的 JSON 文件", 3500);
      }
    };
    reader.readAsText(file, "utf-8");
  }

  // ---------- Admin Modal ----------
  async function openAdminModal() {
    $("adminLoginErr").textContent = "";
    $("adminPwdInput").value = "";
    $("cfgNewAdminPwd").value = "";
    if (state.isAdmin) {
      $("adminModalTitle").textContent = "服务端后台配置";
      $("adminLoginPane").hidden = true;
      $("adminConfigPane").hidden = false;
      try {
        const cfg = await apiGet("/api/admin/config");
        $("cfgSiteTitle").value = cfg.site_title || "可转债每日雷达";
        $("cfgSiteNotice").value = cfg.site_notice || "";
        $("cfgScheduleTimes").value = cfg.schedule_times || "15:35,20:30";
        $("cfgAutoSchedule").checked = Boolean(cfg.auto_schedule);
        $("cfgLlmBase").value = cfg.llm_base_url || "https://api.deepseek.com/v1";
        $("cfgLlmModel").value = cfg.llm_model || "deepseek-chat";
        $("cfgLlmKey").value = cfg.llm_api_key || "";
        $("cfgJisiluCookie").value = cfg.jisilu_cookie || "";
      } catch {
        state.isAdmin = false;
        return openAdminModal();
      }
    } else {
      $("adminModalTitle").textContent = "管理员登录";
      $("adminLoginPane").hidden = false;
      $("adminConfigPane").hidden = true;
    }
    $("adminModal").hidden = false;
  }

  // ---------- Theme & Density ----------
  function applyVisualPrefs() {
    document.documentElement.setAttribute("data-theme", state.theme);
    $("tableShell").classList.toggle("compact", state.compact);
    $("densityBtn").textContent = state.compact ? "舒适视图" : "紧凑视图";
  }

  // ---------- Bind Events ----------
  function bindEvents() {
    applyVisualPrefs();

    $("themeToggleBtn").addEventListener("click", () => {
      state.theme = state.theme === "dark" ? "light" : "dark";
      localStorage.setItem(THEME_KEY, state.theme);
      applyVisualPrefs();
    });

    $("densityBtn").addEventListener("click", () => {
      state.compact = !state.compact;
      localStorage.setItem(DENSITY_KEY, state.compact ? "1" : "0");
      applyVisualPrefs();
    });

    // Keyboard shortcut '/' to focus search, 'Escape' to close drawer/modals
    document.addEventListener("keydown", (e) => {
      if (e.key === "/" && !/INPUT|TEXTAREA|SELECT/.test(document.activeElement?.tagName)) {
        e.preventDefault();
        (state.activeTab === "bonds" ? $("bondSearch") : $("annSearch")).focus();
      } else if (e.key === "Escape") {
        closeDrawer();
        $("ruleModal").hidden = true;
        $("adminModal").hidden = true;
      }
    });

    // Tabs
    document.querySelectorAll(".nav-tab").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.activeTab = btn.dataset.tab;
        document.querySelectorAll(".nav-tab").forEach((b) => b.classList.toggle("active", b === btn));
        $("viewBonds").classList.toggle("active", state.activeTab === "bonds");
        $("viewAnnouncements").classList.toggle("active", state.activeTab === "announcements");
        if (state.activeTab === "announcements") loadAnnouncements();
      });
    });

    $("dateSelect").addEventListener("change", async (e) => {
      state.selectedDate = e.target.value;
      await loadSnapshot(state.selectedDate);
      if (state.activeTab === "announcements") await loadAnnouncements();
    });

    // Float caliber switcher
    $("floatCaliberSelect").value = state.floatCaliber;
    $("floatCaliberSelect").addEventListener("change", (e) => {
      state.floatCaliber = e.target.value;
      localStorage.setItem(FLOAT_CALIBER_KEY, state.floatCaliber);
      renderBondsView();
      showToast(state.floatCaliber === "major" ? "实际流通：已切换为扣大股东持仓" : "实际流通：已切换为扣前十大持有人");
    });

    // Rule bar
    $("rulePresetSelect").addEventListener("change", (e) => {
      const f = getAllRules().find((r) => r.id === e.target.value);
      if (f) applyRule(f, `已切换规则：${f.name}`);
    });
    $("resetRuleBtn").addEventListener("click", () => applyRule(BUILTIN_RULES[0], "已恢复默认（成交量前 50）"));
    $("openRuleModalBtn").addEventListener("click", openRuleModal);
    $("closeRuleModal").addEventListener("click", () => ($("ruleModal").hidden = true));
    $("cancelRuleBtn").addEventListener("click", () => ($("ruleModal").hidden = true));
    $("ruleModal").addEventListener("click", (e) => { if (e.target === $("ruleModal")) $("ruleModal").hidden = true; });

    // Rule builder interactions
    document.querySelectorAll("#ruleModeToggle .seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        if (!state.draftRule) return;
        state.draftRule.mode = btn.dataset.mode;
        if (state.draftRule.mode === "weighted" && state.draftRule.sortItems.length === 1) {
          const fk = state.draftRule.sortItems[0].metric;
          const sk = fk === "net_inflow_wan" ? "adjust_real_days" : "net_inflow_wan";
          state.draftRule.sortItems[0].weight = 50;
          state.draftRule.sortItems.push({ metric: sk, dir: METRIC_MAP[sk]?.defaultDir || "desc", weight: 50 });
        }
        renderRuleModalContent();
      });
    });

    document.querySelectorAll("#ruleLimitChips .chip-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        if (!state.draftRule) return;
        state.draftRule.limit = Number(btn.dataset.limit);
        renderRuleModalContent();
      });
    });
    $("ruleLimitInput").addEventListener("input", (e) => {
      if (!state.draftRule) return;
      state.draftRule.limit = Math.max(0, Number(e.target.value) || 0);
      document.querySelectorAll("#ruleLimitChips .chip-btn").forEach((b) => b.classList.toggle("active", Number(b.dataset.limit) === state.draftRule.limit));
    });
    $("ruleExcludeRedeemed").addEventListener("change", (e) => { if (state.draftRule) state.draftRule.excludeRedeemed = e.target.checked; });
    $("ruleExcludeHighRisk").addEventListener("change", (e) => { if (state.draftRule) state.draftRule.excludeHighRisk = e.target.checked; });
    $("ruleExcludeST").addEventListener("change", (e) => { if (state.draftRule) state.draftRule.excludeST = e.target.checked; });
    $("ruleExcludeAdjustCooling").addEventListener("change", (e) => { if (state.draftRule) state.draftRule.excludeAdjustCooling = e.target.checked; });

    $("addSortItemBtn").addEventListener("click", () => {
      if (!state.draftRule) return;
      if (state.draftRule.sortItems.length >= 6) return showToast("最多支持 6 个指标组合");
      const used = new Set(state.draftRule.sortItems.map((x) => x.metric));
      const next = METRICS.find((m) => !used.has(m.key)) || METRICS[0];
      state.draftRule.sortItems.push({ metric: next.key, dir: next.defaultDir, weight: 25 });
      renderRuleModalContent();
    });
    $("addFilterItemBtn").addEventListener("click", () => {
      if (!state.draftRule) return;
      state.draftRule.filters.push({ metric: "premium_rt", op: "<=", value: 40 });
      renderRuleModalContent();
    });

    $("ruleModal").addEventListener("change", (e) => {
      const r = state.draftRule;
      if (!r) return;
      if (e.target.dataset.sortMetric !== undefined) {
        const i = Number(e.target.dataset.sortMetric);
        r.sortItems[i].metric = e.target.value;
        r.sortItems[i].dir = METRIC_MAP[e.target.value]?.defaultDir || "desc";
        renderRuleModalContent();
      } else if (e.target.dataset.sortDir !== undefined) r.sortItems[Number(e.target.dataset.sortDir)].dir = e.target.value;
      else if (e.target.dataset.fltMetric !== undefined) r.filters[Number(e.target.dataset.fltMetric)].metric = e.target.value;
      else if (e.target.dataset.fltOp !== undefined) r.filters[Number(e.target.dataset.fltOp)].op = e.target.value;
    });

    $("ruleModal").addEventListener("input", (e) => {
      const r = state.draftRule;
      if (!r) return;
      if (e.target.dataset.sortWeight !== undefined) {
        r.sortItems[Number(e.target.dataset.sortWeight)].weight = Math.max(0, Number(e.target.value) || 0);
        const totalW = r.sortItems.reduce((s, it) => s + Math.max(0, Number(it.weight) || 0), 0) || 1;
        document.querySelectorAll("[data-sort-weight]").forEach((inp) => {
          const i = Number(inp.dataset.sortWeight);
          const pct = Math.round(((Math.max(0, Number(r.sortItems[i].weight) || 0) / totalW) * 100));
          const sp = inp.parentElement?.querySelector(".muted");
          if (sp) sp.textContent = `(${pct}%)`;
        });
      } else if (e.target.dataset.fltVal !== undefined) {
        r.filters[Number(e.target.dataset.fltVal)].value = e.target.value === "" ? "" : Number(e.target.value);
      }
    });

    $("ruleModal").addEventListener("click", (e) => {
      const r = state.draftRule;
      if (!r) return;
      const btn = e.target.closest("button");
      if (!btn) return;
      if (btn.dataset.sortUp !== undefined) {
        const i = Number(btn.dataset.sortUp);
        if (i > 0) { [r.sortItems[i - 1], r.sortItems[i]] = [r.sortItems[i], r.sortItems[i - 1]]; renderRuleModalContent(); }
      } else if (btn.dataset.sortDown !== undefined) {
        const i = Number(btn.dataset.sortDown);
        if (i < r.sortItems.length - 1) { [r.sortItems[i + 1], r.sortItems[i]] = [r.sortItems[i], r.sortItems[i + 1]]; renderRuleModalContent(); }
      } else if (btn.dataset.sortDel !== undefined) {
        if (r.sortItems.length <= 1) return showToast("至少保留 1 个排序指标");
        r.sortItems.splice(Number(btn.dataset.sortDel), 1);
        renderRuleModalContent();
      } else if (btn.dataset.fltDel !== undefined) {
        r.filters.splice(Number(btn.dataset.fltDel), 1);
        renderRuleModalContent();
      } else if (btn.dataset.loadSaved) {
        const f = state.savedRules.find((x) => x.id === btn.dataset.loadSaved);
        if (f) { state.draftRule = clone(f); $("ruleSaveName").value = f.name; renderRuleModalContent(); }
      } else if (btn.dataset.delSaved) {
        state.savedRules = state.savedRules.filter((x) => x.id !== btn.dataset.delSaved);
        localStorage.setItem(SAVED_RULES_KEY, JSON.stringify(state.savedRules));
        renderRuleModalContent();
        renderRuleBar();
      }
    });

    $("saveCustomRuleBtn").addEventListener("click", () => {
      if (!state.draftRule) return;
      const name = $("ruleSaveName").value.trim();
      if (!name) return showToast("请先输入方案名称");
      const ex = state.savedRules.find((x) => x.name === name);
      const id = ex ? ex.id : `custom_${Date.now()}`;
      const toSave = { ...clone(state.draftRule), id, name, builtin: false };
      if (ex) Object.assign(ex, toSave); else state.savedRules.push(toSave);
      state.draftRule = clone(toSave);
      localStorage.setItem(SAVED_RULES_KEY, JSON.stringify(state.savedRules));
      renderRuleModalContent();
      renderRuleBar();
      showToast(`已保存方案「${name}」`);
    });

    $("modalResetRuleBtn").addEventListener("click", () => { applyRule(BUILTIN_RULES[0], "已恢复默认"); $("ruleModal").hidden = true; });
    $("applyRuleBtn").addEventListener("click", () => {
      if (!state.draftRule) return;
      const nm = $("ruleSaveName").value.trim();
      const matched = getAllRules().find((x) => x.id === state.draftRule.id && x.name === nm);
      const ap = clone(state.draftRule);
      if (!matched) { ap.id = "custom_temp"; ap.name = nm || "自定义规则"; ap.builtin = false; }
      applyRule(ap, `已应用规则：${ap.name}`);
      $("ruleModal").hidden = true;
    });

    // Bento cards & Filter pills
    document.querySelectorAll(".bento-card[data-quick-filter]").forEach((c) => {
      c.addEventListener("click", () => {
        state.bondFilter = c.dataset.quickFilter;
        document.querySelectorAll("#bondFilterPills .pill").forEach((p) => p.classList.toggle("active", p.dataset.filter === state.bondFilter));
        renderBondsView();
      });
    });
    document.querySelectorAll("#bondFilterPills .pill").forEach((pill) => {
      pill.addEventListener("click", () => {
        state.bondFilter = pill.dataset.filter;
        document.querySelectorAll("#bondFilterPills .pill").forEach((p) => p.classList.toggle("active", p === pill));
        renderBondsView();
      });
    });
    $("bondSearch").addEventListener("input", (e) => { state.bondSearch = e.target.value; renderBondsView(); });

    // Column sort override
    document.querySelectorAll("#bondsTable th.sortable").forEach((th) => {
      th.addEventListener("click", () => {
        const k = th.dataset.sort;
        if (state.headerSortKey === k) state.headerSortDir = state.headerSortDir === "asc" ? "desc" : "asc";
        else { state.headerSortKey = k; state.headerSortDir = (k === "rank" || k === "days_to_convert") ? "asc" : "desc"; }
        renderBondsView();
      });
    });

    // Open Drawer on row / alert chip click
    document.addEventListener("click", (e) => {
      const target = e.target.closest("[data-open-drawer]");
      if (target) openDrawer(target.dataset.openDrawer);
    });
    $("closeDrawerBtn").addEventListener("click", closeDrawer);
    $("cancelNoteBtn").addEventListener("click", closeDrawer);
    $("saveNoteBtn").addEventListener("click", saveDrawerNote);
    $("clearNoteBtn").addEventListener("click", () => {
      if (!state.editingBondCode) return;
      delete state.annotations[state.editingBondCode];
      localStorage.setItem(STORAGE_KEY, JSON.stringify(state.annotations));
      closeDrawer();
      renderBondsView();
      showToast("已清空该条标注");
    });
    $("bondDrawer").addEventListener("click", (e) => { if (e.target === $("bondDrawer")) closeDrawer(); });
    document.querySelectorAll("#presetTags .tag-opt").forEach((b) => b.addEventListener("click", () => b.classList.toggle("selected")));

    // Export / Import
    $("exportCsvBtn").addEventListener("click", exportCsv);
    $("exportNotesBtn").addEventListener("click", exportNotesJson);
    $("importNotesBtn").addEventListener("click", () => $("importNotesInput").click());
    $("importNotesInput").addEventListener("change", (e) => { const f = e.target.files?.[0]; if (f) importNotesFile(f); e.target.value = ""; });

    // Announcements
    document.querySelectorAll("#annScopePills .pill").forEach((p) => {
      p.addEventListener("click", () => {
        state.annScope = p.dataset.scope;
        document.querySelectorAll("#annScopePills .pill").forEach((x) => x.classList.toggle("active", x === p));
        loadAnnouncements();
      });
    });
    document.querySelectorAll("#annTagPills .pill").forEach((p) => {
      p.addEventListener("click", () => {
        state.annTag = p.dataset.tag;
        document.querySelectorAll("#annTagPills .pill").forEach((x) => x.classList.toggle("active", x === p));
        renderAnnouncementsView();
      });
    });
    $("annSearch").addEventListener("input", (e) => { state.annSearch = e.target.value; renderAnnouncementsView(); });

    // Admin Controls
    $("adminBtn").addEventListener("click", openAdminModal);
    $("closeAdminModal").addEventListener("click", () => ($("adminModal").hidden = true));
    $("cancelAdminBtn").addEventListener("click", () => ($("adminModal").hidden = true));
    $("adminModal").addEventListener("click", (e) => { if (e.target === $("adminModal")) $("adminModal").hidden = true; });

    $("adminLoginSubmit").addEventListener("click", async () => {
      try {
        await apiPost("/api/admin/login", { password: $("adminPwdInput").value });
        state.isAdmin = true;
        await loadMeta();
        openAdminModal();
        showToast("管理员登录成功");
      } catch (e) {
        $("adminLoginErr").textContent = e.message;
      }
    });
    $("adminPwdInput").addEventListener("keydown", (e) => { if (e.key === "Enter") $("adminLoginSubmit").click(); });

    $("adminLogoutBtn").addEventListener("click", async () => {
      await apiPost("/api/admin/logout");
      state.isAdmin = false;
      $("adminModal").hidden = true;
      await loadMeta();
      showToast("已安全退出管理登录");
    });

    $("saveAdminCfgBtn").addEventListener("click", async () => {
      try {
        await apiPost("/api/admin/config", {
          site_title: $("cfgSiteTitle").value.trim() || "可转债每日雷达",
          site_notice: $("cfgSiteNotice").value.trim(),
          schedule_times: $("cfgScheduleTimes").value.trim() || "15:35,20:30",
          auto_schedule: $("cfgAutoSchedule").checked,
          llm_base_url: $("cfgLlmBase").value.trim(),
          llm_model: $("cfgLlmModel").value.trim(),
          llm_api_key: $("cfgLlmKey").value.trim(),
          jisilu_cookie: $("cfgJisiluCookie").value.trim(),
          new_admin_password: $("cfgNewAdminPwd").value.trim(),
        });
        $("adminModal").hidden = true;
        await loadMeta();
        showToast("后台配置已安全保存");
      } catch (e) {
        showToast("保存失败：" + e.message, 3500);
      }
    });

    $("adminRefreshBtn").addEventListener("click", async () => {
      try {
        await apiPost("/api/admin/refresh", { run_llm: false });
        await loadMeta();
        showToast("已启动后台全市场抓取");
      } catch (e) {
        showToast(e.message, 3500);
      }
    });

    $("aiAnalyzeBtn").addEventListener("click", async () => {
      const btn = $("aiAnalyzeBtn");
      btn.disabled = true;
      btn.textContent = "AI 解读中...";
      try {
        const codes = state.annScope === "top50" ? state.rankedBonds.slice(0, 100).map((b) => b.bond_code) : null;
        const res = await apiPost("/api/admin/announcements/analyze", { codes });
        showToast(res.message || "AI 解读完成");
        await loadAnnouncements();
      } catch (e) {
        showToast(e.message, 4000);
      } finally {
        btn.disabled = false;
        btn.textContent = "AI 解读当前公告";
      }
    });

    const llmPresets = {
      deepseek: { base: "https://api.deepseek.com/v1", model: "deepseek-chat" },
      qwen: { base: "https://dashscope.aliyuncs.com/compatible-mode/v1", model: "qwen-plus" },
      openai: { base: "https://api.openai.com/v1", model: "gpt-4o-mini" },
    };
    document.querySelectorAll("[data-llm-preset]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const p = llmPresets[btn.dataset.llmPreset];
        if (p) { $("cfgLlmBase").value = p.base; $("cfgLlmModel").value = p.model; }
      });
    });
  }

  async function init() {
    bindEvents();
    await loadMeta();
    await loadSnapshot();
    await loadAnnouncements();
  }

  init();
})();
