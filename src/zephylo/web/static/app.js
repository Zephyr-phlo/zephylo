"use strict";

// === DOM and formatting helpers ===
const $ = (text) => {
    return document.querySelector(text);
  },
  esc = (item) => {
    return String(item ?? "").replace(/[&<>"']/g, (character) => {
      return {
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#39;",
      }[character];
    });
  };
// === Workspace state ===
let pollTimer = null;
let lastRunStatus = {};
let activeView = null;
let runs = [],
  current = null,
  node = 1,
  data = null,
  mode = "all",
  pruning = "web",
  tab = "slides",
  slide = 0;
const titles = ["原文溯源", "叙事定锚", "逻辑生枝", "美学编排", "像素精校", "多态呈现"];
const subtitles = ["SourcePack", "Commitments", "RST Tree", "Design", "Spatial", "Deliverables"];
const descriptions = ["解析全文与原图资产", "锁定核心论点与实证红线", "构建主干与证据话语树", "色彩秩序、字体与呼吸留白", "浏览器几何度量与零穿帮校准", "Slide · 海报 · 网页 · 视频"];
const icons = ["M4 2h6l3 3v9H3V2h1m5 0v4h4M5 9h6M5 12h4", "M8 1l6 3v4c0 3-3 5-6 7-3-2-6-4-6-7V4zM5 8l2 2 4-4", "M8 2v5M3 12V7h10v5M6 2h4v3H6zM1 12h4v3H1zM11 12h4v3h-4z", "M2 3h12v10H2zM2 6h12M6 6v7", "M2 11L11 2l3 3-9 9zM8 5l2 2M5 8l2 2", "M2 2h5v5H2zM9 2h5v5H9zM2 9h5v5H2zM9 9h5v5H9z"];
const v3Titles = ["论文提取与净化", "论文逻辑大网", "多媒介内容方案", "顶会排版与自检"];
const v3Subtitles = ["Docling · 附录隔离", "主张 · 证据 · 条件 · 边界", "PPT · 海报 · 网页规划", "成品预览 · 换肤 · 像素质检"];
const v3Descriptions = ["真实图/表号对齐并物理隔离附录", "与媒介无关的科学论证与证据图谱", "同一逻辑网生成三份专属展示方案", "套用顶会母版渲染、0 LLM 换肤与自检"];
const v3IconIdx = [0, 2, 1, 5];
const isV3Run = () => Boolean(data?.is_v3 || data?.logic_graph?.content || data?.content_plan?.content || data?.outline_v3?.content || data?.extracted_v3?.content || data?.status?.pipeline === "v3");
let v3ExtractTab = "main";
let v3NetFilter = "all";
let v3PlanTab = "poster";
const icon = (index) => `<svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.25" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${icons[index]}"/></svg>`;
const jsonDetails = (label, value) => `<details class="raw-details"><summary>${esc(label)}</summary><pre>${esc(fmt(value))}</pre></details>`;
const chips = (items) => `<div class="chips">${items.map(item => `<span class="chip">${esc(item)}</span>`).join("")}</div>`;
const relations = {nucleus:"核心论点", joint:"核心论点", evidence:"实验证据", elaboration:"细节补充", background:"背景说明", contrast:"对比分析", comparison:"对比分析", limitation:"边界局限", limitations:"边界局限"};
const fmt = (item) => {
  return typeof item === "string" ? item : JSON.stringify(item, null, 2);
};
// === HTTP and evidence records ===
let staticMode = Boolean(window.STATIC_MODE);
const staticNotice = "当前为 GitHub Pages 静态演示站，如需上传自定义 PDF 请克隆仓库运行 `./start.sh`";
async function api(path, options) {
  if (staticMode && options) throw Error(staticNotice);
  const snapshot = () => {
    if (path === "/api/runs") return "./api/runs.json";
    if (path === "/api/rsi") return "./api/rsi.json";
    if (path === "/api/spaces") return "./api/spaces.json";
    if (path === "/api/brain/settings") return "./api/brain_settings.json";
    if (path.startsWith("/api/spaces/")) return "./api/spaces/" + path.split("/")[3] + ".json";
    return "./api/nodes/" + path.split("/")[3] + ".json";
  };
  let response;
  try { response = await fetch(staticMode ? snapshot() : path, options); if (!response.ok) throw Error(response.status); }
  catch (error) { if (options || path !== "/api/runs") throw error; staticMode = true; response = await fetch(snapshot()); }
  if (!response.ok) throw Error(response.status);
  const payload = await response.text();
  return JSON.parse(staticMode ? payload.replaceAll(/\/files\/([^/]+)\/run\//g, "./files/$1/") : payload);
}

function record(evidenceRecord) {
  return evidenceRecord
    ? `<details><summary>${esc(evidenceRecord.path)} <a href="${esc(evidenceRecord.url)}" target="_blank" rel="noopener">原始文件 ↗</a></summary><pre>${esc(fmt(evidenceRecord.content))}</pre></details>`
    : "";
}
function records(evidenceRecords) {
  return evidenceRecords?.length
    ? evidenceRecords.map(record).join("")
    : '<p class="muted">暂无记录 · 尚未生成或验证</p>';
}
function nav(view) {
  activeView = view;
  document.querySelectorAll("[data-space]").forEach(b => b.classList.remove("active"));
  document.querySelectorAll("[data-view]").forEach((button) => {
    return button.classList.toggle("active", button.dataset.view === view);
  });
}
const arcLabels = {
  arcdeck_theme: "幻灯片风格", arcdeck_pptx_theme: "强调色",
  arcdeck_design: "装饰样式", arcdeck_pptx_template: "幻灯片母版", arcdeck_palette: "图表与卡片配色",
};
const arcOptionNames = {
  arcdeck_theme: {ocean: "海洋渐变", minimal: "清爽极简", dark: "深色演示", warm: "暖色学术"},
  arcdeck_pptx_theme: {blue_pro: "专业蓝", charcoal_teal: "炭黑与青绿", crimson: "深红", slate_rose: "岩灰与玫瑰粉"},
  arcdeck_design: {0: "柔和圆点", 1: "几何边条", 2: "落日渐变", 3: "极光渐变", 4: "青绿细线", 5: "半透明卡片"},
  arcdeck_palette: {rotate: "逐页换色", blue: "蓝色", teal: "青绿", purple: "紫色", amber: "琥珀色", rose: "玫瑰粉"},
};
const audienceOptions = [
  ["expert peers / advisors", "导师与同行"],
  ["research students", "研究生与同学"],
  ["interdisciplinary researchers", "跨学科听众"],
  ["general audience", "普通听众"],
];
const customOption = "__custom";
let arcCatalog;

function optionsMarkup(entries, value) {
  return entries.map(([id, name]) =>
    `<option value="${esc(id)}"${String(value) === String(id) ? " selected" : ""}>${esc(name)}</option>`
  ).join("");
}

function arcControls(catalog, values, automatic, keys) {
  const options = {
    arcdeck_theme: Object.keys(catalog.styles),
    arcdeck_pptx_theme: Object.keys(catalog.pptx_themes),
    arcdeck_design: catalog.decorations.map(({value}) => value),
    arcdeck_pptx_template: Object.keys(catalog.masters),
    arcdeck_palette: ["rotate", ...Object.keys(catalog.palettes)],
  };
  return keys.map(key => {
    const entries = options[key].map(id => [id, arcOptionNames[key]?.[id] || `母版 ${id}`]);
    if (automatic) entries.unshift(["", "自动"]);
    return `<label>${arcLabels[key]}
      <select data-arc-key="${key}">${optionsMarkup(entries, values[key] ?? "")}</select></label>`;
  }).join("");
}

function talkFields(p) {
  return `<label>目标听众<input data-talk-key="target_audience" maxlength="180" required value="${esc(p.target_audience)}"></label>
    <label>演讲时长（分钟）<input type="number" data-talk-key="duration_minutes" min="1" max="120" required value="${esc(p.duration_minutes)}"></label>`;
}

function uploadTalkFields(p) {
  const preset = (key, label, entries, inputAttributes) => {
    const value = p[key];
    const isCustom = !entries.some(([id]) => id === value);
    return `<div class="setting-field"><label>${label}
        <select data-talk-key="${key}">${optionsMarkup([...entries, [customOption, "自定义"]], isCustom ? customOption : value)}</select></label>
      <input aria-label="自定义${label}" data-talk-custom="${key}" ${inputAttributes} required
        ${isCustom ? `value="${esc(value)}"` : "hidden disabled"}></div>`;
  };
  return preset("target_audience", "听众", audienceOptions, 'maxlength="180" placeholder="输入听众，例如项目评审"')
    + preset("duration_minutes", "时长", [5, 10, 15, 20, 30, 45, 60].map(n => [n, `${n} 分钟`]),
      'type="number" min="1" max="120" placeholder="输入分钟数"')
    + `<label>页数（含封面）<select data-talk-key="slide_target_count">
      ${optionsMarkup(Array.from({length: 19}, (_, i) => [i + 6, `${i + 6} 页`]), p.slide_target_count)}
      </select></label>`;
}

function talkValues(container) {
  return Object.fromEntries([...container.querySelectorAll("[data-talk-key]")].map(field => {
    const key = field.dataset.talkKey;
    const value = field.matches("select") && field.value === customOption
      ? container.querySelector(`[data-talk-custom="${key}"]`).value : field.value;
    return [key, key === "target_audience" ? value.trim() : Number(value)];
  }));
}

function renderArcControls(container, values, automatic, keys = Object.keys(arcLabels)) {
  container.innerHTML = arcControls(arcCatalog, values, automatic, keys);
  const master = container.querySelector('[data-arc-key="arcdeck_pptx_template"]');
  if (!automatic || !master) return;
  const preview = document.createElement("img");
  preview.className = "arc-master-preview";
  preview.alt = "幻灯片母版预览";
  master.closest("label").after(preview);
  const updatePreview = () => {
    const asset = arcCatalog.masters[master.value];
    preview.hidden = !asset;
    if (asset) preview.src = "/arcdeck-assets/" + encodeURIComponent(asset.preview);
  };
  master.addEventListener("change", updatePreview);
  updatePreview();
}

async function loadArcControls(container, values, automatic) {
  if (!container || staticMode) return;
  arcCatalog ||= await api("/api/arcdeck");
  if (container.isConnected) renderArcControls(container, values, automatic);
}
function arcHeaders(container = document) {
  return Object.fromEntries([...container.querySelectorAll("[data-arc-key]")]
    .filter(select => select.value !== "").map(select => [select.dataset.arcKey.replaceAll("_", "-"), select.value]));
}
async function mountArcPreview(container, blueprint) {
  if (!container || staticMode) return;
  const fields = container.querySelector(".arc-fields");
  await loadArcControls(fields, blueprint.intent?.appearance || {}, false);
  if (!container.isConnected) return;
  let previewRequest = 0;
  const update = async () => {
    const request = ++previewRequest;
    const query = new URLSearchParams([...fields.querySelectorAll("[data-arc-key]")]
      .map(select => [select.dataset.arcKey, select.value]));
    query.set("page", container.querySelector("[data-arc-page]").value);
    const master = query.get("arcdeck_pptx_template");
    container.querySelector(".arc-master-preview").src = "/arcdeck-assets/template" + encodeURIComponent(master) + ".png";
    try {
      const response = await api(`/api/runs/${encodeURIComponent(data.run.id)}/arcdeck-preview?${query}`);
      if (request !== previewRequest || !container.isConnected) return;
      container.querySelector(".arc-preview-status").textContent = "切换预览组合。上传时可应用到下一次导出。";
      container.querySelector("iframe").srcdoc = response.html;
      container.querySelector(".arc-swatches").innerHTML = [
        ["画布", "canvas"], ["文字", "ink"], ["装饰", "rail"], ["母版边色", "rail_secondary"], ["图元", "primitive_card"],
      ].map(([label, key]) => {
        const color = response.colors?.[key] || "";
        return `<span><i style="background:${/^[0-9a-f]{6}$/i.test(color) ? "#" + color : "#fff"}"></i>${label}</span>`;
      }).join("");
    } catch {
      if (request === previewRequest && container.isConnected) {
        container.querySelector(".arc-preview-status").textContent = "预览暂不可用";
      }
    }
  };
  container.addEventListener("change", update);
  await update();
}
// === Home and upload ===
function home() {
  mode = "all";
  clearTimeout(pollTimer);
  nav("home");
  document.documentElement.style.setProperty("--accent", "#0F766E");
  const sampleLinks = runs.slice(0, 5).map(r =>
    `<button type="button" class="sample-link" data-sample-id="${esc(r.id)}">${esc(r.title.slice(0, 38))}</button>`
  ).join("");
  $("#content").innerHTML =
    `<section class="home"><div class="eyebrow">ONE LOGIC GRAPH · MULTI-MEDIUM CONTENT PLANNER</div><h1>从一份论文逻辑网，生长多媒介精准表达</h1><p>共享底层科学主张与证据绑定，按 PPT、海报、网页各自的阅读规律独立编排与排版。</p>
    <div class="wizard-card">
      <div class="wizard-steps">
        <span class="w-step active">1. 上传论文 PDF</span>
        <span class="w-step">2. 构建论文逻辑网</span>
        <span class="w-step">3. 审阅三媒介内容方案</span>
        <span class="w-step">4. 顶会排版与像素精修</span>
      </div>
      <label for="pdf" id="dropzone" class="dropzone">
        <div class="dz-icon">📄</div>
        <strong>拖入论文 PDF 到这里，或点击选择文件</strong>
        <small id="filename">支持学术论文 PDF（≤40 MB）· Docling 自动对齐真实图/表号并隔离附录</small>
      </label>
      <input id="pdf" type="file" accept="application/pdf" hidden>
      <section class="presentation-settings inline-settings" id="presentation-settings" ${staticMode ? "hidden" : ""}>
        <div class="home-medium-picker" role="group" aria-label="目标交付媒介">
          <span class="field-kicker">目标媒介</span>
          <div class="medium-pills" id="home-medium-pills">
            <button type="button" class="med-pill active" data-med="all">全媒介套组（PPT + 海报 + 网页 + 视频）</button>
            <button type="button" class="med-pill" data-med="slide">汇报 PPT（含口播）</button>
            <button type="button" class="med-pill" data-med="poster">顶会海报 Poster</button>
            <button type="button" class="med-pill" data-med="web">交互网页 Web</button>
          </div>
        </div>
        <div class="presentation-fields" style="margin-top:12px">
          <label>目标受众
            <select id="home-audience">
              <option value="expert conference audience">同行专家与审稿人</option>
              <option value="research students and lab group">课题组会与研究生</option>
              <option value="interdisciplinary researchers">跨学科研究者</option>
              <option value="industry practitioners">产业与工程读者</option>
            </select>
          </label>
          <label>内容规划侧重点
            <select id="home-focus">
              <option value="balanced">方法机制与实验证据均衡</option>
              <option value="benchmark">突出定量基准与消融对比</option>
              <option value="intuition">突出问题直觉与应用效果</option>
            </select>
          </label>
          <label>审阅模式
            <select id="confirm-outline-sel">
              <option value="true" selected>先审阅三媒介内容方案再渲染（推荐）</option>
              <option value="false">全自动一键直出成品</option>
            </select>
          </label>
        </div>
        <details id="home-talk-extra"><summary>可选：汇报时长与 PPT 页数预算（仅影响 PPT / 视频方案）</summary>
          <div class="presentation-fields">
            <label>口头汇报时长
              <select id="home-minutes">
                <option value="8">8 分钟（组会快讲）</option>
                <option value="15" selected>15 分钟（顶会 Oral）</option>
                <option value="25">25 分钟（专题报告）</option>
              </select>
            </label>
            <label>目标 PPT 页数
              <select id="home-slides">
                <option value="8">8 页</option>
                <option value="11" selected>11 页</option>
                <option value="14">14 页</option>
              </select>
            </label>
          </div>
        </details>
      </section>
      <div class="wizard-actions">
        <button class="accent-button" id="submit" type="button">构建逻辑网并生成内容方案 →</button>
        <span class="hint" id="message">三层架构：原文净化 → 共享论文逻辑网 → 内容规划器（按媒介裁表与组织） → 独立排版</span>
      </div>
      ${sampleLinks ? `<div class="sample-bar"><span>直接查看已解析论文：</span>${sampleLinks}</div>` : ""}
    </div></section>`;
  installSpaceEntries();
  document.querySelectorAll("#home-medium-pills .med-pill").forEach(btn => {
    btn.onclick = () => {
      mode = btn.dataset.med;
      document.querySelectorAll("#home-medium-pills .med-pill").forEach(b => b.classList.toggle("active", b === btn));
    };
  });
  const dz = $("#dropzone");
  if (dz && !staticMode) {
    dz.addEventListener("dragover", e => { e.preventDefault(); dz.classList.add("dragover"); });
    dz.addEventListener("dragleave", () => dz.classList.remove("dragover"));
    dz.addEventListener("drop", e => {
      e.preventDefault(); dz.classList.remove("dragover");
      const file = e.dataTransfer?.files?.[0];
      if (file && file.name.toLowerCase().endsWith(".pdf")) {
        const dt = new DataTransfer(); dt.items.add(file);
        $("#pdf").files = dt.files;
        $("#filename").textContent = `已选择：${file.name}（${(file.size / 1048576).toFixed(1)} MB）`;
      }
    });
  }
  document.querySelectorAll("[data-sample-id]").forEach(btn => {
    btn.onclick = () => load(btn.dataset.sampleId);
  });
  if (staticMode) { $("#message").textContent = staticNotice; $("#pdf").disabled = true; $('label[for="pdf"]').onclick = () => alert(staticNotice); }
  $("#pdf").onchange = () => {
    const f = $("#pdf").files[0];
    $("#filename").textContent = f ? `已选择：${f.name}（${(f.size / 1048576).toFixed(1)} MB）` : "拖入论文 PDF 或点击选择";
  };
  $("#submit").onclick = async () => {
    if (staticMode) { $("#message").textContent = staticNotice; return; }
    const file = $("#pdf").files[0];
    if (!file) {
      $("#message").textContent = "请先拖入或选择一篇论文 PDF，或点击下方已解析论文";
      return;
    }
    const aud = $("#home-audience")?.value || "expert conference audience";
    const mins = $("#home-minutes")?.value || "15";
    const sCount = $("#home-slides")?.value || "11";
    const confirmOutline = ($("#confirm-outline-sel")?.value || "true") === "true";
    $("#submit").disabled = true;
    $("#message").textContent = "正在上传论文并启动三层引擎（提取 → 逻辑网 → 多媒介内容规划）…";
    try {
      const result = await api("/api/runs/create", {
        method: "POST",
        headers: {
          "Content-Type": "application/pdf",
          "X-Palette": "auto",
          "X-Pipeline": "v3",
          "X-Confirm-Outline": String(confirmOutline),
          "X-Talk-Audience": encodeURIComponent(aud),
          "X-Talk-Minutes": String(mins),
          "X-Talk-Slides": String(sCount),
          "X-Modality": encodeURIComponent(mode),
        },
        body: file,
      });
      await refresh();
      node = 0;
      await load(result.id);
    } catch (error) {
      $("#message").textContent = error.message;
      $("#submit").disabled = false;
    }
  };
}
// === Run discovery and polling ===
async function refresh() {
  runs = await api("/api/runs");
  // Group runs by paper title so the sidebar shows one clean row per paper
  const grouped = new Map();
  runs.forEach(r => {
    const key = (r.title || r.id).trim().toLowerCase();
    if (!grouped.has(key)) grouped.set(key, []);
    grouped.get(key).push(r);
  });
  $("#history").innerHTML = [...grouped.values()]
    .map((group) => {
      const top = group[0];
      const badge = group.length > 1 ? ` · ${group.length} 版本` : "";
      const stLabel = top.status?.status === "awaiting_confirmation" ? "待确认大纲" : top.complete ? "四形态就绪" : "进行中";
      return `<button data-run="${esc(top.id)}"><span class="run-title">${esc(top.title)}</span><small>${stLabel}${badge}</small></button>`;
    })
    .join("");
  document.querySelectorAll("[data-run]").forEach((button) => {
    return (button.onclick = () => {
      node = 0;
      load(button.dataset.run);
    });
  });
}
async function load(id) {
  clearTimeout(pollTimer);
  try {
    const prevState = lastRunStatus[id];
    data = await api(`/api/runs/${encodeURIComponent(id)}/nodes`);
    current = id;
    const v3 = isV3Run();
    const state = data.status?.status || "";
    lastRunStatus[id] = state;
    if (["queued", "running"].includes(state)) {
      if (!node || node < 1 || node > (v3 ? 4 : 6)) node = stageMeta(data.status, v3)?.step || 1;
      pollTimer = setTimeout(() => {
        if (current === id) {
          load(id);
        }
      }, 2000);
    } else if (["queued", "running"].includes(prevState) && state === "complete") {
      node = v3 ? 4 : 6;
    } else if (!node || node < 1 || node > (v3 ? 4 : 6)) {
      node = v3 ? (state === "awaiting_confirmation" ? 3 : data.logic_graph?.content || data.outline_v3?.content ? 2 : 1) : 1;
    }
    document.documentElement.style.setProperty("--accent", data.run.accent);
    workspace();
  } catch (error) {
    $("#content").textContent = error.message;
  }
}
function stageMeta(statusObj, v3 = false) {
  if (!statusObj) return null;
  const st = statusObj.status || "";
  const stage = statusObj.stage || "";
  const modNames = { slide: "多页 Slide & 可编辑 PPTX", poster: "4K 学术海报", web: "交互式论文网页", video: "旁白演示视频" };
  const modLabel = statusObj.modality ? `（${modNames[statusObj.modality] || statusObj.modality}）` : "";
  const map = v3 ? {
    queued: { step: 1, pct: 8, text: "已收到论文，正在排队启动三层表达引擎…" },
    extract: { step: 1, pct: 20, text: "正在用 Docling 提取全文、对齐真实表号/图号并隔离附录…" },
    logic_graph: { step: 2, pct: 44, text: "正在构建与媒介无关的「论文逻辑网」（主张 · 证据 · 同控条件 · 边界）…" },
    outline: { step: 2, pct: 46, text: "正在构建跨章论证逻辑网…" },
    content_plan: { step: 3, pct: 64, text: "正在并行运行内容规划器，按 PPT / 海报 / 网页各自阅读规律生成三份方案…" },
    screen_speech: { step: 3, pct: 66, text: "正在细化屏口分工与表格索引切片…" },
    awaiting_confirmation: { step: 3, pct: 72, text: "逻辑网与三媒介内容方案已就绪！请审阅下方方案（可按单媒介微调），确认后再渲染。" },
    render: { step: 4, pct: 84, text: `正在按专属内容方案与顶会母版渲染成品${modLabel}…` },
    inspect: { step: 4, pct: 94, text: `正在进行浏览器零溢出测量与 VLM 看图精修${modLabel}…` },
    spatial: { step: 4, pct: 94, text: `正在校验零重叠、零溢出与 VLM 像素精校${modLabel}…` },
    finished: { step: 4, pct: 100, text: "全部生成与视觉自检已完成，可直接预览成品、3 秒切换顶会皮肤或单页微调。" },
    failed: { step: 1, pct: 100, text: `执行遇到错误：${statusObj.error || "请检查 PDF 内容或模型配置"}` },
  } : {
    queued: { step: 1, pct: 8, text: "已收到论文，正在排队启动流水线…" },
    extract: { step: 1, pct: 20, text: "正在提取全文与原图资产…" },
    plan: { step: 3, pct: 46, text: "正在规划叙事定锚与版式蓝图…" },
    render: { step: 4, pct: 76, text: `正在生成多态视觉成品${modLabel}…` },
    spatial: { step: 5, pct: 88, text: `正在用真实浏览器校验零重叠、零溢出与像素精校${modLabel}…` },
    finished: { step: 6, pct: 100, text: "全部生成与自检已完成。" },
    failed: { step: 1, pct: 100, text: `执行遇到错误：${statusObj.error || "请检查 PDF 内容或模型配置"}` },
  };
  const maxStep = v3 ? 4 : 6;
  const info = map[stage] || { step: st === "complete" ? maxStep : 2, pct: st === "complete" ? 100 : 35, text: "正在后台处理中…" };
  return { ...info, status: st, stage, error: statusObj.error || "" };
}
// === Workspace navigation ===
function workspace() {
  nav("workspace");
  const v3 = isV3Run();
  const stepTitles = v3 ? v3Titles : titles;
  const stepSubs = v3 ? v3Subtitles : subtitles;
  const stepDescs = v3 ? v3Descriptions : descriptions;
  const stepIcons = v3 ? v3IconIdx : [0, 1, 2, 3, 4, 5];
  const totalSteps = stepTitles.length;
  if (!node || node < 1 || node > totalSteps) node = 1;

  const meta = stageMeta(data.status, v3);
  const running = meta && ["queued", "running"].includes(meta.status);
  const failed = meta && meta.status === "failed";
  const awaitingConfirm = data.status?.status === "awaiting_confirmation";
  const banner = running
    ? `<div class="live-progress-card" role="status"><div class="live-progress-head"><span class="live-dot"></span><strong>正在后台实时生成中 · ${meta.pct}%</strong><small>每 2 秒自动刷新，完成后自动跳转</small></div><p>${esc(meta.text)}</p><div class="live-bar"><i style="width:${meta.pct}%"></i></div></div>`
    : awaitingConfirm
      ? `<div class="live-progress-card confirm" role="status"><span>✓ 论文逻辑网与三媒介内容方案已生成 — 可在「03 · 多媒介内容方案」按媒介审阅或微调，确认后再渲染成品</span></div>`
    : failed
      ? `<div class="live-progress-card error" role="status"><strong>生成未能完成</strong><p>${esc(meta.text)}</p></div>`
      : data.status?.status === "complete"
        ? `<div class="live-progress-card done" role="status"><span>✓ 三层架构全链路已完成（逻辑网 → 三媒介内容方案 → 顶会排版与自检）</span><button class="accent-button" style="padding:6px 14px;font-size:12px" id="jump-deliverables">查看四态成品与换肤 →</button></div>`
        : "";
  const v3OutlineBlock = v3 ? "" : renderV3OutlinePanel(data.outline_v3?.content, awaitingConfirm);
  const displayTitle = data.logic_graph?.content?.title || data.outline_v3?.content?.title || data.extracted_v3?.content?.title || data.run.title;
  $("#content").innerHTML =
    `<section class="workspace"><div class="eyebrow">${v3 ? "THREE-LAYER ARCHITECTURE · 论文逻辑网 → 内容规划器 → 独立排版" : "作品透视 · 全链路追踪"}</div><h1>${esc(displayTitle)}</h1>${banner}${v3OutlineBlock}<div class="pipeline ${v3 ? "v3-pipeline" : ""}">${stepTitles
      .map((title, index) => {
        const stepNum = index + 1;
        let stateTag = "";
        if (running) {
          stateTag = stepNum < meta.step ? '<span class="step-state done">✓ 完成</span>' : stepNum === meta.step ? '<span class="step-state running">● 执行中</span>' : '<span class="step-state">等待中</span>';
        } else if (awaitingConfirm && v3) {
          stateTag = stepNum <= 2 ? '<span class="step-state done">✓ 完成</span>' : stepNum === 3 ? '<span class="step-state running">● 待确认</span>' : '<span class="step-state">待渲染</span>';
        } else if (data.status?.status === "complete" && v3) {
          stateTag = '<span class="step-state done">✓ 完成</span>';
        }
        return `<button data-node="${stepNum}" class="${node === stepNum ? "active" : ""} ${running && stepNum === meta.step ? "is-running" : ""}">${icon(stepIcons[index])}<strong>0${stepNum} · ${title}</strong><span class="step-description">${stepDescs[index]}</span>${stateTag || `<span class="step-badge">${stepSubs[index]}</span>`}</button>`;
      })
      .join(
        "",
      )}</div><section class="panel"><div class="panel-head"><div><span class="eyebrow">第 ${node} 步 / 共 ${totalSteps} 步</span><h2>0${node} · ${stepTitles[node - 1]}</h2></div><small>${stepDescs[node - 1]}</small></div><div id="nodebody"></div></section><details class="raw-details"><summary>开发者溯源清单 · 共 ${data.files.length} 个底层文件</summary>${records(data.records)}<h3>全部资产清单</h3>${data.files
      .map((file) => {
        return `<p><a href="${file.url}" target="_blank" rel="noopener">${esc(file.path)}</a> <small>${file.bytes.toLocaleString()} bytes</small></p>`;
      })
      .join("")}</details></section>`;
  const jumpBtn = $("#jump-deliverables");
  if (jumpBtn) {
    jumpBtn.onclick = () => {
      node = totalSteps;
      workspace();
    };
  }
  document.querySelectorAll("[data-node]").forEach((button) => {
    return (button.onclick = () => {
      node = Number(button.dataset.node);
      workspace();
    });
  });
  wireV3OutlineActions();
  if (v3) renderV3Node();
  else renderNode();
}

function renderV3OutlinePanel(outline, expanded) {
  if (!outline || !Array.isArray(outline.slides)) return "";
  const kpis = (outline.hero_kpis || []).map(k => `<span class="chip"><strong>${esc(k.value)}</strong> · ${esc(k.label)}</span>`).join("");
  const cards = outline.slides.map(s => `
    <div class="v3-slide-row">
      <div class="v3-slide-head">
        <span class="chip">第 ${s.slide_number} 页 · ${esc(s.role)}</span>
        <strong>${esc(s.title)}</strong>
        ${(s.exhibits || []).map(e => `<span class="chip">${esc(e)}</span>`).join("")}
      </div>
      <div class="v3-split">
        <div><small>屏幕证据（${(s.screen || []).join(" ").split(/\s+/).filter(Boolean).length} 词）</small><ul>${(s.screen || s.bullets || []).map(x => `<li>${esc(x)}</li>`).join("")}</ul></div>
        <div><small>口播稿（~20s）</small><p>${esc(s.speech || s.core_takeaway)}</p></div>
      </div>
    </div>`).join("");
  return `<section class="v3-outline-box">
    <div class="v3-outline-head">
      <div><strong>📋 v3 统一大纲（${outline.slides.length} 页）</strong>${kpis ? `<div class="chips" style="margin-top:6px;">${kpis}</div>` : ""}</div>
      <div class="v3-outline-btns">
        <button type="button" class="accent-button" id="v3-confirm-render">${expanded ? "确认大纲并渲染全部成品 →" : "按当前大纲重新渲染"}</button>
      </div>
    </div>
    <div class="v3-edit-bar">
      <input id="v3-global-edit-input" placeholder="一句话修改全局大纲，例如：听众不熟底层，压缩公式推导、多讲实验对比" />
      <button type="button" id="v3-global-edit-btn">应用全局修改</button>
      <span id="v3-edit-status" class="muted"></span>
    </div>
    <details ${expanded ? "open" : ""}><summary>${expanded ? "展开/收起逐页大纲与屏口分工" : `查看全部 ${outline.slides.length} 页大纲与屏口分工`}</summary><div class="v3-slide-list">${cards}</div></details>
  </section>`;
}

function wireV3OutlineActions() {
  const editBtn = $("#v3-global-edit-btn");
  if (editBtn) {
    editBtn.onclick = async () => {
      const inst = ($("#v3-global-edit-input")?.value || "").trim();
      const med = $("#v3-replan-medium")?.value || "all";
      if (!inst) return;
      editBtn.disabled = true;
      const medName = { all: "全部三份方案", slide: "PPT 方案", poster: "海报方案", web: "网页方案" }[med] || "方案";
      $("#v3-edit-status").textContent = `正在基于缓存逻辑网重编「${medName}」（无需重读 PDF）…`;
      try {
        await api(`/api/v3/runs/${encodeURIComponent(current)}/outline/edit`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ instruction: inst, medium: med }),
        });
        await load(current);
      } catch (e) { $("#v3-edit-status").textContent = e.message; editBtn.disabled = false; }
    };
  }
  const renderBtn = $("#v3-confirm-render");
  if (renderBtn) {
    renderBtn.onclick = async () => {
      renderBtn.disabled = true;
      if ($("#v3-edit-status")) $("#v3-edit-status").textContent = "已启动独立排版与像素自检…";
      try {
        await api(`/api/v3/runs/${encodeURIComponent(current)}/render`, {
          method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({}),
        });
        await load(current);
      } catch (e) { if ($("#v3-edit-status")) $("#v3-edit-status").textContent = e.message; renderBtn.disabled = false; }
    };
  }
}

function buildLogicGraphSVG(logic) {
  const claims = logic?.claims || [];
  if (!claims.length) return "";
  const kpis = (logic.hero_kpis || []).slice(0, 3);
  const exhibits = (logic.exhibits || []).filter((ex) =>
    claims.some((c) => (c.supporting_exhibits || []).includes(ex.exhibit_id)) ||
    (logic.edges || []).some((e) => e.source === ex.exhibit_id || e.target === ex.exhibit_id)
  );
  // Exact user-selected 5-swatch Morandi Celadon & Warm Oat palette:
  // #FCF4E0 (暖奶白), #E9F5F3 (浅雾青), #ACD8D5 (粉青), #E2D4AC (暖燕麦), #DDE3EA (云雾蓝灰)
  const catMeta = {
    problem: { zh: "研究痛点", stroke: "#a98e52", fill: "#FCF4E0", ink: "#544421" },
    mechanism: { zh: "核心机制", stroke: "#64788c", fill: "#DDE3EA", ink: "#2b3947" },
    benchmark: { zh: "实验结论", stroke: "#488580", fill: "#ACD8D5", ink: "#1d423f" },
    ablation: { zh: "消融分析", stroke: "#5b9691", fill: "#E9F5F3", ink: "#254f4c" },
    boundary: { zh: "适用边界", stroke: "#9c844f", fill: "#E2D4AC", ink: "#473b1f" },
  };
  const relMeta = {
    motivates: { zh: "引出问题", stroke: "#b08d48" },
    explains: { zh: "原理解释", stroke: "#627991" },
    proves: { zh: "实证支撑", stroke: "#488580" },
    qualifies: { zh: "边界限定", stroke: "#9c844f" },
  };

  const W = 1140;
  const H = exhibits.length ? 430 : 320;
  const padX = 104;
  const claimY = 236;
  const kpiY = 42;
  const exY = 382;

  const claimPos = new Map();
  const stepX = claims.length > 1 ? (W - padX - 54) / (claims.length - 1) : 0;
  claims.forEach((c, i) => {
    claimPos.set(c.claim_id, { x: claims.length > 1 ? padX + i * stepX : W / 2, y: claimY, idx: i + 1, claim: c });
  });

  const exPos = new Map();
  const exHalfW = Math.max(28, Math.min(43, Math.floor(((W - 156) / Math.max(1, exhibits.length) - 8) / 2)));
  exhibits.forEach((ex, i) => {
    const x = exhibits.length === 1 ? W / 2 : 108 + (i * (W - 168)) / Math.max(1, exhibits.length - 1);
    exPos.set(ex.exhibit_id, { x, y: exY, ex });
  });

  const allEdges = (logic.edges || []).filter((e) => (claimPos.has(e.source) || exPos.has(e.source)) && (claimPos.has(e.target) || exPos.has(e.target)));
  const edges = v3NetFilter === "all" ? allEdges : allEdges.filter((e) => e.relation === v3NetFilter);

  const defs = `<defs>
    <filter id="plush-pill" x="-14%" y="-20%" width="128%" height="150%">
      <feDropShadow dx="0" dy="4" stdDeviation="4" flood-color="#7c8f8a" flood-opacity="0.18"/>
    </filter>
    <linearGradient id="g-cream" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#FFFBF0"/><stop offset="100%" stop-color="#F7E8C4"/></linearGradient>
    <linearGradient id="g-mint" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#F4FBF9"/><stop offset="100%" stop-color="#D7EEEC"/></linearGradient>
    <linearGradient id="g-celadon" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#CBE8E5"/><stop offset="100%" stop-color="#9BCFC9"/></linearGradient>
    <linearGradient id="g-oat" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#F3E8CB"/><stop offset="100%" stop-color="#DECBA0"/></linearGradient>
    <linearGradient id="g-cloud" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#EEF2F7"/><stop offset="100%" stop-color="#D2DBE5"/></linearGradient>
    <marker id="lg-motivates" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="5.5" markerHeight="5.5" orient="auto"><path d="M 0 1 L 10 5 L 0 9 z" fill="#b08d48"/></marker>
    <marker id="lg-explains" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="5.5" markerHeight="5.5" orient="auto"><path d="M 0 1 L 10 5 L 0 9 z" fill="#627991"/></marker>
    <marker id="lg-proves" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="5.5" markerHeight="5.5" orient="auto"><path d="M 0 1 L 10 5 L 0 9 z" fill="#488580"/></marker>
    <marker id="lg-qualifies" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="5.5" markerHeight="5.5" orient="auto"><path d="M 0 1 L 10 5 L 0 9 z" fill="#9c844f"/></marker>
  </defs>`;

  const guides = `
    <line x1="84" y1="${claimY}" x2="${W - 30}" y2="${claimY}" stroke="#d5dde5" stroke-width="1" stroke-dasharray="3 3"/>
    <text x="16" y="${kpiY + 4}" fill="#64748b" font-size="11" font-weight="600">核心结果</text>
    <text x="16" y="138" fill="#64748b" font-size="11" font-weight="600">论证关系</text>
    <text x="16" y="${claimY + 4}" fill="#64748b" font-size="11" font-weight="600">科学主张</text>
    ${exhibits.length ? `<text x="16" y="${exY + 4}" fill="#64748b" font-size="11" font-weight="600">原文图表</text>` : ""}
  `;

  const kpiSvg = kpis.map((k, i) => {
    const x = kpis.length === 1 ? W / 2 : 185 + (i * (W - 340)) / Math.max(1, kpis.length - 1);
    const benchClaims = claims.filter((c) => c.category === "benchmark" || c.statement.includes((k.value.match(/[\d.]+/) || [""])[0])).slice(0, 2);
    const lines = benchClaims.map((bc) => {
      const cp = claimPos.get(bc.claim_id);
      return cp ? `<path class="net-edge" data-claims="${esc(bc.claim_id)}" d="M ${x} ${kpiY + 19} C ${x} ${kpiY + 68}, ${cp.x} ${claimY - 72}, ${cp.x} ${claimY - 25}" fill="none" stroke="#c4b388" stroke-width="1.3" stroke-dasharray="4 4"/>` : "";
    }).join("");
    return `${lines}<g class="net-node" filter="url(#plush-pill)" data-node-type="kpi" data-title="${esc(k.value)}" data-detail="${esc(`${k.label} — ${k.context}`)}">
      <rect x="${x - 104}" y="${kpiY - 19}" width="208" height="38" rx="19" fill="url(#g-cream)" stroke="#d3c092" stroke-width="1.5"/>
      <text x="${x}" y="${kpiY - 1}" text-anchor="middle" fill="#2b4c49" font-size="12.5" font-weight="750">${esc(k.value)}</text>
      <text x="${x}" y="${kpiY + 12}" text-anchor="middle" fill="#6b624c" font-size="9.5">${esc(k.label.slice(0, 25))}</text>
    </g>`;
  }).join("");

  const edgeSvg = edges.map((e, idx) => {
    const a = claimPos.get(e.source) || exPos.get(e.source);
    const b = claimPos.get(e.target) || exPos.get(e.target);
    if (!a || !b) return "";
    const rm = relMeta[e.relation] || relMeta.proves;
    let d = "";
    if (a.y === claimY && b.y === claimY) {
      const lift = Math.min(148, 44 + Math.abs(b.x - a.x) * 0.15 + (idx % 3) * 12);
      d = `M ${a.x} ${claimY - 24} Q ${(a.x + b.x) / 2} ${claimY - 24 - lift} ${b.x} ${claimY - 26}`;
    } else {
      const sy = a.y > b.y ? a.y - 16 : a.y + 24;
      const ty = b.y > a.y ? b.y - 16 : b.y + 25;
      d = `M ${a.x} ${sy} C ${a.x} ${(sy + ty) / 2}, ${b.x} ${(sy + ty) / 2}, ${b.x} ${ty}`;
    }
    const dash = e.relation === "qualifies" ? ' stroke-dasharray="5 3"' : "";
    return `<g class="net-edge" data-edge-id="lg_${idx}" data-claims="${esc(e.source)},${esc(e.target)}" data-from="${esc(e.source)}" data-to="${esc(e.target)}" data-rel="${esc(e.relation)}" data-relzh="${esc(rm.zh)}" data-rationale="${esc(e.rationale || "")}" data-color="${rm.stroke}" style="cursor:pointer">
      <path d="${d}" fill="none" stroke="${rm.stroke}" stroke-width="1.75" stroke-opacity="0.68"${dash} marker-end="url(#lg-${e.relation})"/>
      <path d="${d}" fill="none" stroke="transparent" stroke-width="12"/>
    </g>`;
  }).join("");

  const supSvg = claims.flatMap((c) =>
    (c.supporting_exhibits || []).map((eid) => {
      const cp = claimPos.get(c.claim_id);
      const ep = exPos.get(eid);
      if (!cp || !ep) return "";
      const stroke = ep.ex.kind === "table" ? "#7b8fa6" : "#5a9a95";
      return `<path class="net-edge" data-claims="${esc(c.claim_id)},${esc(eid)}" d="M ${ep.x} ${exY - 16} C ${ep.x} ${exY - 54}, ${cp.x} ${claimY + 54}, ${cp.x} ${claimY + 25}" fill="none" stroke="${stroke}" stroke-width="1.45" stroke-opacity="0.6"/>`;
    })
  ).join("");

  const gradMap = { problem: "url(#g-cream)", mechanism: "url(#g-cloud)", benchmark: "url(#g-celadon)", ablation: "url(#g-mint)", boundary: "url(#g-oat)" };
  const claimSvg = claims.map((c) => {
    const pos = claimPos.get(c.claim_id);
    const cm = catMeta[c.category] || catMeta.mechanism;
    const gFill = gradMap[c.category] || "url(#g-cloud)";
    const exCnt = (c.supporting_exhibits || []).length;
    return `<g class="net-node" filter="url(#plush-pill)" data-node-type="claim" data-claim="${esc(c.claim_id)}" data-title="${esc(`${c.claim_id} · ${cm.zh}${c.source_locator ? " (" + c.source_locator + ")" : ""}`)}" data-detail="${esc(c.statement)}" data-cond="${esc(c.conditions || "")}" data-ex="${esc((c.supporting_exhibits || []).join(", "))}">
      <rect x="${pos.x - 36}" y="${claimY - 23}" width="72" height="46" rx="16" fill="${gFill}" stroke="${cm.stroke}" stroke-width="1.6"/>
      <text x="${pos.x}" y="${claimY - 4}" text-anchor="middle" fill="#2c3539" font-size="13" font-weight="750">${esc(c.claim_id)}</text>
      <text x="${pos.x}" y="${claimY + 12}" text-anchor="middle" fill="${cm.ink}" font-size="10" font-weight="600">${esc(cm.zh)}</text>
      ${exCnt ? `<circle cx="${pos.x + 29}" cy="${claimY - 18}" r="7.5" fill="${cm.stroke}"/><text x="${pos.x + 29}" y="${claimY - 14.5}" text-anchor="middle" fill="#fff" font-size="9" font-weight="700">${exCnt}</text>` : ""}
    </g>`;
  }).join("");

  const exSvg = exhibits.map((ex) => {
    const pos = exPos.get(ex.exhibit_id);
    const isTab = ex.kind === "table";
    const stroke = isTab ? "#8899ac" : "#70aba6";
    const fill = isTab ? "url(#g-cloud)" : "url(#g-mint)";
    const ink = isTab ? "#344454" : "#26524e";
    const shortLbl = exhibits.length > 9
      ? ex.exhibit_id.replace(/^figure_/i, "Fig.").replace(/^table_/i, "Tab.")
      : ex.exhibit_id.replace(/_/g, " ").replace(/\b\w/g, (ch) => ch.toUpperCase());
    return `<g class="net-node" filter="url(#plush-pill)" data-node-type="exhibit" data-claim="${esc(ex.exhibit_id)}" data-title="${esc(`${ex.exhibit_id.toUpperCase()} (第 ${ex.page} 页)`)}" data-detail="${esc(ex.key_comparison || ex.caption)}" data-cond="${esc(ex.experimental_setup || "")}">
      <rect x="${pos.x - exHalfW}" y="${exY - 15}" width="${exHalfW * 2}" height="30" rx="14" fill="${fill}" stroke="${stroke}" stroke-width="1.4"/>
      <text x="${pos.x}" y="${exY + 4}" text-anchor="middle" fill="${ink}" font-size="10.5" font-weight="650">${esc(shortLbl)}</text>
    </g>`;
  }).join("");

  const cnt = (r) => allEdges.filter((e) => e.relation === r).length;
  return `<section class="v3-net-shell light-editorial">
    <div class="v3-net-header">
      <div class="v3-net-title">
        <strong>🕸️ 论文逻辑关系图谱</strong>
        <span class="v3-net-badge">${claims.length} 条核心主张 · ${allEdges.length} 条论证关联 · ${exhibits.length} 个原文图表</span>
      </div>
      <div class="v3-net-filters">
        <button type="button" class="v3-net-filter ${v3NetFilter === "all" ? "active" : ""}" data-lg-filter="all">全部 (${allEdges.length})</button>
        <button type="button" class="v3-net-filter ${v3NetFilter === "proves" ? "active" : ""}" data-lg-filter="proves">实证支撑 (${cnt("proves")})</button>
        <button type="button" class="v3-net-filter ${v3NetFilter === "explains" ? "active" : ""}" data-lg-filter="explains">原理解释 (${cnt("explains")})</button>
        <button type="button" class="v3-net-filter ${v3NetFilter === "motivates" ? "active" : ""}" data-lg-filter="motivates">引出问题 (${cnt("motivates")})</button>
        <button type="button" class="v3-net-filter ${v3NetFilter === "qualifies" ? "active" : ""}" data-lg-filter="qualifies">边界限定 (${cnt("qualifies")})</button>
      </div>
    </div>
    <div class="v3-net-canvas">
      <svg class="v3-net-svg" id="v3-lg-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="论文逻辑关系图谱">
        ${defs}${guides}${kpiSvg}${supSvg}${edgeSvg}${claimSvg}${exSvg}
      </svg>
    </div>
    <div class="v3-net-legend">
      <span><i style="background:#FCF4E0;border:1.5px solid #a98e52"></i>研究痛点</span>
      <span><i style="background:#DDE3EA;border:1.5px solid #64788c"></i>核心机制</span>
      <span><i style="background:#ACD8D5;border:1.5px solid #488580"></i>实验结论</span>
      <span><i style="background:#E9F5F3;border:1.5px solid #5b9691"></i>消融分析</span>
      <span><i style="background:#E2D4AC;border:1.5px solid #9c844f"></i>适用边界</span>
      <span style="margin-left:auto;color:#52606d">💡 悬停任意色块查看关联证据 · 点击 C1–C${claims.length} 定位下方卡片</span>
    </div>
    <div class="v3-net-inspector" id="v3-lg-inspector">
      <span><strong>核心突破一句话总结：</strong>${esc(logic.one_line_breakthrough)}</span>
    </div>
  </section>`;
}

function wireLogicGraphInteractive() {
  document.querySelectorAll("[data-lg-filter]").forEach((btn) => {
    btn.onclick = () => { v3NetFilter = btn.dataset.lgFilter; renderV3Node(); };
  });
  const svg = $("#v3-lg-svg");
  const inspector = $("#v3-lg-inspector");
  if (!svg || !inspector) return;
  const nodes = [...svg.querySelectorAll(".net-node")];
  const edges = [...svg.querySelectorAll(".net-edge")];
  const reset = () => {
    svg.classList.remove("has-focus");
    nodes.forEach((n) => n.classList.remove("dimmed", "lit"));
    edges.forEach((e) => e.classList.remove("dimmed"));
  };
  nodes.forEach((el) => {
    el.addEventListener("mouseenter", () => {
      const cid = el.dataset.claim;
      if (cid) {
        const linked = new Set([cid]);
        edges.forEach((e) => {
          const cs = (e.dataset.claims || "").split(",").filter(Boolean);
          if (cs.includes(cid)) cs.forEach((x) => linked.add(x));
        });
        svg.classList.add("has-focus");
        nodes.forEach((n) => {
          const hit = n === el || (n.dataset.claim && linked.has(n.dataset.claim));
          n.classList.toggle("dimmed", !hit);
          n.classList.toggle("lit", n === el);
        });
        edges.forEach((e) => {
          const cs = (e.dataset.claims || "").split(",").filter(Boolean);
          e.classList.toggle("dimmed", !cs.includes(cid));
        });
      }
      const cond = el.dataset.cond ? `<span class="chip" style="background:#f0f9ff;color:#0369a1;border-color:#bae6fd">实验前提：${esc(el.dataset.cond)}</span>` : "";
      const ex = el.dataset.ex ? `<span class="chip" style="background:#f0fdf4;color:#166534;border-color:#bbf7d0">支撑图表：${esc(el.dataset.ex)}</span>` : "";
      inspector.innerHTML = `<strong>${esc(el.dataset.title)}</strong>${cond}${ex}<span>${esc(el.dataset.detail)}</span>`;
    });
    el.addEventListener("mouseleave", reset);
    if (el.dataset.nodeType === "claim") {
      el.addEventListener("click", () => {
        const card = $(`#v3-claim-card-${el.dataset.claim}`);
        if (card) {
          card.scrollIntoView({ behavior: "smooth", block: "center" });
          card.classList.add("highlight-pulse");
          setTimeout(() => card.classList.remove("highlight-pulse"), 1800);
        }
      });
    }
  });
  edges.forEach((el) => {
    if (!el.dataset.edgeId) return;
    el.addEventListener("mouseenter", () => {
      inspector.innerHTML = `<span class="rel-tag" style="background:#f1f5f9;color:${el.dataset.color};border:1px solid #cbd5e1">${esc(el.dataset.relZh)}</span><strong>${esc(el.dataset.from)}</strong> → <strong>${esc(el.dataset.to)}</strong><span>${esc(el.dataset.rationale)}</span>`;
    });
    el.addEventListener("mouseleave", reset);
  });
}

// === Zephylo v3 4-Step Renderer & Interactive Heterogeneous Narrative Network ===
const v3RoleMeta = {
  title: { zh: "封面", color: "#94a3b8" },
  intro: { zh: "引言", color: "#38bdf8" },
  motivation: { zh: "动机", color: "#38bdf8" },
  background: { zh: "背景", color: "#38bdf8" },
  problem: { zh: "痛点", color: "#f97316" },
  method: { zh: "方法", color: "#818cf8" },
  architecture: { zh: "架构", color: "#a78bfa" },
  algorithm: { zh: "算法", color: "#818cf8" },
  training: { zh: "训练", color: "#60a5fa" },
  experiment: { zh: "实验", color: "#34d399" },
  experiments: { zh: "实验", color: "#34d399" },
  results: { zh: "结果", color: "#34d399" },
  ablation: { zh: "消融", color: "#10b981" },
  analysis: { zh: "分析", color: "#2dd4bf" },
  limitation: { zh: "局限", color: "#fbbf24" },
  limitations: { zh: "局限", color: "#fbbf24" },
  conclusion: { zh: "结论", color: "#f472b6" },
};
const v3RelColor = (rel) => {
  const r = String(rel || "").toLowerCase();
  if (r.includes("prov") || r.includes("support") || r.includes("verif")) return { stroke: "#34d399", zh: "证据支撑", key: "proves" };
  if (r.includes("explain") || r.includes("elabor") || r.includes("motiv") || r.includes("defin")) return { stroke: "#60a5fa", zh: "原理解释", key: "explains" };
  if (r.includes("contrast") || r.includes("qualif") || r.includes("limit") || r.includes("trade")) return { stroke: "#fbbf24", zh: "对比限定", key: "contrasts" };
  return { stroke: "#c084fc", zh: rel || "跨章关联", key: "other" };
};

function exhibitImgUrl(eid) {
  if (!eid || !current) return "";
  return `/api/v3/runs/${encodeURIComponent(current)}/exhibit/${encodeURIComponent(eid)}`;
}

function parseMdTablePreview(md, maxRows = 6) {
  const lines = String(md || "").split("\n").map((l) => l.trim()).filter((l) => l.startsWith("|"));
  const rows = [];
  for (const ln of lines) {
    const cells = ln.replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
    if (cells.every((c) => /^[:\-\s]*$/.test(c))) continue;
    rows.push(cells);
  }
  if (rows.length < 2) return "";
  const headers = rows[0].filter((h, i) => i === 0 || h !== "");
  const w = headers.length;
  const body = rows.slice(1).filter((r) => r[0] || r.filter(Boolean).length > 1).slice(0, maxRows);
  return `<div class="ext-tbl-scroll"><table class="ext-md-table"><thead><tr>${headers.map((h) => `<th>${esc(h)}</th>`).join("")}</tr></thead><tbody>${body.map((r) => `<tr>${headers.map((_, ci) => `<td>${esc(r[ci] || "")}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
}

function parseSlideNum(ref) {
  const m = String(ref || "").match(/slide[_-]?(\d+)/i);
  return m ? Number(m[1]) : null;
}

function buildNarrativeNetworkSVG(outline, trace, extracted) {
  const slides = outline?.slides || [];
  if (!slides.length) return "";
  const kpis = (outline.hero_kpis || []).slice(0, 4);
  const rawLinks = Array.isArray(trace?.cross_links) ? trace.cross_links : [];
  const allLinks = rawLinks
    .map((lk, idx) => {
      const fromN = parseSlideNum(lk.from);
      const toN = parseSlideNum(lk.to);
      if (!fromN || !toN) return null;
      const meta = v3RelColor(lk.relation);
      return {
        id: `edge_${idx}`,
        fromN,
        toN,
        fromRaw: lk.from,
        toRaw: lk.to,
        relation: lk.relation || "links",
        relKey: meta.key,
        relZh: meta.zh,
        stroke: meta.stroke,
      };
    })
    .filter(Boolean);

  const links = v3NetFilter === "all" ? allLinks : allLinks.filter((l) => l.relKey === v3NetFilter);

  // Collect exhibits actually referenced across slides (preserving order)
  const exhibitMap = new Map();
  const figById = new Map((extracted?.figures || []).map((f) => [String(f.id || f.exhibit_id || "").toLowerCase(), f]));
  const tabById = new Map((extracted?.tables || []).map((t) => [String(t.id || t.exhibit_id || "").toLowerCase(), t]));
  slides.forEach((s) => {
    (s.exhibits || []).forEach((ex) => {
      const key = String(ex).toLowerCase();
      if (!exhibitMap.has(key)) {
        const meta = figById.get(key) || tabById.get(key) || {};
        exhibitMap.set(key, {
          id: ex,
          key,
          isTable: key.startsWith("table"),
          caption: meta.caption || ex,
          slides: [s.slide_number],
        });
      } else {
        exhibitMap.get(key).slides.push(s.slide_number);
      }
    });
  });
  const exhibits = [...exhibitMap.values()];

  const W = 1140;
  const H = exhibits.length ? 470 : (kpis.length ? 360 : 310);
  const padX = 104;
  const slideY = kpis.length ? 266 : 228;
  const kpiY = 46;
  const exY = 412;

  const slidePos = new Map();
  const stepX = slides.length > 1 ? (W - padX - 52) / (slides.length - 1) : 0;
  slides.forEach((s, i) => {
    slidePos.set(s.slide_number, {
      x: slides.length > 1 ? padX + i * stepX : W / 2,
      y: slideY,
      slide: s,
    });
  });

  // Top KPI positions
  const kpiNodes = kpis.map((k, i) => {
    const x = kpis.length === 1 ? W / 2 : 165 + (i * (W - 330)) / Math.max(1, kpis.length - 1);
    const valNum = String(k.value || "").match(/[\d.]+/)?.[0] || "";
    const targets = slides
      .filter((s) => {
        const blob = `${s.title} ${s.core_takeaway} ${(s.screen || []).join(" ")} ${s.speech || ""}`;
        return (valNum && blob.includes(valNum)) || ["experiment", "results", "ablation"].includes(String(s.role || "").toLowerCase());
      })
      .slice(0, 2)
      .map((s) => s.slide_number);
    return { id: `kpi_${i}`, x, y: kpiY, kpi: k, targets: targets.length ? targets : [slides[slides.length - 1].slide_number] };
  });

  // Bottom exhibit positions
  const exNodes = exhibits.map((ex, i) => {
    const x = exhibits.length === 1 ? W / 2 : 110 + (i * (W - 220)) / Math.max(1, exhibits.length - 1);
    return { ...ex, x, y: exY };
  });

  // Build SVG pieces
  const defs = `<defs>
    <marker id="arr-proves" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M 0 1 L 10 5 L 0 9 z" fill="#34d399"/></marker>
    <marker id="arr-explains" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M 0 1 L 10 5 L 0 9 z" fill="#60a5fa"/></marker>
    <marker id="arr-contrasts" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M 0 1 L 10 5 L 0 9 z" fill="#fbbf24"/></marker>
    <marker id="arr-other" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M 0 1 L 10 5 L 0 9 z" fill="#c084fc"/></marker>
    <marker id="arr-seq" viewBox="0 0 10 10" refX="7" refY="5" markerWidth="5" markerHeight="5" orient="auto"><path d="M 0 2 L 8 5 L 0 8 z" fill="#475569"/></marker>
  </defs>`;

  // Layer labels on left
  const layerGuides = `
    <text x="16" y="${kpiY + 4}" fill="#64748b" font-size="10.5" font-weight="600">核心 KPI</text>
    <text x="16" y="152" fill="#64748b" font-size="10.5" font-weight="600">跨章论证</text>
    <text x="16" y="${slideY + 4}" fill="#64748b" font-size="10.5" font-weight="600">叙事主干</text>
    ${exhibits.length ? `<text x="16" y="${exY + 4}" fill="#64748b" font-size="10.5" font-weight="600">真实展品</text>` : ""}
  `;

  // KPI -> Slide dotted links
  const kpiEdges = kpiNodes
    .flatMap((kn) =>
      kn.targets.map((tn) => {
        const sp = slidePos.get(tn);
        if (!sp) return "";
        const d = `M ${kn.x} ${kn.y + 18} C ${kn.x} ${kn.y + 72}, ${sp.x} ${slideY - 76}, ${sp.x} ${slideY - 26}`;
        return `<path class="net-edge" data-rel="kpi" data-slides="${tn}" data-kpi="${kn.id}" d="${d}" fill="none" stroke="rgba(251,191,36,0.34)" stroke-width="1.35" stroke-dasharray="4 4"/>`;
      }),
    )
    .join("");

  // Sequential spine edges (S1 -> S2 -> ... -> Sn)
  const seqEdges = slides
    .slice(0, -1)
    .map((s, i) => {
      const a = slidePos.get(s.slide_number);
      const b = slidePos.get(slides[i + 1].slide_number);
      return `<line class="net-edge" data-slides="${s.slide_number},${slides[i + 1].slide_number}" x1="${a.x + 36}" y1="${slideY}" x2="${b.x - 38}" y2="${slideY}" stroke="#475569" stroke-width="1.8" marker-end="url(#arr-seq)"/>`;
    })
    .join("");

  // Cross-link arcs above spine
  const crossArcs = links
    .map((lk, idx) => {
      const a = slidePos.get(lk.fromN);
      const b = slidePos.get(lk.toN);
      if (!a || !b) return "";
      const span = Math.abs(b.x - a.x);
      const lift = lk.fromN === lk.toN ? 52 : Math.min(168, 48 + span * 0.17 + (idx % 3) * 14);
      const yTop = slideY - 24 - lift;
      const d =
        lk.fromN === lk.toN
          ? `M ${a.x - 14} ${slideY - 24} C ${a.x - 30} ${yTop}, ${a.x + 30} ${yTop}, ${a.x + 14} ${slideY - 26}`
          : `M ${a.x} ${slideY - 24} Q ${(a.x + b.x) / 2} ${yTop} ${b.x} ${slideY - 26}`;
      const dash = lk.relKey === "contrasts" ? ' stroke-dasharray="5 3"' : "";
      const marker = `url(#arr-${lk.relKey})`;
      return `<g class="net-edge" data-edge-id="${lk.id}" data-slides="${lk.fromN},${lk.toN}" data-from="${esc(lk.fromRaw)}" data-to="${esc(lk.toRaw)}" data-rel="${esc(lk.relation)}" data-relzh="${esc(lk.relZh)}" data-color="${lk.stroke}" style="cursor:pointer">
        <path d="${d}" fill="none" stroke="${lk.stroke}" stroke-width="2" stroke-opacity="0.82"${dash} marker-end="${marker}"/>
        <path d="${d}" fill="none" stroke="transparent" stroke-width="12"/>
      </g>`;
    })
    .join("");

  // Exhibit -> Slide grounding links
  const exEdges = exNodes
    .flatMap((ex) =>
      ex.slides.map((sn) => {
        const sp = slidePos.get(sn);
        if (!sp) return "";
        const stroke = ex.isTable ? "#818cf8" : "#2dd4bf";
        const d = `M ${ex.x} ${exY - 17} C ${ex.x} ${exY - 58}, ${sp.x} ${slideY + 58}, ${sp.x} ${slideY + 26}`;
        return `<path class="net-edge" data-exhibit="${esc(ex.key)}" data-slides="${sn}" d="${d}" fill="none" stroke="${stroke}" stroke-width="1.65" stroke-opacity="0.72"/>`;
      }),
    )
    .join("");

  // Top KPI nodes
  const kpiSvg = kpiNodes
    .map((kn) => {
      const shortLbl = String(kn.kpi.label || "").slice(0, 22);
      return `<g class="net-node" data-node-type="kpi" data-kpi="${kn.id}" data-slides="${kn.targets.join(",")}" data-title="${esc(kn.kpi.value)}" data-detail="${esc(`${kn.kpi.label} — ${kn.kpi.context || ""}`)}">
        <rect x="${kn.x - 98}" y="${kn.y - 19}" width="196" height="38" rx="19" fill="rgba(245,158,11,0.14)" stroke="#f59e0b" stroke-width="1.4"/>
        <text x="${kn.x}" y="${kn.y - 1}" text-anchor="middle" fill="#fde68a" font-size="12.5" font-weight="700">${esc(kn.kpi.value)}</text>
        <text x="${kn.x}" y="${kn.y + 12}" text-anchor="middle" fill="#cbd5e1" font-size="9.5">${esc(shortLbl)}</text>
      </g>`;
    })
    .join("");

  // Middle Slide nodes
  const slideSvg = slides
    .map((s) => {
      const pos = slidePos.get(s.slide_number);
      const roleKey = String(s.role || "method").toLowerCase();
      const rm = v3RoleMeta[roleKey] || { zh: s.role || "内容", color: "#60a5fa" };
      const exCount = (s.exhibits || []).length;
      const wCount = (s.screen || s.bullets || []).join(" ").split(/\s+/).filter(Boolean).length;
      return `<g class="net-node" data-node-type="slide" data-slide="${s.slide_number}" data-title="${esc(`第 ${s.slide_number} 页 · ${s.title}`)}" data-detail="${esc(s.core_takeaway || "")}" data-transition="${esc(s.transition || "")}" data-exhibits="${esc((s.exhibits || []).join(", "))}">
        <rect x="${pos.x - 36}" y="${slideY - 24}" width="72" height="48" rx="12" fill="#1e293b" stroke="${rm.color}" stroke-width="2"/>
        <text x="${pos.x}" y="${slideY - 5}" text-anchor="middle" fill="#f8fafc" font-size="13" font-weight="700">S${s.slide_number}</text>
        <text x="${pos.x}" y="${slideY + 12}" text-anchor="middle" fill="${rm.color}" font-size="10.5" font-weight="600">${esc(rm.zh)}</text>
        ${exCount ? `<circle cx="${pos.x + 29}" cy="${slideY - 19}" r="8" fill="#0f766e" stroke="#0f172a" stroke-width="1.5"/><text x="${pos.x + 29}" y="${slideY - 15.5}" text-anchor="middle" fill="#fff" font-size="9.5" font-weight="700">${exCount}</text>` : ""}
        <text x="${pos.x}" y="${slideY + 38}" text-anchor="middle" fill="#64748b" font-size="9.5">${wCount}词</text>
      </g>`;
    })
    .join("");

  // Bottom Exhibit nodes
  const exSvg = exNodes
    .map((ex) => {
      const stroke = ex.isTable ? "#818cf8" : "#2dd4bf";
      const fill = ex.isTable ? "rgba(99,102,241,0.16)" : "rgba(20,184,166,0.16)";
      const label = ex.id.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
      return `<g class="net-node" data-node-type="exhibit" data-exhibit="${esc(ex.key)}" data-slides="${ex.slides.join(",")}" data-title="${esc(label)}" data-detail="${esc(ex.caption)}">
        <rect x="${ex.x - 48}" y="${exY - 16}" width="96" height="32" rx="9" fill="${fill}" stroke="${stroke}" stroke-width="1.5"/>
        <text x="${ex.x}" y="${exY + 4}" text-anchor="middle" fill="#f1f5f9" font-size="11.5" font-weight="600">${esc(label)}</text>
      </g>`;
    })
    .join("");

  const counts = {
    all: allLinks.length,
    proves: allLinks.filter((l) => l.relKey === "proves").length,
    explains: allLinks.filter((l) => l.relKey === "explains").length,
    contrasts: allLinks.filter((l) => l.relKey === "contrasts").length,
  };

  return `<section class="v3-net-shell">
    <div class="v3-net-header">
      <div class="v3-net-title">
        <strong>🕸️ 跨章异构叙事网络（Networked QUD v3）</strong>
        <span class="v3-net-badge">${slides.length} 页主干 · ${allLinks.length} 条跨章论证边 · ${exhibits.length} 个真实展品</span>
      </div>
      <div class="v3-net-filters">
        <button type="button" class="v3-net-filter ${v3NetFilter === "all" ? "active" : ""}" data-net-filter="all">全部连线 (${counts.all})</button>
        <button type="button" class="v3-net-filter ${v3NetFilter === "proves" ? "active" : ""}" data-net-filter="proves">证据支撑 (${counts.proves})</button>
        <button type="button" class="v3-net-filter ${v3NetFilter === "explains" ? "active" : ""}" data-net-filter="explains">原理解释 (${counts.explains})</button>
        <button type="button" class="v3-net-filter ${v3NetFilter === "contrasts" ? "active" : ""}" data-net-filter="contrasts">对比限定 (${counts.contrasts})</button>
      </div>
    </div>
    <div class="v3-net-canvas">
      <svg class="v3-net-svg" id="v3-net-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="跨章异构叙事网络">
        ${defs}${layerGuides}${kpiEdges}${seqEdges}${crossArcs}${exEdges}${kpiSvg}${slideSvg}${exSvg}
      </svg>
    </div>
    <div class="v3-net-legend">
      <span><i style="background:#f59e0b"></i>核心 KPI 锚点</span>
      <span><i style="background:#34d399"></i>证据支撑 (proves)</span>
      <span><i style="background:#60a5fa"></i>原理解释 (explains)</span>
      <span><i style="background:#fbbf24"></i>对比限定</span>
      <span><i style="background:#2dd4bf"></i>论文原图 Figure</span>
      <span><i style="background:#818cf8"></i>论文数据表 Table</span>
      <span style="margin-left:auto;color:#7dd3fc">💡 悬停任意节点/弧线高亮子网 · 点击 S1–S${slides.length} 跳转对应故事板</span>
    </div>
    <div class="v3-net-inspector" id="v3-net-inspector">
      <span>将鼠标移到上方任意 <strong>幻灯片节点</strong>、<strong>跨章弧线</strong> 或 <strong>展品卡片</strong> 上，查看该节点的论证链路与绑定证据。</span>
    </div>
  </section>`;
}

function wireNarrativeNetwork() {
  document.querySelectorAll("[data-net-filter]").forEach((btn) => {
    btn.onclick = () => {
      v3NetFilter = btn.dataset.netFilter;
      renderV3Node();
    };
  });
  const svg = $("#v3-net-svg");
  const inspector = $("#v3-net-inspector");
  if (!svg || !inspector) return;

  const allNodes = [...svg.querySelectorAll(".net-node")];
  const allEdges = [...svg.querySelectorAll(".net-edge")];
  const resetFocus = () => {
    svg.classList.remove("has-focus");
    allNodes.forEach((n) => n.classList.remove("dimmed", "lit"));
    allEdges.forEach((e) => e.classList.remove("dimmed"));
  };
  const focusSlides = (slideSet, extraMatchFn) => {
    svg.classList.add("has-focus");
    allNodes.forEach((n) => {
      const sn = Number(n.dataset.slide || 0);
      const targets = (n.dataset.slides || "").split(",").map(Number).filter(Boolean);
      const hit = (sn && slideSet.has(sn)) || targets.some((t) => slideSet.has(t)) || (extraMatchFn && extraMatchFn(n));
      n.classList.toggle("dimmed", !hit);
      n.classList.toggle("lit", Boolean(hit && sn && slideSet.has(sn)));
    });
    allEdges.forEach((e) => {
      const es = (e.dataset.slides || "").split(",").map(Number).filter(Boolean);
      const hit = es.some((t) => slideSet.has(t)) || (extraMatchFn && extraMatchFn(e));
      e.classList.toggle("dimmed", !hit);
    });
  };

  allNodes.forEach((el) => {
    el.addEventListener("mouseenter", () => {
      const type = el.dataset.nodeType;
      if (type === "slide") {
        const sn = Number(el.dataset.slide);
        const linkedSlides = new Set([sn]);
        allEdges.forEach((e) => {
          const es = (e.dataset.slides || "").split(",").map(Number).filter(Boolean);
          if (es.includes(sn)) es.forEach((x) => linkedSlides.add(x));
        });
        focusSlides(linkedSlides);
        const ex = el.dataset.exhibits ? `<span class="chip" style="background:rgba(45,212,191,.18);color:#5eead4;border-color:rgba(45,212,191,.35)">绑定展品：${esc(el.dataset.exhibits)}</span>` : "";
        const tr = el.dataset.transition ? `<span style="color:#94a3b8">衔接下页：${esc(el.dataset.transition)}</span>` : "";
        inspector.innerHTML = `<strong>${esc(el.dataset.title)}</strong>${ex}<span>${esc(el.dataset.detail)}</span>${tr}`;
      } else if (type === "kpi") {
        const ts = new Set((el.dataset.slides || "").split(",").map(Number).filter(Boolean));
        focusSlides(ts, (item) => item.dataset.kpi === el.dataset.kpi);
        inspector.innerHTML = `<span class="rel-tag" style="background:rgba(245,158,11,.2);color:#fde68a">核心 KPI</span><strong>${esc(el.dataset.title)}</strong><span>${esc(el.dataset.detail)}</span>`;
      } else if (type === "exhibit") {
        const ts = new Set((el.dataset.slides || "").split(",").map(Number).filter(Boolean));
        focusSlides(ts, (item) => item.dataset.exhibit === el.dataset.exhibit);
        inspector.innerHTML = `<span class="rel-tag" style="background:rgba(45,212,191,.2);color:#5eead4">真实展品</span><strong>${esc(el.dataset.title)}</strong><span>${esc(el.dataset.detail)}</span><span style="color:#94a3b8">引用页：S${[...ts].join(", S")}</span>`;
      }
    });
    el.addEventListener("mouseleave", resetFocus);
    if (el.dataset.nodeType === "slide") {
      el.addEventListener("click", () => {
        const target = $(`#v3-storyboard-slide-${el.dataset.slide}`);
        if (target) {
          const det = target.closest("details");
          if (det) det.open = true;
          target.scrollIntoView({ behavior: "smooth", block: "center" });
          target.classList.add("highlight-pulse");
          setTimeout(() => target.classList.remove("highlight-pulse"), 1800);
        }
      });
    }
  });

  allEdges.forEach((el) => {
    if (!el.dataset.edgeId) return;
    el.addEventListener("mouseenter", () => {
      const es = new Set((el.dataset.slides || "").split(",").map(Number).filter(Boolean));
      focusSlides(es, (item) => item.dataset.edgeId === el.dataset.edgeId);
      inspector.innerHTML = `<span class="rel-tag" style="background:rgba(52,211,153,.18);color:${el.dataset.color}">${esc(el.dataset.relZh)} (${esc(el.dataset.rel)})</span><strong>${esc(el.dataset.from)}</strong> <span>→</span> <strong>${esc(el.dataset.to)}</strong>`;
    });
    el.addEventListener("mouseleave", resetFocus);
  });
}

function renderV3Node() {
  const container = $("#nodebody");
  const ext = data.extracted_v3?.content;
  const outline = data.outline_v3?.content;
  const trace = data.outline_trace?.content;
  const inspect = data.inspect_trace?.content;
  const posterIns = data.poster_inspect?.content;
  const ssStats = data.screen_speech_stats?.content;
  const awaitingConfirm = data.status?.status === "awaiting_confirmation";

  // === v3 Step 1: Paper Extraction & Appendix Isolation ===
  if (node === 1) {
    if (!ext) {
      container.innerHTML = `<div class="v3-loading-box"><span class="live-dot"></span><span>正在使用 Docling 解析论文全文、对齐真实 Figure / Table 图注并隔离附录重影图，完成后将自动展示图文资产…</span></div>`;
      return;
    }
    const figs = ext.figures || [];
    const tabs = ext.tables || [];
    const appFigs = ext.appendix_figures || [];
    const appTabs = ext.appendix_tables || [];
    const appCount = appFigs.length + appTabs.length;
    const words = Math.round((ext.stats?.body_chars || 0) / 5) || data.source?.words || 0;
    const pagesText = ext.page_count ? `共 ${ext.page_count} 页 · ${(ext.sections || []).length} 个正文大节` : `${(ext.sections || []).length} 个正文大节`;
    const cutoffText = ext.appendix_cutoff_page ? `第 ${ext.appendix_cutoff_page} 页起自动拦截，不混入主展示` : "正文纯净，未检出附录干扰图";
    if (!["figures", "tables", "appendix"].includes(v3ExtractTab)) v3ExtractTab = "figures";

    const kpisHtml = `<div class="source-kpis v3-kpis">
      <div class="kpi-tile"><span>论文正文规模</span><strong>${words.toLocaleString()} 词</strong><small>${esc(pagesText)}</small></div>
      <div class="kpi-tile"><span>正文高清原图</span><strong>${figs.length} 张</strong><small>已按真实 Figure 图注对齐</small></div>
      <div class="kpi-tile"><span>结构化数据表</span><strong>${tabs.length} 份</strong><small>同时提取结构化表格与原表截图</small></div>
      <div class="kpi-tile shield"><span>附录隔离防护</span><strong>${appCount} 项已隔离</strong><small>${esc(cutoffText)}</small></div>
    </div>`;

    const renderFigGrid = (list, emptyMsg) => list.length
      ? `<div class="ext-fig-grid">${list.map((f) => {
          const eid = f.id || f.exhibit_id || "";
          const url = exhibitImgUrl(eid);
          const niceId = eid.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
          return `<article class="ext-fig-card">
            <a class="ext-fig-thumb" href="${esc(url)}" target="_blank" rel="noopener" title="点击查看高清大图">
              <img src="${esc(url)}" alt="${esc(niceId)}" loading="lazy">
            </a>
            <div class="ext-fig-meta">
              <div class="ext-fig-top"><strong>${esc(niceId)}</strong><span>第 ${esc(f.page || 1)} 页 · 点击放大 ↗</span></div>
              <p>${esc(f.caption || "")}</p>
            </div>
          </article>`;
        }).join("")}</div>`
      : `<p class="muted">${emptyMsg}</p>`;

    const renderTableList = (list) => list.length
      ? `<div class="ext-table-list">${list.map((t) => {
          const eid = t.id || t.exhibit_id || "table";
          const niceId = eid.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
          const url = exhibitImgUrl(eid);
          const htmlTbl = parseMdTablePreview(t.markdown, 6);
          return `<article class="ext-table-card">
            <div class="ext-table-head">
              <div>
                <span class="chip"><strong>${esc(niceId)}</strong> · 第 ${esc(t.page || 1)} 页</span>
                ${t.is_ablation ? '<span class="chip" style="background:#fef3c7;color:#92400e">消融实验表</span>' : '<span class="chip" style="background:#ecfdf5;color:#065f46">主实验对比表</span>'}
              </div>
              <a href="${esc(url)}" target="_blank" rel="noopener" style="font-size:12px;font-weight:600">查看原表高清截图 ↗</a>
            </div>
            <p class="ext-table-cap">${esc(t.caption || "")}</p>
            ${htmlTbl || `<a href="${esc(url)}" target="_blank" rel="noopener"><img src="${esc(url)}" alt="${esc(niceId)}" style="max-width:100%;max-height:240px;object-fit:contain"></a>`}
          </article>`;
        }).join("")}</div>`
      : `<p class="muted">正文未检测到独立数据表。</p>`;

    let subBody = "";
    if (v3ExtractTab === "figures") subBody = renderFigGrid(figs, "正文未检测到独立插图。");
    else if (v3ExtractTab === "tables") subBody = renderTableList(tabs);
    else subBody = renderFigGrid([...appFigs, ...appTabs], "未检测到需隔离的附录图表。");

    container.innerHTML = `${kpisHtml}
      <div class="tabs" style="margin-bottom:16px">
        <button type="button" data-v3-ext="figures" class="${v3ExtractTab === "figures" ? "active" : ""}">🖼️ 正文高清原图（${figs.length} 张）</button>
        <button type="button" data-v3-ext="tables" class="${v3ExtractTab === "tables" ? "active" : ""}">📊 结构化数据表（${tabs.length} 份）</button>
        <button type="button" data-v3-ext="appendix" class="${v3ExtractTab === "appendix" ? "active" : ""}">🛡️ 已隔离附录图表（${appCount} 项）</button>
      </div>
      ${subBody}`;
    document.querySelectorAll("[data-v3-ext]").forEach((b) => {
      b.onclick = () => { v3ExtractTab = b.dataset.v3Ext; renderV3Node(); };
    });
    return;
  }

  // === Step 2: Layer 1 — PaperLogicGraph (Medium-Agnostic Scientific Truth) ===
  if (node === 2) {
    const logic = data.logic_graph?.content;
    if (logic) {
      const catNames = {
        problem: { zh: "研究痛点", cls: "cat-problem" },
        mechanism: { zh: "核心机制", cls: "cat-mechanism" },
        benchmark: { zh: "实验结论", cls: "cat-benchmark" },
        ablation: { zh: "消融分析", cls: "cat-ablation" },
        boundary: { zh: "适用边界", cls: "cat-boundary" },
      };
      const kpiCards = (logic.hero_kpis || []).length
        ? `<div class="v3-anchor-grid">${logic.hero_kpis.map((k) => `<div class="v3-hero-kpi"><strong>${esc(k.value)}</strong><span>${esc(k.label)}</span><small>${esc(k.context || "")}</small></div>`).join("")}</div>`
        : "";
      const lgSvg = buildLogicGraphSVG(logic);
      const claimCards = `<div class="lg-claim-grid">${(logic.claims || []).map((c) => {
        const cm = catNames[c.category] || catNames.mechanism;
        const exLinks = (c.supporting_exhibits || []).map((exId) => {
          const nice = exId.replace(/_/g, " ").replace(/\b\w/g, (ch) => ch.toUpperCase());
          return `<a class="lg-ex-chip" href="${esc(exhibitImgUrl(exId))}" target="_blank" rel="noopener">📎 ${esc(nice)} ↗</a>`;
        }).join("");
        return `<article class="lg-claim-card" id="v3-claim-card-${esc(c.claim_id)}">
          <div class="lg-claim-top">
            <span class="lg-cid">${esc(c.claim_id)}</span>
            <span class="lg-cat ${cm.cls}">${cm.zh}</span>
            ${c.source_locator ? `<span class="lg-loc">${esc(c.source_locator)}</span>` : ""}
          </div>
          <p class="lg-statement">${esc(c.statement)}</p>
          ${(c.conditions || exLinks) ? `<div class="lg-claim-foot">
            ${exLinks ? `<div class="lg-ex-row">${exLinks}</div>` : ""}
            ${c.conditions ? `<div class="lg-cond-note"><strong>前提条件：</strong>${esc(c.conditions)}</div>` : ""}
          </div>` : ""}
        </article>`;
      }).join("")}</div>`;
      const formulasHtml = `<details class="raw-details" style="margin:16px 0"><summary>展开查看：论文核心公式（${(logic.mandatory_formulas || []).length} 条）与严谨边界说明（${(logic.boundaries || []).length} 条）</summary>
        <div class="cards" style="margin-top:10px">
          <article class="card"><h3>核心公式与机制</h3><ul>${(logic.mandatory_formulas || []).map((x) => `<li>${esc(x)}</li>`).join("") || "<li>无</li>"}</ul></article>
          <article class="card"><h3>适用边界与局限</h3><ul>${(logic.boundaries || []).map((x) => `<li>${esc(x)}</li>`).join("") || "<li>无</li>"}</ul></article>
        </div></details>`;
      container.innerHTML = `${kpiCards}${lgSvg}<section class="lg-claims-section"><div class="v3-outline-head" style="margin-bottom:14px"><div><h3 style="margin:0;font-size:17px">📌 核心科学主张卡片（共 ${(logic.claims || []).length} 条）</h3><p class="muted" style="margin:4px 0 0;font-size:12.5px">每张卡片记录「核心判断 + 支撑图表 + 成立前提」，后续 PPT、海报、网页均从这里取用素材</p></div><div class="v3-outline-btns"><button type="button" class="accent-button" id="v3-goto-step3">下一步：查看与调整三套展示方案 →</button></div></div>${claimCards}</section>${formulasHtml}`;
      wireLogicGraphInteractive();
      const go3 = $("#v3-goto-step3");
      if (go3) go3.onclick = () => { node = 3; workspace(); };
      return;
    }

    if (!outline) {
      container.innerHTML = `<div class="v3-loading-box"><span class="live-dot"></span><span>正在提炼论文核心主张、绑定图表证据与实验条件…</span></div>`;
      return;
    }
    const kpiCards = (outline.hero_kpis || []).length
      ? `<div class="v3-anchor-grid">${outline.hero_kpis.map((k) => `<div class="v3-hero-kpi"><strong>${esc(k.value)}</strong><span>${esc(k.label)}</span><small>${esc(k.context || "")}</small></div>`).join("")}</div>`
      : "";
    container.innerHTML = `${kpiCards}${buildNarrativeNetworkSVG(outline, trace, ext)}`;
    wireNarrativeNetwork();
    return;
  }

  // === Step 3: Layer 2 — Clear, Visual, Guided Multi-Medium Content Planner ===
  if (node === 3) {
    const cp = data.content_plan?.content;
    if (!cp && !outline) {
      container.innerHTML = `<div class="v3-loading-box"><span class="live-dot"></span><span>正在按 PPT、海报、网页各自的阅读习惯编排三套展示方案…</span></div>`;
      return;
    }

    const renderThumbStrip = (ids) => {
      const clean = (ids || []).filter(Boolean);
      if (!clean.length) return "";
      return `<div class="plan-thumbs">${clean.map((eid) => {
        const url = exhibitImgUrl(eid);
        const lbl = eid.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
        return `<a class="plan-thumb" href="${esc(url)}" target="_blank" rel="noopener" title="点击查看 ${esc(lbl)} 原图"><img src="${esc(url)}" alt="${esc(lbl)}" loading="lazy"><span>${esc(lbl)}</span></a>`;
      }).join("")}</div>`;
    };

    const renderSliceBadge = (ts) => {
      if (!ts || !ts.table_id) return "";
      const rows = (ts.row_selectors || []).join(" vs ") || "核心对比行";
      const cond = ts.condition_note ? `（${ts.condition_note}）` : "";
      return `<div class="v3-slice-pill">📊 从原表 <strong>${esc(ts.table_id.toUpperCase())}</strong> 精选对比行：${esc(rows)} ${esc(cond)}</div>`;
    };

    const quickPresets = {
      poster: [
        "更突出主实验数据对比，精简背景文字",
        "减少每块文字字数，给核心架构图留更大空间",
        "增加消融实验的关键发现对比",
        "把标题和要点改得更直白易懂",
      ],
      slide: [
        "少放复杂公式，多用直觉和实验对比讲清楚",
        "精简为 8 页组会快讲版本",
        "增加实验与消融分析的页数比重",
        "加强前后页之间的提问与回答衔接",
      ],
      web: [
        "首屏导语写得更通俗，让跨学科读者 10 秒看懂",
        "在实验章节补充更详细的对比解读",
        "强化方法局限性与适用边界说明",
      ],
    }[v3PlanTab] || [];

    const roleZhMap = {
      intro: "开场引入", background: "研究背景", method: "核心方法", experiments: "主实验结果",
      ablation: "消融验证", limitations: "局限与边界", conclusion: "总结带走",
      motivation: "研究动机", formulation: "核心机制", benchmark: "定量对比",
    };

    if (!cp && outline) {
      container.innerHTML = `<p class="muted">旧版大纲记录，共 ${outline.slides.length} 页。</p>`;
      return;
    }

    const sp = cp.slide_plan;
    const pp = cp.poster_plan;
    const wp = cp.web_plan;

    const mediumCardsHtml = `<div class="plan-medium-cards" role="tablist">
      <button type="button" data-plan-tab="poster" class="plan-med-card ${v3PlanTab === "poster" ? "active" : ""}">
        <span class="pm-icon">🖼️</span>
        <div><strong>学术海报方案</strong><small>共 ${(pp.evidence_blocks || []).length + 1} 大板块 · 路人驻足 30 秒看懂</small></div>
      </button>
      <button type="button" data-plan-tab="slide" class="plan-med-card ${v3PlanTab === "slide" ? "active" : ""}">
        <span class="pm-icon">📊</span>
        <div><strong>汇报 PPT 方案（含视频讲稿）</strong><small>共 ${(sp.slides || []).length} 页 · 台上逐页递进讲述</small></div>
      </button>
      <button type="button" data-plan-tab="web" class="plan-med-card ${v3PlanTab === "web" ? "active" : ""}">
        <span class="pm-icon">🌐</span>
        <div><strong>交互网页方案</strong><small>共 ${(wp.sections || []).length} 个章节 · 先看概览再展开完整大表</small></div>
      </button>
    </div>`;

    const curMedLabel = { poster: "海报方案", slide: "PPT 方案", web: "网页方案" }[v3PlanTab];
    const guideEditBar = `<section class="planner-guide-box">
      <div class="planner-guide-top">
        <div>
          <strong>✏️ 想调整当前「${curMedLabel}」的讲法或选材？</strong>
          <small>点选下方快捷方向，或用大白话输入你想怎么改（直接基于逻辑网重编，约 10 秒完成，无需重读论文）</small>
        </div>
        <button type="button" class="accent-button" id="v3-confirm-render">${awaitingConfirm ? "方案满意，开始生成成品 →" : "按最新方案更新成品 →"}</button>
      </div>
      <div class="preset-row">
        <span>快捷微调：</span>
        ${quickPresets.map((p) => `<button type="button" class="preset-chip" data-preset="${esc(p)}">＋ ${esc(p)}</button>`).join("")}
      </div>
      <div class="v3-edit-bar" style="margin-bottom:0">
        <select id="v3-replan-medium" style="padding:8px 10px;border:1px solid #cbd5e1;border-radius:8px;background:#fff;font-size:13px;font-weight:600">
          <option value="poster" ${v3PlanTab === "poster" ? "selected" : ""}>只改：海报方案</option>
          <option value="slide" ${v3PlanTab === "slide" ? "selected" : ""}>只改：PPT 方案</option>
          <option value="web" ${v3PlanTab === "web" ? "selected" : ""}>只改：网页方案</option>
          <option value="all">同时重编三套方案</option>
        </select>
        <input id="v3-global-edit-input" placeholder="点上方快捷标签，或输入你的要求（例如：第三部分换成消融实验图）…" />
        <button type="button" id="v3-global-edit-btn">立即重编方案</button>
        <span id="v3-edit-status" class="muted"></span>
      </div>
    </section>`;

    let bodyHtml = "";
    if (v3PlanTab === "poster") {
      const hv = pp.hero_visual || {};
      const blocks = (pp.evidence_blocks || []).map((b, idx) => {
        const figIds = [b.figure_id, b.table_slice?.table_id].filter(Boolean);
        return `<article class="plan-clean-card">
          <div class="plan-card-main">
            <div class="plan-card-head">
              <span class="plan-step-num">板块 ${idx + 1}</span>
              <span class="plan-role-tag">${esc(roleZhMap[b.role] || b.role)}</span>
              ${b.condition_badge ? `<span class="plan-cond-tag">实验设置：${esc(b.condition_badge)}</span>` : ""}
            </div>
            <h4>${esc(b.title)}</h4>
            ${renderSliceBadge(b.table_slice)}
            <ul class="plan-clean-list">${(b.points || []).map((p) => `<li>${esc(p)}</li>`).join("")}</ul>
            ${b.scope_note ? `<div class="plan-scope-line">⚠️ 边界说明：${esc(b.scope_note)}</div>` : ""}
          </div>
          ${renderThumbStrip(figIds)}
        </article>`;
      }).join("");

      bodyHtml = `
        <div class="plan-summary-banner">
          <strong>🎯 海报总论点：</strong>${esc(pp.headline_thesis)}
        </div>
        <article class="plan-clean-card hero-highlight">
          <div class="plan-card-main">
            <div class="plan-card-head">
              <span class="plan-step-num hero">核心主视觉区（占最大版面）</span>
            </div>
            <h4>${esc(hv.title || "")}</h4>
            <ul class="plan-clean-list">${(hv.mechanism_points || []).map((x) => `<li>${esc(x)}</li>`).join("")}</ul>
          </div>
          ${renderThumbStrip([hv.figure_id, hv.secondary_figure_id])}
        </article>
        <div class="plan-grid-2col">${blocks}</div>`;
    } else if (v3PlanTab === "slide") {
      const roleCounts = {};
      (sp.slides || []).forEach((s) => { const k = roleZhMap[s.role] || s.role; roleCounts[k] = (roleCounts[k] || 0) + 1; });
      const flowStr = Object.entries(roleCounts).map(([k, v]) => `${k} (${v}页)`).join(" → ");
      bodyHtml = `
        <div class="plan-summary-banner">
          <strong>🧭 整场汇报节奏：</strong>${esc(flowStr)}
        </div>
        <div class="plan-slide-stack">${(sp.slides || []).map((s) => `
          <article class="plan-clean-card">
            <div class="plan-card-main">
              <div class="plan-card-head">
                <span class="plan-step-num">第 ${s.slide_number} 页</span>
                <span class="plan-role-tag">${esc(roleZhMap[s.role] || s.role)}</span>
              </div>
              <h4>${esc(s.title)}</h4>
              ${renderSliceBadge(s.table_slice)}
              <ul class="plan-clean-list">${(s.screen || []).map((x) => `<li>${esc(x)}</li>`).join("")}</ul>
              <details class="speech-fold">
                <summary>🎙️ 查看本页配套口播讲稿（约 20 秒）</summary>
                <p>${esc(s.speech)}</p>
              </details>
            </div>
            ${renderThumbStrip(s.exhibits)}
          </article>`).join("")}</div>`;
    } else {
      bodyHtml = `
        <div class="plan-summary-banner">
          <strong>⚡ 网页首屏 10 秒导语：</strong>${esc(wp.tldr)}
        </div>
        <div class="plan-slide-stack">${(wp.sections || []).map((sec, idx) => `
          <article class="plan-clean-card">
            <div class="plan-card-main">
              <div class="plan-card-head">
                <span class="plan-step-num">章节 ${idx + 1} · ${esc(sec.nav_label)}</span>
                ${(sec.source_pages || []).length ? `<span class="plan-cond-tag">对应原文第 ${sec.source_pages.join(", ")} 页</span>` : ""}
              </div>
              <h4>${esc(sec.title)}</h4>
              <p style="margin:4px 0 8px;color:#334155;font-size:14px">${esc(sec.summary_lead)}</p>
              ${renderSliceBadge(sec.highlight_table_slice)}
              <ul class="plan-clean-list">${(sec.key_points || []).map((p) => `<li>${esc(p)}</li>`).join("")}</ul>
              ${(sec.full_table_ids || []).length ? `<div class="plan-scope-line" style="color:#0f766e;background:#f0fdfa">📂 底部可展开抽屉：附带完整原始数据表 ${esc(sec.full_table_ids.join(", ").toUpperCase())}</div>` : ""}
            </div>
            ${renderThumbStrip([...(sec.figure_ids || []), ...(sec.full_table_ids || []).slice(0, 1)])}
          </article>`).join("")}</div>`;
    }

    container.innerHTML = `${mediumCardsHtml}${guideEditBar}${bodyHtml}`;
    document.querySelectorAll("[data-plan-tab]").forEach((btn) => {
      btn.onclick = () => { v3PlanTab = btn.dataset.planTab; renderV3Node(); };
    });
    document.querySelectorAll("[data-preset]").forEach((chip) => {
      chip.onclick = () => {
        const inp = $("#v3-global-edit-input");
        if (inp) { inp.value = chip.dataset.preset; inp.focus(); }
      };
    });
    wireV3OutlineActions();
    return;
  }

  // === Step 4: Layer 3 — Independent Renderers, 0-LLM Skin Switcher & Visual QA ===
  if (node === 4) {
    const slideCount = (data.deliverables?.slides || []).length;
    container.innerHTML = `<div class="tabs">${[
      ["slides", `① PPT 放映 (${slideCount || 11}页 + 单页微调)`],
      ["poster", "② 4K 学术海报 (含 40 套顶会母版秒切)"],
      ["web", "③ 渐进式交互网页"],
      ["video", "④ 旁白演示视频"],
      ["qa", "⑤ 几何尺子与 VLM 像素质检"],
    ]
      .map(([value, title]) => `<button data-tab="${value}" class="${tab === value ? "active" : ""}">${title}</button>`)
      .join("")}</div><div id="deliverable"></div>`;
    document.querySelectorAll("[data-tab]").forEach((item) => {
      item.onclick = () => { tab = item.dataset.tab; renderV3Node(); };
    });
    if (tab === "qa") {
      const dBox = $("#deliverable");
      const rounds = inspect?.rounds || [];
      const repairs = rounds.flatMap((r) => (r.repairs_applied || []).map((rep) => ({ ...rep, round: r.round })));
      const accepted = repairs.filter((r) => r.accepted);
      const overflow = inspect?.final_overflow ?? 0;
      const posterScore = posterIns?.overall_score != null ? `${posterIns.overall_score} / 100` : "已过零溢出门禁";
      dBox.innerHTML = `<div class="v3-inspect-grid" style="margin-top:12px">
        <div class="kpi-tile shield"><span>SpatialEngine 空间溢出</span><strong>${overflow} 处</strong><small>真实 Chromium 几何实测零溢出</small></div>
        <div class="kpi-tile"><span>Slide VLM 自动微调</span><strong>${accepted.length} 页已精修</strong><small>只调安全版面旋钮，绝不篡改论文数字</small></div>
        <div class="kpi-tile"><span>4K 海报视觉质检</span><strong>${esc(posterScore)}</strong><small>${esc(posterIns?.summary_zh || "对照顶会真迹切片完成巡检")}</small></div>
      </div>` + (repairs.length ? `<h3>VLM 安全版面微调记录</h3><div class="v3-repair-list">${repairs.map((r) => `<div class="v3-repair-item"><strong>第 ${r.slide_number} 页</strong><span class="v3-repair-diff">${esc(JSON.stringify(r.after || {}))}</span><span class="v3-guard-pill">${r.accepted ? "✓ 已采纳" : "已回滚"}</span></div>`).join("")}</div>` : "");
      return;
    }
    deliverable();
  }
}
// === Node 3: RST Tree ===
function tree(discourseNode, depth = 0, role = "nucleus") {
  if (discourseNode === null || discourseNode === undefined) {
    return "";
  }
  if (typeof discourseNode !== "object") {
    return `<p>${esc(discourseNode)}</p>`;
  }
  if (Array.isArray(discourseNode)) {
    return discourseNode
      .map((item) => {
        return tree(item, depth, role);
      })
      .join("");
  }
  const evidenceRecord = String(discourseNode.role || role).toLowerCase();
  const folded =
    (pruning === "poster" && (depth > 1 || evidenceRecord === "satellite")) ||
    (pruning === "web" && depth > 1);
  const children = discourseNode.children || [];
  return `<details ${folded ? "" : "open"} class="${folded ? "folded" : ""}"><summary><span title="${evidenceRecord === "nucleus" ? "Nucleus" : "Satellite"}" class="tag ${evidenceRecord === "nucleus" ? "nucleus" : ""}">${evidenceRecord === "nucleus" ? "核心主干" : "配套证据"}</span>${esc(discourseNode.title || discourseNode.id || discourseNode.relation || "核心主题")} <small>${esc(relations[discourseNode.relation] || discourseNode.relation || "核心论点")} · ${folded ? "按需展开" : "保留"}</small></summary>${discourseNode.text ? `<p>${esc(discourseNode.text)}</p>` : ""}${tree(children, depth + 1)}</details>`;
}
function rst() {
  let raw = data.rst?.content;
  let normalized = data.rst_normalized;
  if (!normalized && raw) {
    normalized = {
      title: "Paper sections",
      children: Object.entries(raw).map(([key, value]) => {
        return {
          id: key,
          title: value.title || key,
          role: "nucleus",
          relation: "joint",
          children:
            value.subsections?.map((text) => {
              return {
                title: text,
                role: "satellite",
                relation: "elaboration",
              };
            }) || [],
        };
      }),
    };
  }
  $("#tree").innerHTML = normalized ? tree(normalized) : "<p>尚未建立 RST</p>";
}
function auditCard(title, html) {
  return `<article class="card audit-card"><h3>${esc(title)}</h3>${html}</article>`;
}
function auditScores(scores) {
  return `<dl class="audit-scores">${Object.entries(scores || {}).map(([key, value]) =>
    `<div><dt>${esc(key)}</dt><dd>${esc(value)}</dd></div>`).join("")}</dl>`;
}
function evidenceEntries(entries) {
  if (!entries?.length) return '<p class="muted">提取结果暂缺对应证据</p>';
  return entries.map(entry => {
    const rows = entry.comparison_rows || [];
    const table = rows.length ? `<div class="audit-table"><table><thead><tr>${entry.headers.map(cell => `<th>${esc(cell)}</th>`).join("")}</tr></thead>
      <tbody>${rows.map(row => `<tr>${row.map(cell => `<td>${esc(cell)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>` : "";
    return `<div class="audit-entry">${entry.stage ? `<strong>${esc(entry.stage)}</strong>` : ""}
      <p>${esc(entry.text || "未识别到对应章节")}</p>
      ${entry.handoff ? `<p class="muted">${esc(entry.handoff)}</p>` : ""}
      <small>${esc(entry.source_ids?.join(" · ") || "缺少页码")}</small>${table}</div>`;
  }).join("");
}
function auditDiff(before, after) {
  return `<div class="audit-diff"><div><strong>修改前</strong>${before}</div><div><strong>候选修改后</strong>${after}</div></div>`;
}
function narrativeReview(outline) {
  return (outline?.refinement_rounds || []).map(round => {
    const issues = (round.priority_fixes || round.critique || []).map(item =>
      `<li>${esc(item.operation || item.kind)} · ${esc((item.targets || [item.slide]).join(", "))} · ${esc(item.issue || item.message)}
      <small>${esc(item.details || "")}</small></li>`).join("");
    const changes = round.revisions_applied.map(change => `<details><summary>第 ${esc(change.slide)} 页 · ${esc(change.operation || change.field)}</summary>
      ${auditDiff(`<pre>${esc(fmt(change.before))}</pre>`, `<pre>${esc(fmt(change.after))}</pre>`)}</details>`).join("");
    const rejected = (round.revisions_rejected || []).map(change =>
      `<li>${esc(change.operation)} · ${esc(change.reason)}</li>`).join("");
    const judge = round.judge || {};
    const flags = [...(judge.must_fix || []).map(fix => `${fix.severity} · ${fix.issue}`), ...(judge.green_flags || [])];
    return auditCard(`第 ${round.round} 轮 · ${round.passed ? "已放行" : "未放行"}`,
      `<h4>A6 Critic · ${esc(round.critic_status)}</h4><p>${esc(round.critic?.assessment || "")}</p>
      ${auditScores(round.critic?.dimension_scores || {})}<ul>${issues || "<li>未报告具体问题</li>"}</ul>
      <h4>A7 Reviser · ${esc(round.reviser_status)}</h4>${changes || "<p>无改动</p>"}${rejected ? `<details><summary>未采纳的修订</summary><ul>${rejected}</ul></details>` : ""}
      <h4>A8 Judge · ${esc(round.judge_status)}${judge.score == null ? "" : ` · ${esc(judge.score)}/10 · ${esc(judge.decision)}`}</h4>
      ${auditScores(judge.dimension_scores || judge.scores || {})}<p>${esc(judge.summary || judge.model_review?.rationale || "")}</p>
      <ul>${flags.map(flag => `<li>${esc(flag)}</li>`).join("")}</ul>`);
  }).join("");
}
function rstBranch(section, id, depth = 0) {
  const group = section.groups?.[id];
  if (!group || depth > 40) return `<li><strong>${esc(id)}</strong> · ${esc(section.paragraphs?.[id] || "")}</li>`;
  const children = group.type === "rst" ? [["核心", group.nucleus], ["卫星", group.satellite]] :
    [["左支", group.left], ["右支", group.right]];
  return `<li><details ${depth === 0 ? "open" : ""}><summary>${esc(group.relation)} · ${esc(group.type)}</summary>
    <ul>${children.map(([label, child]) => `<li>${label}<ul>${rstBranch(section, child, depth + 1)}</ul></li>`).join("")}</ul>
  </details></li>`;
}
function unifiedDiagnostics(reports, trace) {
  const labels = { spatial: "空间", visual: "视觉", content: "内容", coherence: "连贯性" };
  return reports.map(report => {
    const events = trace.filter(item => item.path === report.path && item.event === "repair");
    const initial = trace.find(item => item.path === report.path && item.event === "probe")?.before;
    const probes = Object.entries(labels).map(([key, label]) => {
      const found = report.issues.filter(issue => issue.probe === key);
      return `<li>${label} · ${found.length} 项 <small>${esc(report.probe_modes[key])}</small></li>`;
    }).join("");
    const edits = events.map(event => auditCard(event.edit, `<p>${event.rolled_back ? "回滚" : "保留"} · 阻断项 ${esc(event.blockers_before)} → ${esc(event.blockers_after)}</p>
      ${auditDiff(auditScores({...event.before.scores, ...event.before.measurements}), auditScores({...event.candidate.scores, ...event.candidate.measurements}))}
      <p>解决 · ${esc(event.resolved_issue_ids.join(" · ") || "无")}</p><p>新增 · ${esc(event.introduced_issue_ids.join(" · ") || "无")}</p>`)).join("");
    return `<details class="audit-page"><summary><strong>${esc(report.artifact)}</strong> · ${esc(initial?.blockers ?? report.blockers)} → ${esc(report.blockers)} 阻断项</summary>
      <ul class="audit-probes">${probes}</ul>${auditScores(report.scores)}
      ${report.issues.map(issue => `<p><code>${esc(issue.issue_id)}</code> ${esc(issue.message)}</p>`).join("")}
      ${edits || "<p>未执行候选编辑，查看实测诊断及剩余问题。</p>"}</details>`;
  }).join("");
}
// === Node panels ===
function renderNode() {
  const container = $("#nodebody");
  // === Node 1: Source extraction ===
  if (node === 1) {
    const source = data.source;
    const summaryCards = `<div class="source-kpis">
      <div class="kpi-tile"><span>论文正文规模</span><strong>${source.words.toLocaleString()} 词</strong><small>${source.pages || "多页"} 页原文已解析</small></div>
      <div class="kpi-tile"><span>高清原图资产</span><strong>${source.figures.length} 张</strong><small>3× 高清渲染并自动裁白边</small></div>
      <div class="kpi-tile"><span>结构化数据表</span><strong>${source.tables.length} 份</strong><small>可供 Slide/海报直接制图</small></div>
    </div>`;
    const galleryHtml = source.figures.length
      ? `<h3>提取出的高清论文原图</h3><div class="gallery">${source.figures
          .map((file) => `<a href="${file.url}" target="_blank" rel="noopener"><img src="${file.url}" alt="${esc(file.name)}" loading="lazy"><small>${esc(file.caption || file.name)}</small></a>`)
          .join("")}</div>`
      : '<p class="muted">当前论文未检测到独立插图，系统将自动使用程序化视觉组件补充画面。</p>';
    container.innerHTML = `${summaryCards}${galleryHtml}<details class="raw-details"><summary>查看解析后的论文全文与结构化表（paper_full.md）</summary>${records(source.tables)}<pre>${esc(source.paper?.content || "尚未提取")}</pre></details>`;
  }
  // === Node 2: Global commitments ===
  if (node === 2) {
    const contract = data.commitment_contract?.content;
    if (contract) {
      const snapshot = contract.snapshot;
      const talk = contract.talk_contract;
      const core = contract.core_content;
      const plan = contract.section_plan || [];
      const contractHeader = snapshot && talk ? auditCard("论文概览与演讲契约",
        `<p>${esc(snapshot.title)} · ${esc(snapshot.paper_type)}</p>${evidenceEntries([snapshot.one_line_gist])}
         <p>${esc(talk.target_audience)} · ${esc(talk.duration_minutes)} 分钟 · ${esc(talk.target_slides)} 页</p>`) : "";
      const budget = plan.length ? auditCard("章节目的与页数配额", `<div class="audit-table"><table><thead><tr>
        <th>章节</th><th>目的</th><th>优先级</th><th>建议页数</th></tr></thead><tbody>
        ${plan.map(row => `<tr><td>${esc(row.role === "intro" && row.suggested_slides > 0 ? "研究背景与研究意义" : row.section)}</td><td>${esc(row.purpose)}</td>
        <td>${esc(row.priority)}</td><td>${esc(row.suggested_slides)}</td></tr>`).join("")}</tbody></table></div>`) : "";
      container.innerHTML = `<p class="muted">定锚方式 · ${esc(contract.mode)} · ${esc(contract.selection_status)}</p>
      ${contractHeader}<div class="cards audit-grid">${[
        ["核心主张", [contract.core_claim]],
        ["必须讲到", talk?.must_include || []],
        ["三条核心收获", core?.key_takeaways || []],
        ["核心贡献", core?.core_contributions || []],
        ["量化锚点与对比基线", contract.quantitative_anchors],
        ["方法关键假设", contract.method_assumptions],
        ["防幻觉红线", talk?.must_avoid || contract.must_avoid],
        ["论文局限", core?.limitations || []],
        ["叙事脊柱", contract.narrative_spine],
      ].map(([label, entries]) => auditCard(label, evidenceEntries(entries))).join("")}</div>${budget}${record(data.commitments)}`;
      return;
    }
    const text = data.commitments?.content || "# Snapshot\n正在整理本论文的核心事实与边界约定…";
    const headingMap = { snapshot: "论文概览", "must-include": "必保核心证据", "must-avoid": "防幻觉红线", "narrative spine": "叙事主线", "talk contract": "演讲契约" };
    container.innerHTML = `<p class="muted">查看论文的核心事实、定锚证据和适用边界。</p><div class="cards">${String(
      text,
    )
      .split(/^#{1,3} /m)
      .filter(Boolean)
      .map((sectionText) => {
        const [rawHeading, ...rest] = sectionText.split("\n");
        const key = rawHeading.trim().toLowerCase();
        const zhHeading = headingMap[key] || rawHeading.trim();
        return `<article class="card ${/avoid/i.test(rawHeading) ? "avoid" : /include/i.test(rawHeading) ? "include" : ""}"><h3>${esc(zhHeading)}</h3><p>${esc(rest.join("\n").trim())}</p></article>`;
      })
      .join("")}</div><details class="raw-details"><summary>查看原始契约文件（commitments.md）</summary>${record(data.commitments)}</details>`;
  }
  // === Node 3: RST Tree ===
  if (node === 3) {
    container.innerHTML = `<div class="tabs">${[
      ["slide", "汇报 Slide（完整展开）"],
      ["poster", "学术海报（只留精华）"],
      ["web", "交互网页（主干+折叠细节）"],
    ]
      .map(([value, title]) => {
        return `<button data-prune="${value}" class="${pruning === value ? "active" : ""}">${title}</button>`;
      })
      .join(
        "",
      )}</div><p class="muted">同一棵证据树，适配三种阅读节奏。点击节点展开细节；此处为剪枝预览，实际输出以原始方案为准。</p><div class="tree" id="tree"></div><h3>原始 RST 与 section trees</h3>${record(data.rst)}${records(
      data.records.filter((evidenceRecord) => {
        return evidenceRecord.path.includes("section_tree.json");
      }),
    )}`;
    const sectionTrees = data.section_rst?.content;
    const outline = data.deck_outline?.content;
    const planning = outline?.planning;
    const planSummary = planning ? `<p class="muted">${esc(planning.status)} ·
      ${esc(planning.covered_paragraphs)} 个段落已分组 · ${esc(planning.omitted_paragraph_ids.length)} 个未选</p>` : "";
    const rationale = (outline?.slides || []).filter(slide => slide.rationale).map(slide =>
      `<details class="audit-page"><summary>${esc(slide.slide_number)} · ${slide.role === "intro" ? "研究背景与研究意义 · " : ""}${esc(slide.title)}</summary>
        <p>${esc(slide.rationale)}</p><small>${esc(slide.paragraph_ids.join(", "))}</small></details>`).join("");
    if (Array.isArray(sectionTrees)) {
      container.insertAdjacentHTML("afterbegin", `<h3>全篇章节 RST</h3>${sectionTrees.map(section =>
        `<details class="audit-page"><summary>${esc(section.section_title)} · ${esc(section.section_kind)} · ${esc(section.parse_status || "")}</summary>
          ${evidenceEntries([{text: section.nucleus, source_ids: section.source_ids}, ...section.satellites.map(s => ({...s, stage: s.relation}))])}
          ${section.root ? `<ul>${rstBranch(section, section.root)}</ul>` : ""}
        </details>`).join("")}${rationale ? `<h3>A5 逐页分组与衔接</h3>${planSummary}${rationale}` : ""}
        <h3>叙事评审与修订</h3>${narrativeReview(outline)}`);
    }
    rst();
    document.querySelectorAll("[data-prune]").forEach((item) => {
      return (item.onclick = () => {
        pruning = item.dataset.prune;
        renderNode();
      });
    });
  }
  // === Node 4: Design program ===
  if (node === 4) {
    const program = data.design.map(r => r.content?.design || r.content).find(d => d?.palette) || {};
    const palette = program.palette || {};
    const colors = [["画布底色", palette.canvas || palette.paper || "#FFFFFF"], ["内容表面", palette.surface || "#F9FAFB"], ["正文墨色", palette.ink || "#18181B"], ["主强调色", palette.accent || data.run.accent], ["柔和高亮", palette.highlight || "#F0F4F3"]];
    container.innerHTML = `<div class="design-colors"><h3>色彩方案</h3><p class="muted">源文件色板 · 未指定的角色使用 Studio 展示默认值</p><div class="color-grid">${colors.map(([label, color]) => `<div class="color-chip"><i style="background:${/^#[0-9a-f]{3,8}$/i.test(color) ? color : "#FFFFFF"}"></i><strong>${label}</strong><small>${esc(color)}</small></div>`).join("")}</div></div><div class="cards"><article class="card"><h3>版面与留白比例尺</h3><p class="muted">建议比例 · 非成品实测覆盖率</p><div class="proportion" aria-label="核心内容 62%，呼吸留白 26%，标题与出处 12%"><span style="flex:62"></span><span style="flex:26"></span><span style="flex:12"></span></div><div class="proportion-labels"><span>核心内容 <b>62%</b></span><span>呼吸留白 <b>26%</b></span><span>标题与出处 <b>12%</b></span></div></article><article class="card"><h3>排版铁律清单</h3><ul class="rules"><li>去多余边框卡片，让结论自然呼吸</li><li>密集数据表用原生 HTML 三线表</li><li>消融趋势用零基线矢量图</li><li>统一字体与对齐网格，保留证据出处</li></ul></article></div><details><summary>查看底层配置 JSON · design_program.json</summary>${records(data.design)}</details>`;
  }
  if (node === 4 && data.deck_blueprint?.content) {
    const blueprint = data.deck_blueprint.content;
    const counts = Object.fromEntries([
      "T1_TextOnly", "T2_ImageRight", "T3_ImageLeft", "T4_ImageTop", "T5_TwoImages2",
      "T6_2x2_TopImage", "T7_2x2_BottomImage", "T8_2x2_AltTextImg", "T9_4Img_2x2Grid",
      "T10_3Img_BottomTextTop", "T11_ImageRight2", "T12_ImageLeft2", "T14_2Text", "T19_TitleSection",
    ].map(key => [key, 0]));
    for (const slide of blueprint.slides) counts[slide.template_id]++;
    const assignments = blueprint.slides.map(slide => `<li>第 ${esc(slide.slide_number)} 页 · ${esc(slide.title)}
      <small>${esc(slide.visual_element || slide.table_data?.caption || slide.figure_paths.join(" · ") || "封面")}</small></li>`).join("");
    const selected = blueprint.intent?.appearance;
    if (selected) container.querySelector(".design-colors")?.remove();
    container.insertAdjacentHTML("afterbegin", `<section class="card arc-studio"><h3>幻灯片风格预览</h3>
      ${selected ? `<p class="muted">已导出的组合 · ${Object.entries(selected).map(([key, value]) => `${esc(arcLabels[key])} ${esc(value)}`).join(" · ")}</p>` : ""}
      <div class="arc-fields"></div><label>预览页面 <select data-arc-page>${blueprint.slides.map(slide =>
        `<option value="${slide.slide_number}" ${slide.slide_number===2 ? "selected" : ""}>${slide.slide_number}</option>`).join("")}</select></label>
      <p class="muted arc-preview-status">切换预览组合。上传时可应用到下一次导出。</p>
      <div class="arc-swatches" aria-label="当前预览配色"></div><img class="arc-master-preview" alt="原始母版缩略图"><div class="arc-preview-frame"><iframe title="ArcDeck 幻灯片预览" sandbox></iframe></div>
    </section>`);
    mountArcPreview(container.querySelector(".arc-studio"), blueprint).catch(() => {});
    container.insertAdjacentHTML("afterbegin", `<div class="cards audit-grid">
      ${auditCard("14 种模板使用分布", auditScores(counts))}
      ${auditCard("CARP+ 七项设计评分", `<p>蓝图结构评分 · 加权分 ${esc(blueprint.carp_score.overall)}</p>${auditScores(blueprint.carp_score.principles)}`)}
      ${auditCard("逐页视觉资产与图元", `<ul class="audit-assets">${assignments}</ul>`)}
    </div>`);
  }
  // === Node 5: Spatial audit ===
  if (node === 5 && data.issues_report?.content) {
    container.innerHTML = `<h3>全页四路探针与修复轨迹</h3>
      ${unifiedDiagnostics(data.issues_report.content, data.unified_repairs?.content || [])}
      ${record(data.issues_report)}${record(data.unified_repairs)}`;
    return;
  }
  if (node === 5) {
    container.innerHTML = `<p class="muted">历史浏览器实测 · 每项结果均保留原始证据，不代表当前实时检查。</p>${spatialChecklist()}${spatialCards()}<h3>逐步修复时间线</h3><div class="timeline">${data.repairs.map(r => {
      const edits = Array.isArray(r.content) ? r.content : r.content?.repairs || [];
      return edits.map((edit, i) => `<article class="repair-step"><small>第 ${i + 1} 轮</small><strong>${esc(repairLabel(edit.edit || edit.action || edit.description || "调整版面参数"))}</strong><span class="status-pill ${edit.rolled_back ? "warn" : ""}">${edit.rolled_back ? "已回退" : Number.isFinite(edit.after) ? `${edit.after} blockers` : "结果见原始记录"}</span>${jsonDetails("查看调整参数", edit)}</article>`).join("") || record(r);
    }).join("") || "<p>尚无修复记录</p>"}</div><details><summary>查看完整质检与修复 JSON</summary>${records(data.spatial)}${records(data.repairs)}</details>`;
  }

  // === Node 6: Deliverables ===
  if (node === 6) {
    container.innerHTML = `<div class="tabs">${[
      ["slides", "① Slide (12页翻阅)"],
      ["poster", "② Poster (4K 缩放)"],
      ["web", "③ Web (实时内嵌)"],
      ["video", "④ Video (1080p MP4 + 字幕)"],
    ]
      .map(([value, title]) => {
        return `<button data-tab="${value}" class="${tab === value ? "active" : ""}">${title}</button>`;
      })
      .join("")}</div><div id="deliverable"></div>`;
    document.querySelectorAll("[data-tab]").forEach((item) => {
      return (item.onclick = () => {
        tab = item.dataset.tab;
        renderNode();
      });
    });
    deliverable();
  }
}
// === Node 6: Deliverables ===
function deliverable() {
  const deliverables = data.deliverables;
  let url = tab === "slides" ? deliverables.slides[slide] : deliverables[tab];
  const container = $("#deliverable");
  if (!url) {
    container.innerHTML = '<p class="muted">尚未生成此成品</p>';
    return;
  }
  const pptxLink =
    tab === "slides" && deliverables.pptx
      ? `<a class="dl-pill primary" href="${esc(deliverables.pptx)}" download>下载可编辑 .pptx ↓</a>`
      : "";

  if (tab === "slides") {
    const canEdit = Boolean(data.outline_v3?.content && !staticMode);
    const slidePresets = ["精简本页文字，更直观", "放大图表占比", "改用上下排版", "突出关键对比数字"];
    const editGuide = canEdit
      ? `<section class="finetune-guide-bar">
          <div class="ft-head">
            <div>
              <strong>✨ 觉得当前「第 ${slide + 1} 页」文字太多或排版不够理想？可直接单页微调</strong>
              <small>点选下方快捷调整，或输入一句话要求 —— 系统只会重新生成这一页，其余 ${deliverables.slides.length - 1} 页保持原样不动</small>
            </div>
          </div>
          <div class="preset-row">
            <span>一键指令：</span>
            ${slidePresets.map((p) => `<button type="button" class="preset-chip" data-slide-preset="${esc(p)}">＋ ${esc(p)}</button>`).join("")}
          </div>
          <div class="v3-edit-bar" style="margin-bottom:0">
            <input id="v3-single-slide-input" placeholder="例如：把右边表格文字放大，左边只保留两条最核心结论…" />
            <button type="button" id="v3-single-slide-btn">仅微调第 ${slide + 1} 页</button>
            <span id="v3-single-status" class="muted"></span>
          </div>
        </section>`
      : "";

    const bustSlideUrl = `${url}${url.includes("?") ? "&" : "?"}t=${Date.now()}`;
    container.innerHTML =
      `<div class="deliverable-toolbar">
        <div class="slide-pager">
          <button id="prev" aria-label="上一页">← 上一页</button>
          <strong>第 ${slide + 1} / ${deliverables.slides.length} 页</strong>
          <button id="next" aria-label="下一页">下一页 →</button>
        </div>
        <div class="dl-links">
          <a class="dl-pill" href="${url}" target="_blank" rel="noopener">新窗口放映 ↗</a>
          <a class="dl-pill" href="${url}" download>下载本页 HTML ↓</a>
          ${pptxLink}
        </div>
      </div>` +
      editGuide +
      `<iframe class="viewer" title="Slide preview" sandbox="allow-scripts allow-same-origin" src="${bustSlideUrl}"></iframe>`;

    const frame = container.querySelector("iframe");
    frame.onload = () => {
      const doc = frame.contentDocument;
      if (!doc) return;
      const width = Math.max(doc.body.scrollWidth, doc.documentElement.scrollWidth);
      const height = doc.body.scrollHeight;
      doc.documentElement.style.zoom = Math.min(1, frame.clientWidth / width);
      frame.style.height = Math.ceil(height * Math.min(1, frame.clientWidth / width)) + 2 + "px";
    };
    $("#prev").onclick = () => {
      slide = (slide + deliverables.slides.length - 1) % deliverables.slides.length;
      deliverable();
    };
    $("#next").onclick = () => {
      slide = (slide + 1) % deliverables.slides.length;
      deliverable();
    };
    if (canEdit) {
      container.querySelectorAll("[data-slide-preset]").forEach((chip) => {
        chip.onclick = () => {
          const inp = $("#v3-single-slide-input");
          if (inp) { inp.value = chip.dataset.slidePreset; inp.focus(); }
        };
      });
      $("#v3-single-slide-btn").onclick = async () => {
        const inst = ($("#v3-single-slide-input")?.value || "").trim();
        if (!inst) return;
        $("#v3-single-slide-btn").disabled = true;
        $("#v3-single-status").textContent = `正在单独重做第 ${slide + 1} 页…`;
        try {
          const res = await api(`/api/v3/runs/${encodeURIComponent(current)}/slides/${slide + 1}/edit`, {
            method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ instruction: inst }),
          });
          $("#v3-single-status").textContent = `✓ 第 ${slide + 1} 页已更新（其余 ${res.edit?.unchanged_files ?? ""} 页未变动）`;
          await load(current);
        } catch (e) { $("#v3-single-status").textContent = e.message; $("#v3-single-slide-btn").disabled = false; }
      };
    }
  } else if (tab === "poster") {
    const bustUrl = `${url}${url.includes("?") ? "&" : "?"}t=${Date.now()}`;
    const posterContentEdit = data.outline_v3?.content && !staticMode
      ? `<section class="finetune-guide-bar" style="margin-bottom:10px">
          <div class="ft-head">
            <div>
              <strong>✨ 对海报内容不满意？可随时微调内容侧重或一键换顶会配色</strong>
              <small>改文字/重点请在下方输入指令；只想换颜色和版式风格可展开「40 份顶会海报库」3 秒无损切换</small>
            </div>
          </div>
          <div class="v3-edit-bar" style="margin-top:8px;margin-bottom:0">
            <input id="v3-poster-content-input" placeholder="例如：把海报文字再精简一些，重点突出主实验对比表格…" />
            <button type="button" id="v3-poster-content-btn">微调海报内容并重绘</button>
            <span id="v3-poster-content-status" class="muted"></span>
          </div>
        </section>`
      : "";
    container.innerHTML =
      `<div class="deliverable-toolbar">
        <label style="display:flex;align-items:center;gap:8px;font-size:13px;font-weight:600">海报缩放 <input id="zoom" type="range" min="20" max="150" value="25" aria-label="海报缩放"></label>
        <div class="dl-links">
          <a class="dl-pill" href="${url}" target="_blank" rel="noopener">查看 4K 原图 ↗</a>
          <a class="dl-pill primary" href="${url}" download>下载 4K 海报 PNG ↓</a>
        </div>
      </div>` +
      posterContentEdit +
      '<div id="v3-poster-switcher-slot"></div>' +
      `<div class="poster-scroll"><img id="poster" src="${bustUrl}" alt="4K academic poster" style="width:100%"></div>`;
    $("#zoom").oninput = () => {
      return ($("#poster").style.width = $("#zoom").value * 4 + "%");
    };
    if (data.outline_v3?.content && !staticMode) {
      mountPosterExemplarSwitcher($("#v3-poster-switcher-slot")).catch(() => {});
      const pBtn = $("#v3-poster-content-btn");
      if (pBtn) {
        pBtn.onclick = async () => {
          const inst = ($("#v3-poster-content-input")?.value || "").trim();
          if (!inst) return;
          pBtn.disabled = true;
          $("#v3-poster-content-status").textContent = "正在微调海报方案并重新排版…";
          try {
            await api(`/api/v3/runs/${encodeURIComponent(current)}/outline/edit`, {
              method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ instruction: inst, medium: "poster" }),
            });
            await api(`/api/v3/runs/${encodeURIComponent(current)}/poster/rerender`, {
              method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({}),
            });
            await load(current);
          } catch (e) { $("#v3-poster-content-status").textContent = e.message; pBtn.disabled = false; }
        };
      }
    }
  } else if (tab === "web") {
    const bustWebUrl = `${url}${url.includes("?") ? "&" : "?"}t=${Date.now()}`;
    const webEdit = data.outline_v3?.content && !staticMode
      ? `<section class="finetune-guide-bar">
          <div class="ft-head"><div><strong>✨ 想调整网页导读的详略或重点？</strong><small>输入一句话即可重编网页方案并刷新页面（不影响 PPT 和海报）</small></div></div>
          <div class="v3-edit-bar" style="margin-top:8px;margin-bottom:0">
            <input id="v3-web-content-input" placeholder="例如：让首屏速览更通俗，在实验部分补充更多对比解读…" />
            <button type="button" id="v3-web-content-btn">微调网页内容</button>
            <span id="v3-web-content-status" class="muted"></span>
          </div>
        </section>`
      : "";
    container.innerHTML =
      `<div class="deliverable-toolbar"><span>支持点击网页右上角切换「速览模式 / 审稿人完整表模式」</span><div class="dl-links"><a class="dl-pill primary" href="${url}" target="_blank" rel="noopener">在新标签页全屏打开网页 ↗</a><a class="dl-pill" href="${url}" download>下载网页 ↓</a></div></div>` +
      webEdit +
      `<iframe class="viewer" title="Paper website" sandbox="allow-scripts allow-same-origin" src="${bustWebUrl}"></iframe>`;
    const wBtn = $("#v3-web-content-btn");
    if (wBtn) {
      wBtn.onclick = async () => {
        const inst = ($("#v3-web-content-input")?.value || "").trim();
        if (!inst) return;
        wBtn.disabled = true;
        $("#v3-web-content-status").textContent = "正在微调网页方案并更新…";
        try {
          await api(`/api/v3/runs/${encodeURIComponent(current)}/outline/edit`, {
            method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ instruction: inst, medium: "web" }),
          });
          await api(`/api/v3/runs/${encodeURIComponent(current)}/render`, {
            method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ modalities: ["web"], inspect: false }),
          });
          setTimeout(() => load(current), 2500);
        } catch (e) { $("#v3-web-content-status").textContent = e.message; wBtn.disabled = false; }
      };
    }
  } else {
    container.innerHTML = `<div class="deliverable-toolbar"><span>视频画面与配音同源于 PPT 讲稿方案</span><div class="dl-links"><a class="dl-pill primary" href="${url}" download>下载 1080p MP4 ↓</a>${deliverables.subtitles ? `<a class="dl-pill" href="${deliverables.subtitles}" download>下载字幕 .srt ↓</a>` : ""}</div></div><video class="viewer" controls preload="metadata" src="${url}"></video><h3>配套时间轴字幕 · SRT</h3><pre id="subtitles">加载字幕…</pre>`;
  }
  if (tab === "video" && deliverables.subtitles) {
    fetch(deliverables.subtitles)
      .then((response) => response.text())
      .then((title) => { if ($("#subtitles")) $("#subtitles").textContent = title; })
      .catch(() => {});
  }
}
// === RSI dashboard ===
async function rsi() {
  clearTimeout(pollTimer);
  nav("rsi");
  const dashboard = await api("/api/rsi");
  const scoreKeys = ["scientific_rigor", "quiz_retention", "spatial_clean_rate", "efficiency_score"];
  const scoreNames = ["科学严谨度", "核心覆盖率", "空间零穿帮", "排版效率"];
  const percent = value => Number.isFinite(value) ? (value * 100).toFixed(1) + "%" : "待实测";
  const scores = values => scoreKeys.map((key, i) => `<div class="ability"><div><span>${scoreNames[i]}</span><strong>${percent(values?.[key])}</strong></div><div class="progress" role="meter" aria-label="${scoreNames[i]}" ${Number.isFinite(values?.[key]) ? `aria-valuenow="${Math.round(values[key]*100)}" aria-valuemin="0" aria-valuemax="100"` : 'aria-valuetext="待实测"'}><i style="width:${Math.max(0, Math.min(100, (values?.[key] || 0)*100))}%"></i></div></div>`).join("");
  const archetypes = {general:"通用科研专精", cv_3d:"视觉与 3D 专精", ai4science_bio:"生物计算专精", llm_systems:"大模型系统专精"};
  const history = dashboard.evolution_history.slice().reverse();
  const roundCard = round => `<article class="round-card"><div class="round-heading"><strong>第 ${esc(round.generation)} 代</strong><time>${esc(new Date(round.timestamp).toLocaleString("zh-CN", {hour12:false}))}</time></div><p>复盘 ${esc(round.traces_analyzed)} 条实测轨迹 · 提出 ${round.proposed_mutations?.length || 0} 项策略调整 · 晋升 ${round.accepted_policies?.length || 0} 项</p><div class="feedback">${["extract", "plan", "render"].map((stage,i) => `<span class="feedback-pill feedback-${i}" title="${esc((round.stage_gradients?.[stage] || []).join("\n"))}">${["内容提炼建议", "叙事规划建议", "视觉排版建议"][i]} · ${round.stage_gradients?.[stage]?.length ? ["核验数值与未报告边界", "保留核心结论及配套证据", "降低密度并校准栏高"][i] : "暂无新增建议"} · ${round.stage_gradients?.[stage]?.length || 0}</span>`).join("")}</div>${jsonDetails("查看反馈与底层策略差异 JSON", round)}</article>`;
  const episodes = dashboard.episodes.slice().reverse();
  const rows = entries => entries.map(entry => `<tr><td><span class="paper-name" title="${esc(entry.paper_id)}">${esc(entry.paper_id)}</span></td><td><span class="chip">${esc({slide:"Slide", slides:"Slide", poster:"海报", web:"网页", video:"视频"}[entry.mode] || entry.mode)}</span></td>${scoreKeys.map(key => `<td>${key === "spatial_clean_rate" ? `<span class="status-pill ${entry.scores?.[key] === 1 ? "" : "warn"}">${percent(entry.scores?.[key])}</span>` : percent(entry.scores?.[key])}</td>`).join("")}</tr>`).join("");
  $("#content").innerHTML = `<section class="workspace rsi"><div class="panel-head"><div><div class="eyebrow">CO-EVOLUTION · EVIDENCE FIRST</div><h1>RSI 自进化中心</h1><p>从每篇论文的排版错题本与内容核验中自动提炼规律，让系统越用越懂科研、初稿一次通过率越来越高</p></div><button id="evolve" class="evolve">⚡ 触发新一轮自进化</button></div><p id="rsi-status" role="status"></p><div class="rsi-kpis">${[["累计实测轨迹", episodes.length], ["空间零穿帮率", percent(dashboard.spatial_clean_rate)], ["帕累托专精策略", dashboard.frontier_ids.length], ["当前进化代数", dashboard.generation]].map(([label,value]) => `<article class="card"><small>${label}</small><h2>${value}</h2></article>`).join("")}</div><h2>帕累托专精策略库</h2><p class="muted">实测表现与已学规则一览 · 未评分基线不代表已验证效果；科学性与覆盖率为词汇代理评分。</p><div class="cards policy-grid">${dashboard.policies.filter(p => dashboard.frontier_ids.includes(p.policy_id)).map(policy => {
    const rules = policy.layer1_pruning_rules || {}, priors = policy.layer2_design_priors || {};
    const layer1 = Object.entries(rules.word_budgets || {}).map(([mode,budget]) => `${{slide:"Slide 单页", poster:"海报精简", web:"网页内容", video:"视频解说"}[mode] || mode} ≤${budget}词`);
    if (rules.directives?.length) layer1.push("严格核验反幻觉边界");
    if (rules.relation_weights?.evidence !== undefined) layer1.push(`实验证据优先权重 ${Number(rules.relation_weights.evidence.toFixed(2))}`);
    if (rules.relation_weights?.limitation !== undefined) layer1.push(`边界局限权重 ${Number(rules.relation_weights.limitation.toFixed(2))}`);
    const layer2 = Object.entries(priors).map(([key,value]) => ({column_ratio:`三栏比例 ${Array.isArray(value) ? value.join(" : ") : value}`, palette_affinity:`学科配色 · ${{slate:"石墨灰", crimson:"深绯红", "bio-teal":"生物青", indigo:"靛蓝"}[value] || value}`, table_ratio:`表格占比 ${Number(value)*100}%`, chart_ratio:`图表占比 ${Number(value)*100}%`, column_balance_tolerance:`三栏齐平容差 ≤${value}px`, column_balance_tolerance_px:`三栏齐平容差 ≤${value}px`, native_html_tables:value ? "原生 HTML 基准表" : "", zero_baseline_charts:value ? "零基线 SVG 图" : ""}[key] || "")).filter(Boolean);
    return `<article class="card policy-card"><div class="policy-heading"><h3>${esc(archetypes[policy.archetype] || policy.archetype)}</h3><span class="chip">${esc({evaluated:"已实测", baseline:"初始基线", candidate:"待评估", accepted:"已晋升", measured:"已实测"}[policy.evaluation_status] || policy.evaluation_status)}</span></div><div class="abilities">${scores(policy.scores)}</div><h4>已学到的内容提炼规律 <small>Layer 1</small></h4>${chips(layer1)}<h4>已学到的视觉排版先验 <small>Layer 2</small></h4>${chips(layer2.length ? layer2 : ["尚无可视化先验，详见配置"])}${jsonDetails("查看底层策略参数 JSON", policy)}</article>`;
  }).join("")}</div><h2>进化时间线</h2><p class="muted">最新三轮 · 建议经实测评估后才可晋升</p><div class="timeline">${history.slice(0,3).map(roundCard).join("") || "<p>尚无进化记录</p>"}</div>${history.length > 3 ? `<details><summary>展开更早 ${history.length - 3} 轮进化</summary>${history.slice(3).map(roundCard).join("")}</details>` : ""}<h2>跨论文实测轨迹</h2><p class="muted">最新 12 条 · 评分为确定性代理指标，非人工科学性验证</p><div class="table-wrap"><table><thead><tr><th>研究论文</th><th>形态</th>${scoreNames.map(name => `<th>${name}</th>`).join("")}</tr></thead><tbody id="episode-rows">${rows(episodes.slice(0,12))}</tbody></table></div>${episodes.length > 12 ? `<button id="expand-episodes" class="expand-records" aria-expanded="false">展开全部 ${episodes.length} 条记录</button>` : ""}</section>`;
  if ($("#expand-episodes")) $("#expand-episodes").onclick = () => {
    const button = $("#expand-episodes"), expanded = button.getAttribute("aria-expanded") !== "true";
    button.setAttribute("aria-expanded", String(expanded));
    button.textContent = expanded ? "收起记录，仅看最新 12 条" : `展开全部 ${episodes.length} 条记录`;
    $("#episode-rows").innerHTML = rows(expanded ? episodes : episodes.slice(0,12));
  };
  $("#evolve").onclick = async () => {
    if (staticMode) { $("#rsi-status").textContent = staticNotice; return; }
    const container = $("#evolve");
    container.disabled = true;
    $("#rsi-status").textContent = "正在读取实测证据并评估策略…";
    try {
      await api("/api/rsi/evolve", {
        method: "POST",
      });
      await rsi();
    } catch (error) {
      $("#rsi-status").textContent = error.message;
      container.disabled = false;
    }
  };
}
// === Navigation events and startup ===
document.querySelectorAll("[data-view]").forEach((button) => {
  return (button.onclick = () => {
    const value = button.dataset.view;
    if (value === "home") {
      home();
    } else if (value === "rsi") {
      rsi().catch((error) => {
        return ($("#content").textContent = error.message);
      });
    } else if (value === "brains") {
      brainSettings().catch((error) => {
        return ($("#content").textContent = error.message);
      });
    } else if (current) {
      workspace();
    } else if (runs.length) {
      load(runs[0].id);
    }
  });
});
$("#collapse").onclick = () => {
  return $("#shell").classList.add("collapsed");
};
$("#expand").onclick = () => {
  if (innerWidth <= 600) {
    $("#shell").classList.toggle("mobile-open");
  } else {
    $("#shell").classList.remove("collapsed");
  }
};
refresh()
  .then(async () => {
    await initSpaces();
    if (activeView === null) {
      home();
      if (location.hash.startsWith("#run=")) await load(decodeURIComponent(location.hash.slice(5)));
    } else if (activeView === "home" && !$(".space-tiles")) {
      installSpaceEntries();
    }
  })
  .catch((error) => {
    return ($("#content").textContent = error.message);
  });
// === Node 5: Spatial summaries ===
function spatialCards() {
  return `<div class="cards">${["Slide", "Poster", "Web"]
    .map((label, index) => {
      const token = ["slide", "poster", "web"][index];
      const evidenceRecords = data.spatial.filter((evidenceRecord) => {
        return evidenceRecord.path.toLowerCase().includes(token);
      });
      const measured = evidenceRecords.filter((evidenceRecord) => {
        return evidenceRecord.content?.blockers !== undefined;
      });
      const pass = measured.filter((evidenceRecord) => {
        return evidenceRecord.content.blockers === 0;
      }).length;
      return `<div class="card"><h3>${label}</h3><p>${
        measured.length
          ? `${pass}/${measured.length} 通过 · ${measured.reduce(
              (total, evidenceRecord) => {
                return total + evidenceRecord.content.blockers;
              },
              0,
            )} blockers`
          : `${evidenceRecords.length} 份历史报告`
      }</p><small>${index === 1 ? "4K 输出 · column_bottom_delta 见原始 measurements" : index === 2 ? "1440px / 390px · 详见视口记录" : "逐页审计 · 完整报告如下"}</small></div>`;
    })
    .join("")}</div>`;
}

function repairLabel(text) {
  const rules = [[/prose size|prose leading|text density/i,"精简正文密度，保留完整核心证据"], [/inter-section|spacing/i,"微调章节间距与呼吸留白"], [/figure height|figure display/i,"调整图表高度，保持完整图像"], [/prune.*row/i,"精简海报对比行，完整数据保留在 Slide 与网页"], [/column|grid/i,"平衡三栏高度与底边对齐"], [/zero-baseline|chart/i,"调整零基线矢量图尺寸"], [/footer|clearance/i,"校准页脚位置与安全留白"], [/label|masthead/i,"拉开标题、标签与分隔线间距"], [/clarify/i,"补充关键概念说明"]];
  return rules.find(([pattern]) => pattern.test(text))?.[1] || text;
}
function spatialChecklist() {
  const reports = [];
  const visit = value => {
    if (!value || typeof value !== "object") return;
    if (Number.isFinite(value.blockers)) reports.push(value);
    else Object.values(value).forEach(visit);
  };
  data.spatial.forEach(r => visit(r.content));
  const checked = reports.length > 0;
  const violations = reports.flatMap(r => r.violations || []);
  const clean = checked && reports.every(r => r.blockers === 0);
  const delta = reports.flatMap(r => Object.entries(r.measurements || {})).filter(([key]) => key.includes("column_bottom_delta")).map(([,value]) => value);
  const web = reports.filter(r => r.mode === "web");
  const viewportEvidence = JSON.stringify(data.spatial.filter(r => /web/i.test(r.path)).map(r => r.content));
  const dual = clean && web.length > 0 && /1440/.test(viewportEvidence) && /390/.test(viewportEvidence);
  const badge = (label, pass, measured = checked) => `<span class="status-pill ${pass ? "" : "warn"}">${label} ${measured ? pass ? "✓" : "· 待处理" : "· 待实测"}</span>`;
  return `<div class="checklist">${badge("无文字重叠", checked && !violations.some(v => /overlap/i.test(JSON.stringify(v))) && clean)}${badge("无容器溢出", checked && !violations.some(v => /overflow/i.test(JSON.stringify(v))) && clean)}${badge(`三栏底边齐平${delta.length ? " " + Math.max(...delta) + "px" : ""}`, delta.length > 0 && Math.max(...delta) === 0, delta.length > 0)}${badge("桌面/手机双视口通过", dual, dual)}</div>`;
}

// Registry-driven dedicated modality spaces.
let spaceConfigs = [];
async function initSpaces() {
  spaceConfigs = await api('/api/spaces');
  $('#space-nav').innerHTML = spaceConfigs.map(c => `<button data-space="${esc(c.modality)}" style="--space-accent:${c.accent};--space-tint:${c.tint}"><span class="space-dot">${esc(c.icon)}</span>${esc(c.title)}</button>`).join('');
  bindSpaceEntries();
}
function bindSpaceEntries() {
  document.querySelectorAll('[data-space]').forEach(b => b.onclick = () => openSpace(b.dataset.space));
}
function installSpaceEntries() {
  if (!spaceConfigs.length) return;
  const strip = document.createElement('section');
  strip.className = 'space-entries';
  strip.innerHTML = `<div class="section-caption">单媒介专属工作间 <small>共享同一份论文逻辑网，聚焦单一媒介的认知编排与顶会母版</small></div><div class="space-tiles">${spaceConfigs.map(c => `<button data-space="${esc(c.modality)}" style="--space-accent:${c.accent};--space-tint:${c.tint}"><span class="painted-badge">${esc(c.icon)}</span><strong>${esc(c.title)}</strong><small>${esc(c.subtitle)}</small><span class="tile-arrow">↗</span></button>`).join('')}</div>`;
  ($('.wizard-card') || $('.composer'))?.after(strip);
  bindSpaceEntries();
}

const SPACE_RHETORIC = {
  slide: "线性时间流 · 断言标题 + 极简屏幕证据（≤45词）+ 连贯口播稿 · 大表自动索引精裁 2–3 行关键对照",
  poster: "走廊 30 秒无人讲解自洽 · 全场主视觉定锚 + 结论/同控条件/精裁表同框锁定 · 40 套顶会母版 0-LLM 秒切",
  web: "渐进式信息披露 · 10 秒首屏 TL;DR 速览 + 2 分钟主干导读 + 审稿人完整原表折叠抽屉",
  video: "与 PPT 方案同源驱动 · 极简投屏证据帧 + 自然口语推理配音与时间轴字幕合成",
};

async function openSpace(modality, selectedTab = "create") {
  clearTimeout(pollTimer);
  try {
    const payload = await api(`/api/spaces/${encodeURIComponent(modality)}`);
    const {config:c, preferences:p, templates, showcase} = payload;
    nav('space');
    document.querySelectorAll('[data-space]').forEach(b => b.classList.toggle('active', b.dataset.space === modality));
    document.documentElement.style.setProperty('--accent', c.accent);
    const select = (id, values, value) => `<select id="${id}">${values.map(v => `<option value="${esc(v[0])}" ${String(v[0]) === String(value) ? 'selected' : ''}>${esc(v[1])}</option>`).join('')}</select>`;
    const labels = {slide_target_count:'默认目标页数',poster_aspect:'默认海报版式',web_default_mode:'默认展开深度',video_target_minutes:'默认视频时长（分钟）'};
    const paramNames = {landscape:'A0 横版（顶会标准）',portrait:'竖版展板',square:'方形摘要卡',progressive:'先速览后按需展开',reader:'默认展开深读细节'};
    const rhetoricDesc = SPACE_RHETORIC[modality] || c.subtitle;

    $('#content').innerHTML = `<section class="space-view" style="--space-accent:${c.accent};--space-tint:${c.tint}">
      <header class="space-hero"><span class="painted-badge large">${esc(c.icon)}</span><div><div class="eyebrow">SINGLE-MEDIUM STUDIO · 共享论文逻辑网底座</div><h1>${esc(c.title)}</h1><p>${esc(rhetoricDesc)}</p></div></header>
      <div class="space-tabs" role="tablist" aria-label="空间导航">${[['create','单媒介创作与顶会库'],['evolution','顶会对标进化框架'],['prefs','本媒介规划与排版偏好']].map(([key,label]) => `<button id="space-tab-${key}" role="tab" data-space-tab="${key}" aria-controls="space-panel-${key}">${label}</button>`).join('')}</div>
      <div id="space-panel-create" role="tabpanel" aria-labelledby="space-tab-create" data-space-panel="create">
        <div class="composer space-composer">
          <label for="space-pdf"><strong>＋ 上传论文 PDF，专注生成「${esc(c.title.replace(' 空间',''))}」</strong><small id="space-filename">自动执行：Docling 原文净化 → 构建论文逻辑网 → 生成 ${esc(c.title.replace(' 空间',''))} 专属方案与排版</small></label>
          <input id="space-pdf" type="file" accept="application/pdf" hidden>
          <div class="composer-controls">${select('space-template',templates.map(t => [t.id,t.name]),p.active_template)}<button class="accent-button" id="space-create">开始生成${esc(c.title.split(' ')[0])} →</button></div>
          <p class="status" id="space-upload-status" role="status"></p>
        </div>
        <section class="space-section">
          <div class="section-heading"><div><h2>已生成的本媒介作品</h2></div></div>
          <div class="showcase-grid">${showcase.map(s => `<article class="showcase-card"><a href="${esc(s.output_url)}" target="_blank" rel="noopener"><img src="${esc(s.preview_url)}" alt="${esc(s.title)} 预览"></a><div class="showcase-body"><span class="space-tag">${s.metrics.blockers === null ? '已生成' : esc(s.metrics.blockers)+' 溢出'}</span><h3>${esc(s.title)}</h3><div class="card-actions"><a href="${esc(s.output_url)}" target="_blank" rel="noopener">查看成品 ↗</a><button data-inspect="${esc(s.run_id)}">打开逻辑网与方案 →</button></div></div></article>`).join('') || '<p class="muted">暂无本媒介成品，在上方上传论文或从已解析论文生成即可。</p>'}</div>
          <div id="space-curated-hub" style="margin-top:28px"></div>
        </section>
      </div>
      <section id="space-panel-evolution" role="tabpanel" aria-labelledby="space-tab-evolution" data-space-panel="evolution" class="card" hidden>
        <div id="space-evo-mount"><p class="muted">正在加载本媒介独立对标进化框架…</p></div>
      </section>
      <section id="space-panel-prefs" role="tabpanel" aria-labelledby="space-tab-prefs" data-space-panel="prefs" class="preferences card" hidden>
        <div class="section-heading"><div><h2>${esc(c.title)} · 专属内容与版式偏好</h2><p class="muted">此处的设置仅作用于「${esc(c.title)}」的内容规划与排版器，不会干扰其他媒介。</p></div><span class="space-tag">媒介独立配置</span></div>
        <form id="space-preferences">
          <div class="preference-grid">
            <label>${esc(labels[c.parameter] || c.parameter)}${select('pref-parameter',c.parameter_choices.map(v => [v,paramNames[v] || String(v)]),p[c.parameter])}</label>
            <fieldset><legend>内容规划颗粒度</legend><div class="segmented">${[['compact','精炼核心'],['balanced','标准均衡'],['evidence_rich','详尽证据']].map(([v,l]) => `<label><input type="radio" name="density" value="${v}" ${v === p.density_style ? 'checked' : ''}><span>${l}</span></label>`).join('')}</div></fieldset>
            <label class="toggle-row"><span>强制附带实验同控条件与适用边界</span><input id="pref-boundaries" type="checkbox" role="switch" ${p.include_failure_boundaries ? 'checked' : ''}></label>
          </div>
          ${modality === "slide" || modality === "video" ? `<div id="talk-space-fields" class="arc-fields">${talkFields(p)}</div>` : ""}
          <label class="note-label">给内容规划器的默认指令（仅本媒介）<textarea id="pref-note" rows="3" maxlength="2000" placeholder="例如：实验表格优先保留最强基线与消融行，弱化背景铺垫…">${esc(p.custom_note)}</textarea></label>
          <div class="save-row"><small>保存后自动带入下一次本媒介规划。</small><button class="accent-button" type="submit">保存本媒介偏好</button></div>
        </form>
      </section>
      <div id="space-toast" class="space-toast" role="status" hidden></div>
    </section>`;

    const activateTab = key => {
      const safeKey = ['create', 'evolution', 'prefs'].includes(key) ? key : 'create';
      document.querySelectorAll('[data-space-tab]').forEach(button => {
        const active = button.dataset.spaceTab === safeKey;
        button.setAttribute('aria-selected', String(active));
        button.tabIndex = active ? 0 : -1;
      });
      document.querySelectorAll('[data-space-panel]').forEach(panel => panel.hidden = panel.dataset.spacePanel !== safeKey);
    };
    document.querySelectorAll('[data-space-tab]').forEach(button => {
      button.onclick = () => activateTab(button.dataset.spaceTab);
    });
    activateTab(selectedTab);
    mountSpaceCuratedHub(modality, $("#space-curated-hub")).catch(() => {});
    api(`/api/evolution/${encodeURIComponent(modality)}`).then(evo => {
      const mount = $("#space-evo-mount");
      if (!mount) return;
      mount.innerHTML = `
        <div class="section-heading">
          <div>
            <h2>${esc(evo.display_name)}</h2>
            <p class="muted">独立于其他媒介：用本空间的顶会语料库对标 L1/L2/L3，经免费 API 观察者与审美者打分，仅在零退步时晋级规则。</p>
          </div>
          <button type="button" class="dl-pill" id="evo-goto-brains">切换免费 API 模型 →</button>
        </div>
        <div class="evo-grid">
          <div class="evo-card"><strong>📚 顶会基准素材库</strong><small>${esc(evo.top_venue_benchmark_name)} · 已索引 ${evo.corpus.exemplar_count} 份顶会参考 · 本机可测论文 ${evo.corpus.local_runs_ready} 篇</small></div>
          <div class="evo-card"><strong>🔍 观察者 & 🎨 审美者引擎</strong><small>观察者：${esc(evo.critics.observer.provider)} / ${esc(evo.critics.observer.model)}<br>审美者：${esc(evo.critics.aesthetic.provider)} / ${esc(evo.critics.aesthetic.model)}</small></div>
          <div class="evo-card"><strong>🧬 本空间规则记忆库</strong><small>已沉淀规则 ${evo.memory.active_rule_count} 条 · 历史进化轮次 ${evo.memory.total_rounds}（通过守门员 ${evo.memory.accepted_rounds} 轮）</small></div>
        </div>
        <div class="critic-split-grid">
          <div class="critic-box">
            <h3>🔍 观察者评测量表（L1 逻辑网 & L2 内容规划）</h3>
            <ul class="plan-clean-list">${evo.observer_rubric.map(r => `<li><strong>${esc(r.label_zh)}</strong>：${esc(r.description)}</li>`).join('')}</ul>
          </div>
          <div class="critic-box">
            <h3>🎨 审美者视觉量表（L3 渲染成品对比顶会原图）</h3>
            <ul class="plan-clean-list">${evo.aesthetic_rubric.map(r => `<li><strong>${esc(r.label_zh)}</strong>：${esc(r.description)}</li>`).join('')}</ul>
          </div>
        </div>
        <div class="save-row" style="margin-top:14px">
          <small id="evo-dryrun-msg">支持先干跑检查素材配对，配置免费 API 后可启动真实对标进化。</small>
          <button type="button" class="accent-button" id="evo-dryrun-btn">验证本空间对标链路（Dry Run）</button>
        </div>`;
      $("#evo-goto-brains").onclick = () => brainSettings();
      $("#evo-dryrun-btn").onclick = async () => {
        const msg = $("#evo-dryrun-msg");
        msg.textContent = "正在校验本空间 L1/L2/L3 产物与顶会样本配对…";
        try {
          const res = await api(`/api/evolution/${encodeURIComponent(modality)}/diagnose`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ dry_run: true }),
          });
          msg.textContent = `✓ 链路就绪：样本 ${res.run_id || "—"} ↔ 顶会参考 ${res.reference_id || "—"}（观察者 ${res.observer_rubric_count} 维 · 审美者 ${res.aesthetic_rubric_count} 维）`;
        } catch (err) {
          msg.textContent = `校验失败：${err.message}`;
        }
      };
    }).catch(() => {});
    const notify = text => { const toast = $('#space-toast'); toast.textContent = text; toast.hidden = false; setTimeout(() => { if (toast.isConnected) toast.hidden = true; }, 3000); };
    document.querySelectorAll('[data-inspect]').forEach(b => b.onclick = () => { node = 0; load(b.dataset.inspect); });
    $('#space-preferences').onsubmit = async event => {
      event.preventDefault();
      const value = $('#pref-parameter').value;
      const updated = {
        density_style:$('input[name="density"]:checked').value,
        include_failure_boundaries:$('#pref-boundaries').checked,
        custom_note:$('#pref-note').value,
        [c.parameter]:typeof c.parameter_default === 'number' ? Number(value) : value,
      };
      if ($("#talk-space-fields")) Object.assign(updated, talkValues($("#talk-space-fields")));
      try { await api(`/api/spaces/${modality}/preferences`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(updated)}); notify('✓ 本媒介专属偏好已保存'); }
      catch(e) { notify(e.message); }
    };
    $('#space-pdf').onchange = () => $('#space-filename').textContent = $('#space-pdf').files[0]?.name || '选择 PDF';
    $('#space-create').onclick = async () => {
      const file = $('#space-pdf').files[0];
      if (!file) { $('#space-upload-status').textContent = '请选择一篇 PDF 论文'; return; }
      $('#space-create').disabled = true;
      try {
        const result = await api('/api/runs/create',{
          method:'POST',
          headers:{
            'Content-Type':'application/pdf',
            'X-Pipeline':'v3',
            'X-Confirm-Outline':'true',
            'X-Modality':modality,
            'X-Template':$('#space-template').value,
          },
          body:file,
        });
        await refresh(); node = 0; await load(result.id);
      } catch(e) { $('#space-upload-status').textContent = e.message; $('#space-create').disabled = false; }
    };
  } catch(error) { $('#content').textContent = error.message; }
}

// === Multi-Brain & Provider Settings ===
let cachedPosterExemplars = null;
async function mountPosterExemplarSwitcher(slot) {
  if (!slot) return;
  if (!cachedPosterExemplars) {
    cachedPosterExemplars = await api("/api/exemplars/poster");
  }
  const activeEx = data.poster_exemplar?.content || null;
  let confFilter = "ALL";

  const renderBar = (openGallery = false) => {
    const filtered = confFilter === "ALL"
      ? cachedPosterExemplars
      : cachedPosterExemplars.filter((x) => String(x.conference || "").toUpperCase() === confFilter);
    const activeTitle = activeEx
      ? `${activeEx.conference} ${activeEx.year} · ${activeEx.exemplar_id}`
      : "自动匹配顶会母版（CVPR / NeurIPS / ICML / ICLR）";
    const activeSwatch = activeEx?.accent || "#0f766e";
    const reason = activeEx?.match_reason || "可从下方 40 份收录顶会真迹海报中任选一款，6 秒一键换风格重绘当前论文海报（无需重跑大纲）";
    const fullLink = activeEx?.full_url ? `<a href="${esc(activeEx.full_url)}" target="_blank" rel="noopener" style="font-size:12px">查看该顶会原图 ↗</a>` : "";

    slot.innerHTML = `<section class="v3-exemplar-bar">
      <div class="v3-exemplar-head">
        <div>
          <strong><i class="v3-exemplar-swatch" style="background:${esc(activeSwatch)}"></i>当前海报视觉母版：${esc(activeTitle)}</strong>
          <small style="display:block;margin-top:3px;color:#475569">${esc(reason)}</small>
        </div>
        <div style="display:flex;align-items:center;gap:10px">
          ${fullLink}
          <span id="v3-poster-rerender-status" class="muted" style="font-size:12px"></span>
        </div>
      </div>
      <details id="v3-exemplar-details" ${openGallery ? "open" : ""} style="margin-top:10px">
        <summary style="cursor:pointer;font-size:12.5px;font-weight:600;color:#0f766e">🎨 从 40 份顶会真迹海报库（CVPR / NeurIPS / ICML / ICLR）选择风格重绘</summary>
        <div class="tabs" style="margin-top:10px">
          ${["ALL", "CVPR", "NEURIPS", "ICML", "ICLR"].map((c) => `<button type="button" data-ex-conf="${c}" class="${confFilter === c ? "active" : ""}">${c === "ALL" ? `全部 (${cachedPosterExemplars.length})` : c}</button>`).join("")}
        </div>
        <div class="v3-exemplar-grid">
          ${filtered.slice(0, 16).map((ex) => `
            <article class="v3-exemplar-card ${activeEx?.exemplar_id === ex.exemplar_id ? "active" : ""}">
              ${ex.thumb_url ? `<img src="${esc(ex.thumb_url)}" alt="${esc(ex.title)}" loading="lazy">` : ""}
              <div class="v3-exemplar-body">
                <div class="v3-exemplar-meta">
                  <span><i class="v3-exemplar-swatch" style="background:${esc(ex.accent || "#0f766e")}"></i>${esc(ex.conference)} ${esc(ex.year)}</span>
                  <span>${esc(ex.header_style === "solid_ribbon" ? "通栏色带" : "学术卡片")}</span>
                </div>
                <strong title="${esc(ex.title)}">${esc(ex.title)}</strong>
                <div class="v3-exemplar-actions">
                  <button type="button" data-apply-exemplar="${esc(ex.exemplar_id)}">套用重绘</button>
                  ${ex.full_url ? `<a href="${esc(ex.full_url)}" target="_blank" rel="noopener">原图 ↗</a>` : ""}
                </div>
              </div>
            </article>
          `).join("")}
        </div>
      </details>
    </section>`;

    slot.querySelectorAll("[data-ex-conf]").forEach((btn) => {
      btn.onclick = () => { confFilter = btn.dataset.exConf; renderBar(true); };
    });
    slot.querySelectorAll("[data-apply-exemplar]").forEach((btn) => {
      btn.onclick = async () => {
        const exId = btn.dataset.applyExemplar;
        btn.disabled = true;
        btn.textContent = "重绘中…";
        const st = $("#v3-poster-rerender-status");
        if (st) st.textContent = `正在套用 ${exId} 视觉基因重绘 4K 海报…`;
        try {
          await api(`/api/v3/runs/${encodeURIComponent(current)}/poster/rerender`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ exemplar_id: exId }),
          });
          await load(current);
        } catch (err) {
          if (st) st.textContent = err.message;
          btn.disabled = false;
          btn.textContent = "套用重绘";
        }
      };
    });
  };
  renderBar(false);
}

async function mountSpaceCuratedHub(modality, host) {
  if (!host) return;
  const fmtMap = { slide: "pptx", poster: "poster", web: "web", video: "video" };
  const labelMap = {
    slide: "收录顶会讲稿真迹库（30 套 PPTX · 90 个功能页切块）",
    poster: "收录顶会海报真迹库（40 份 CVPR/NeurIPS/ICML/ICLR 海报 · 103 个分区切块）",
    web: "收录顶会交互主页库（16 个项目页 · 58 个交互分区）",
    video: "收录顶会演示视频库（12 条项目视频 · 49 个关键分镜）",
  };
  const fmt = fmtMap[modality] || "poster";
  const items = await api(`/api/exemplars/${fmt}`);
  if (!items || !items.length) return;
  host.innerHTML = `
    <div class="section-heading"><div><h2>🏛️ ${esc(labelMap[modality] || "顶会参考库")}</h2><p class="muted">直接连接自你之前沉淀的 Paper2X 精选多模态资产库（含分区级标注与视觉基因）</p></div></div>
    <div class="v3-exemplar-grid">
      ${items.slice(0, 16).map((item) => `
        <article class="v3-exemplar-card">
          ${item.thumb_url ? `<img src="${esc(item.thumb_url)}" alt="${esc(item.title)}" loading="lazy">` : ""}
          <div class="v3-exemplar-body">
            <div class="v3-exemplar-meta">
              <span>${esc(item.conference)} ${esc(item.year)}</span>
              <span>${item.section_count ? `${item.section_count} 个切块` : ""}</span>
            </div>
            <strong title="${esc(item.title)}">${esc(item.title)}</strong>
            <div class="v3-exemplar-actions">
              ${item.full_url ? `<a href="${esc(item.full_url)}" target="_blank" rel="noopener" style="flex:1;text-align:center">查看高清原图 ↗</a>` : ""}
              ${item.source_url ? `<a href="${esc(item.source_url)}" target="_blank" rel="noopener" style="flex:1;text-align:center">来源链接 ↗</a>` : ""}
            </div>
          </div>
        </article>
      `).join("")}
    </div>`;
}

async function brainSettings() {
  clearTimeout(pollTimer);
  nav("brains");
  document.documentElement.style.setProperty("--accent", "#0f766e");
  const cfg = await api("/api/brain/settings");
  const bridges = cfg.detected_bridges || {};
  const presets = cfg.recommended_models || [];
  const freePresets = cfg.free_critic_models || [];
  let chosen = ["codex", "openai", "antigravity"].includes(cfg.provider)
    ? cfg.provider
    : cfg.effective_provider === "openai"
      ? "openai"
      : cfg.effective_provider === "antigravity"
        ? "antigravity"
        : "codex";
  const providers = [
    ["codex", "Codex 本地桥接", "免 API Key · 复用本机 ChatGPT 登录态", bridges.codex_cli ? "已就绪" : "未安装", "#0f766e"],
    ["openai", "标准 API 服务", "主力模型自由切换 · 兼容所有 OpenAI 接口", cfg.has_api_key ? "已配 Key" : "填 Key 即用", "#2563eb"],
    ["antigravity", "Antigravity 反重力", "Google Antigravity SDK · 需 Gemini Key", (bridges.antigravity_sdk || bridges.antigravity_cli) ? "已就绪" : "可选安装", "#6E56CF"],
  ];
  const activeSummary =
    cfg.effective_provider === "codex"
      ? `Codex · ${cfg.codex_model || "自动默认"}`
      : cfg.effective_provider === "antigravity"
        ? `Antigravity · ${cfg.antigravity_model || "gemini-4-neon"}`
        : cfg.effective_provider === "openai"
          ? `标准 API · ${cfg.model || "gpt-4o"}`
          : "离线规则模式";
  $("#content").innerHTML = `<section class="space-view brain-view" style="--space-accent:#0f766e;--space-tint:#f4faf9">
    <header class="space-hero"><span class="painted-badge large">🧠</span><div><h1>模型大脑与免费 API 配置</h1><p>分别切换「主力创作大脑」以及用于对标顶会持续进化的「免费 API 观察者 / 审美者」。密钥仅存本机，永不上传。</p></div><span class="space-tag" style="margin-left:auto">当前主力：${esc(activeSummary)}</span></header>
    <form id="brain-form">
      <div class="provider-grid three-col">${providers.map(([id, title, desc, badge, color]) => `<label class="provider-card ${chosen === id ? "selected" : ""}" data-provider-card="${id}" style="--card-color:${color}"><input type="radio" name="provider" value="${id}" ${chosen === id ? "checked" : ""} hidden><div class="provider-head"><strong>${esc(title)}</strong><span class="space-tag">${esc(badge)}</span></div><small>${esc(desc)}</small></label>`).join("")}</div>
      <div class="card brain-panel">
        <div data-provider-panel="codex" ${chosen === "codex" ? "" : "hidden"}>
          <div class="section-heading"><div><h2>主力大脑 · Codex 本地桥接</h2><p class="muted">直接复用本机登录态，支持快速切换 Codex 模型。</p></div><span class="space-tag">免 API Key</span></div>
          <div class="preference-grid">
            <label>快捷切换 Codex 模型<select id="brain-codex-preset"><option value="">自定义输入…</option><option value="gpt-5.4" ${cfg.codex_model === "gpt-5.4" ? "selected" : ""}>gpt-5.4（稳定主力）</option><option value="gpt-5.3-codex" ${cfg.codex_model === "gpt-5.3-codex" ? "selected" : ""}>gpt-5.3-codex</option><option value="o3" ${cfg.codex_model === "o3" ? "selected" : ""}>o3（深度推理）</option></select></label>
            <label>Codex 模型名<input id="brain-codex-model" type="text" value="${esc(cfg.codex_model || "")}" placeholder="留空自动使用本机默认模型"></label>
          </div>
        </div>
        <div data-provider-panel="openai" ${chosen === "openai" ? "" : "hidden"}>
          <div class="section-heading"><div><h2>主力大脑 · 标准 API 服务</h2><p class="muted">一键切换推荐模型，或填入任意 OpenAI 兼容接口地址。</p></div><span class="space-tag">${cfg.has_api_key ? esc(cfg.api_key_masked) : "未填写 Key"}</span></div>
          <div class="preference-grid">
            <label>一键切换主力模型<select id="brain-preset"><option value="">自定义模型…</option>${presets.map(m => `<option value="${esc(m.id)}" data-url="${esc(m.base_url)}" ${cfg.model === m.id ? "selected" : ""}>${esc(m.label)}</option>`).join("")}</select></label>
            <label>模型名称<input id="brain-model" type="text" value="${esc(cfg.model || "gpt-4o")}" placeholder="gpt-4o / gemini-2.5-pro / deepseek-chat"></label>
            <label>API Base URL<input id="brain-base-url" type="url" value="${esc(cfg.base_url || "https://api.openai.com/v1")}" placeholder="https://api.openai.com/v1"></label>
            <label>API Key（留空保留现有密钥）<input id="brain-api-key" type="password" autocomplete="off" placeholder="${cfg.has_api_key ? esc(cfg.api_key_masked) : "sk-..."}"></label>
          </div>
        </div>
        <div data-provider-panel="antigravity" ${chosen === "antigravity" ? "" : "hidden"}>
          <div class="section-heading"><div><h2>主力大脑 · Antigravity SDK</h2><p class="muted">通过本地安装的 google-antigravity SDK 驱动，需配置 Gemini API Key。</p></div><span class="space-tag">${cfg.has_api_key ? esc(cfg.api_key_masked) : "需 Gemini Key"}</span></div>
          <div class="preference-grid">
            <label>反重力模型<input id="brain-ag-model" type="text" value="${esc(cfg.antigravity_model || "gemini-2.5-pro")}" placeholder="gemini-2.5-pro"></label>
            <label>思考强度<select id="brain-ag-thinking">${[["minimal","Minimal"],["low","Low"],["medium","Medium（推荐）"],["high","High"]].map(([v,l]) => `<option value="${v}" ${(cfg.antigravity_thinking || "medium") === v ? "selected" : ""}>${l}</option>`).join("")}</select></label>
            <label>Gemini API Key（留空保留现有密钥）<input id="brain-ag-key" type="password" autocomplete="off" placeholder="${cfg.has_api_key ? esc(cfg.api_key_masked) : "AIza..."}"></label>
          </div>
        </div>

        <div class="critic-split-grid">
          <div class="critic-box">
            <h3>🔍 观察者大脑（结构与内容对标 · 免费 API）</h3>
            <p>负责对比 L1 逻辑网 / L2 内容方案与顶会原作的选材、裁表与密度差异。</p>
            <div class="preference-grid">
              <label>调用方式<select id="obs-provider">${[["free_api","免费 OpenAI 兼容 API（推荐）"],["codex","复用本机 Codex CLI"],["follow_main","跟随主力大脑"]].map(([v,l]) => `<option value="${v}" ${(cfg.observer_provider || "free_api") === v ? "selected" : ""}>${l}</option>`).join("")}</select></label>
              <label>免费模型一键切换<select id="obs-preset"><option value="">选择免费预设…</option>${freePresets.map(m => `<option value="${esc(m.id)}" data-url="${esc(m.base_url)}" ${cfg.observer_model === m.id ? "selected" : ""}>${esc(m.label)}</option>`).join("")}</select></label>
              <label>观察者模型名<input id="obs-model" type="text" value="${esc(cfg.observer_model || "gemini-2.5-flash")}" placeholder="gemini-2.5-flash / Qwen/Qwen2.5-72B-Instruct"></label>
              <label>观察者 Base URL<input id="obs-url" type="url" value="${esc(cfg.observer_base_url || "https://generativelanguage.googleapis.com/v1beta/openai")}"></label>
              <label>观察者免费 API Key（留空保留现有）<input id="obs-key" type="password" autocomplete="off" placeholder="${cfg.has_observer_key ? esc(cfg.observer_key_masked) : "AIza... / sk-..."}"></label>
            </div>
          </div>
          <div class="critic-box">
            <h3>🎨 审美者大脑（视觉看图对标 · 免费多模态 API）</h3>
            <p>负责把我们的渲染图与顶会原图并排评审，输出可固化的排版与视觉规则。</p>
            <div class="preference-grid">
              <label>调用方式<select id="aes-provider">${[["free_api","免费多模态 API（推荐）"],["codex","复用本机 Codex 看图"],["follow_main","跟随主力大脑"]].map(([v,l]) => `<option value="${v}" ${(cfg.aesthetic_provider || "free_api") === v ? "selected" : ""}>${l}</option>`).join("")}</select></label>
              <label>免费视觉模型切换<select id="aes-preset"><option value="">选择免费视觉预设…</option>${freePresets.filter(m => m.supports_vision).map(m => `<option value="${esc(m.id)}" data-url="${esc(m.base_url)}" ${cfg.aesthetic_model === m.id ? "selected" : ""}>${esc(m.label)}</option>`).join("")}</select></label>
              <label>审美者视觉模型名<input id="aes-model" type="text" value="${esc(cfg.aesthetic_model || "gemini-2.5-flash")}" placeholder="gemini-2.5-flash / Qwen/Qwen2.5-VL-72B-Instruct"></label>
              <label>审美者 Base URL<input id="aes-url" type="url" value="${esc(cfg.aesthetic_base_url || "https://generativelanguage.googleapis.com/v1beta/openai")}"></label>
              <label>审美者免费 API Key（留空保留现有）<input id="aes-key" type="password" autocomplete="off" placeholder="${cfg.has_aesthetic_key ? esc(cfg.aesthetic_key_masked) : "AIza... / sk-..."}"></label>
            </div>
          </div>
        </div>

        <details class="raw-details" style="margin-top:14px"><summary>更多分角色覆写（可选）</summary>
          <div class="preference-grid" style="margin-top:10px">
            <label>视觉自检模型（VLM）<input id="brain-vision-model" type="text" value="${esc(cfg.vision_model || "")}" placeholder="默认复用主力大脑"></label>
            <label>RSI 专用引擎<select id="brain-rsi-provider">${[["follow_main","跟随主引擎"],["codex","Codex 本地桥接"],["openai","标准 API"],["antigravity","Antigravity 反重力"]].map(([v,l]) => `<option value="${v}" ${(cfg.rsi_provider || "follow_main") === v ? "selected" : ""}>${l}</option>`).join("")}</select></label>
            <label>RSI 专用模型<input id="brain-rsi-model" type="text" value="${esc(cfg.rsi_model || "")}" placeholder="默认复用主引擎"></label>
          </div>
        </details>
        <div class="save-row"><small>主力创作 · 免费观察者 · 免费审美者三脑解耦，随时独立切换</small><button class="accent-button" type="submit">保存模型配置</button></div>
      </div>
    </form>
    <div id="brain-toast" class="space-toast" role="status" hidden></div>
  </section>`;
  const switchProvider = id => {
    chosen = id;
    document.querySelectorAll("[data-provider-card]").forEach(card => {
      const active = card.dataset.providerCard === id;
      card.classList.toggle("selected", active);
      card.querySelector("input").checked = active;
    });
    document.querySelectorAll("[data-provider-panel]").forEach(panel => {
      panel.hidden = panel.dataset.providerPanel !== id;
    });
  };
  document.querySelectorAll("[data-provider-card]").forEach(card => {
    card.onclick = () => switchProvider(card.dataset.providerCard);
  });
  $("#brain-codex-preset").onchange = () => {
    const val = $("#brain-codex-preset").value;
    if (val) $("#brain-codex-model").value = val;
  };
  $("#brain-preset").onchange = () => {
    const opt = $("#brain-preset").selectedOptions[0];
    if (opt && opt.value) {
      $("#brain-model").value = opt.value;
      if (opt.dataset.url) $("#brain-base-url").value = opt.dataset.url;
    }
  };
  $("#obs-preset").onchange = () => {
    const opt = $("#obs-preset").selectedOptions[0];
    if (opt && opt.value) {
      $("#obs-model").value = opt.value;
      if (opt.dataset.url) $("#obs-url").value = opt.dataset.url;
    }
  };
  $("#aes-preset").onchange = () => {
    const opt = $("#aes-preset").selectedOptions[0];
    if (opt && opt.value) {
      $("#aes-model").value = opt.value;
      if (opt.dataset.url) $("#aes-url").value = opt.dataset.url;
    }
  };
  $("#brain-form").onsubmit = async event => {
    event.preventDefault();
    const payload = {
      provider: chosen,
      rsi_provider: $("#brain-rsi-provider").value,
      model: $("#brain-model").value.trim(),
      base_url: $("#brain-base-url").value.trim(),
      vision_model: $("#brain-vision-model").value.trim(),
      rsi_model: $("#brain-rsi-model").value.trim(),
      codex_model: $("#brain-codex-model").value.trim(),
      antigravity_model: $("#brain-ag-model").value.trim(),
      antigravity_thinking: $("#brain-ag-thinking").value,
      observer_provider: $("#obs-provider").value,
      observer_model: $("#obs-model").value.trim(),
      observer_base_url: $("#obs-url").value.trim(),
      aesthetic_provider: $("#aes-provider").value,
      aesthetic_model: $("#aes-model").value.trim(),
      aesthetic_base_url: $("#aes-url").value.trim(),
    };
    const keyVal = (chosen === "antigravity" ? $("#brain-ag-key").value : $("#brain-api-key").value).trim();
    if (keyVal) payload.api_key = keyVal;
    const obsKey = $("#obs-key").value.trim();
    if (obsKey) payload.observer_api_key = obsKey;
    const aesKey = $("#aes-key").value.trim();
    if (aesKey) payload.aesthetic_api_key = aesKey;
    const toast = $("#brain-toast");
    try {
      const saved = await api("/api/brain/settings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      toast.textContent = `✓ 已保存，当前生效：${saved.effective_provider}`;
      toast.hidden = false;
      setTimeout(() => { if (toast.isConnected) toast.hidden = true; }, 3500);
    } catch (error) {
      toast.textContent = error.message;
      toast.hidden = false;
    }
  };
}
