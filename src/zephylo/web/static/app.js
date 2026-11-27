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
  const snapshot = () => "./api/" + (path === "/api/runs" ? "runs" : path === "/api/rsi" ? "rsi" : "nodes/" + path.split("/")[3]) + ".json";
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
  document.querySelectorAll("[data-view]").forEach((button) => {
    return button.classList.toggle("active", button.dataset.view === view);
  });
}
// === Home and upload ===
function home() {
  clearTimeout(pollTimer);
  nav("home");
  $("#content").innerHTML =
    `<section class="home"><div class="eyebrow">ZEPHYLO · RESEARCH TO EXPRESSION</div><h1>上传论文，一键自由生长学术展示</h1><p>从一份真实研究，到四种清晰表达。每一步，都有迹可循。</p><div class="composer"><label for="pdf"><strong>＋ 添加一篇论文</strong><br><small id="filename">选择 PDF，开始构建你的学术展示</small></label><input id="pdf" type="file" accept="application/pdf" hidden><div class="composer-controls"><select id="sample" aria-label="示例论文"><option value="">试试一篇示例论文</option>${runs
      .map((evidenceRecord) => {
        return `<option value="${esc(evidenceRecord.id)}">${esc(evidenceRecord.title)}</option>`;
      })
      .join(
        "",
      )}</select><select id="palette" aria-label="色板"><option>自动学科色板</option><option>Bio-Teal</option><option>Swiss Crimson</option><option>Indigo</option></select><button class="submit" id="submit" aria-label="创建展示">↑</button></div></div><div class="pills">${[
      "四形态全套",
      "汇报 Slide",
      "学术海报",
      "论文主页",
      "解说短片",
    ]
      .map((text, index) => {
        return `<button data-mode="${index}" class="${index === 0 ? "active" : ""}">${text}</button>`;
      })
      .join(
        "",
      )}</div><div class="hint" id="message">本地优先 · 证据贯穿 · 四种形态共享一棵话语树</div></section>`;
  if (staticMode) { $("#message").textContent = staticNotice; $("#pdf").disabled = true; $('label[for="pdf"]').onclick = () => alert(staticNotice); }
  $("#pdf").onchange = () => {
    return ($("#filename").textContent =
      $("#pdf").files[0]?.name || "选择 PDF");
  };
  document.querySelectorAll("[data-mode]").forEach((button) => {
    return (button.onclick = () => {
      mode = button.textContent;
      document.querySelectorAll("[data-mode]").forEach((item) => {
        return item.classList.toggle("active", item === button);
      });
    });
  });
  $("#submit").onclick = async () => {
    if ($("#sample").value && !$("#pdf").files.length) {
      return load($("#sample").value);
    }
    if (staticMode) { $("#message").textContent = staticNotice; return; }
    const file = $("#pdf").files[0];
    if (!file) {
      $("#message").textContent = "请选择 PDF 或示例论文";
      return;
    }
    $("#submit").disabled = true;
    $("#message").textContent = "正在提取论文…";
    try {
      const result = await api("/api/runs/create", {
        method: "POST",
        headers: {
          "Content-Type": "application/pdf",
          "X-Palette": encodeURIComponent($("#palette").value),
          "X-Modality": encodeURIComponent(mode),
        },
        body: file,
      });
      await refresh();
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
  $("#history").innerHTML = runs
    .map((evidenceRecord) => {
      return `<button data-run="${esc(evidenceRecord.id)}"><span class="run-title">${esc(evidenceRecord.title)}</span><small>${evidenceRecord.complete ? "四形态" : "起始工作包"} · ${evidenceRecord.id.includes("vggt") ? "CVPR 2025" : "研究记录"}</small></button>`;
    })
    .join("");
  document.querySelectorAll("[data-run]").forEach((button) => {
    return (button.onclick = () => {
      node = 1;
      load(button.dataset.run);
    });
  });
}
async function load(id) {
  clearTimeout(pollTimer);
  try {
    data = await api(`/api/runs/${encodeURIComponent(id)}/nodes`);
    current = id;
    if (data.status && ["queued", "running"].includes(data.status.status)) {
      pollTimer = setTimeout(() => {
        if (current === id) {
          load(id);
        }
      }, 2000);
    }
    document.documentElement.style.setProperty("--accent", data.run.accent);
    workspace();
  } catch (error) {
    $("#content").textContent = error.message;
  }
}
// === Workspace navigation ===
function workspace() {
  nav("workspace");
  $("#content").innerHTML =
    `<section class="workspace"><div class="eyebrow">CONNECTED RESEARCH WORKSPACE</div><h1>${esc(data.run.title)}</h1>${data.status ? `<p role="status" class="muted">${esc(data.status.status)} · ${esc(data.status.stage)} ${esc(data.status.modality || "")} ${esc(data.status.error || "")}</p>` : ""}<small>同一份研究证据 · 六个透明节点 · ${data.records.length} 份原始记录</small><div class="pipeline">${titles
      .map((title, index) => {
        return `<button data-node="${index + 1}" class="${node === index + 1 ? "active" : ""}">${icon(index)}<strong>0${index + 1} · ${title}</strong><span class="step-description">${descriptions[index]}</span><span class="step-badge">${subtitles[index]}</span></button>`;
      })
      .join(
        "",
      )}</div><section class="panel"><div class="panel-head"><div><span class="eyebrow">NODE 0${node} / ${subtitles[node - 1]}</span><h2>0${node} · ${titles[node - 1]}</h2></div><small>真实内容 · 可追溯</small></div><div id="nodebody"></div></section><details><summary>全部内容与架构记录 · ${data.records.length} 个文件</summary>${records(data.records)}<h3>全部资产清单</h3>${data.files
      .map((file) => {
        return `<p><a href="${file.url}" target="_blank" rel="noopener">${esc(file.path)}</a> <small>${file.bytes.toLocaleString()} bytes</small></p>`;
      })
      .join("")}</details></section>`;
  document.querySelectorAll("[data-node]").forEach((button) => {
    return (button.onclick = () => {
      node = Number(button.dataset.node);
      workspace();
    });
  });
  renderNode();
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
  return `<details ${folded ? "" : "open"} class="${folded ? "folded" : ""}"><summary><span title="${evidenceRecord === "nucleus" ? "Nucleus" : "Satellite"}" class="tag ${evidenceRecord === "nucleus" ? "nucleus" : ""}">${evidenceRecord === "nucleus" ? "核心主干" : "配套证据"}</span>${esc(discourseNode.title || discourseNode.id || discourseNode.relation || "Root")} <small>${esc(relations[discourseNode.relation] || discourseNode.relation || "核心论点")} · ${folded ? "折叠细节" : "保留"}</small></summary>${discourseNode.text ? `<p>${esc(discourseNode.text)}</p>` : ""}${tree(children, depth + 1)}<details><summary>完整节点属性</summary><pre>${esc(fmt(discourseNode))}</pre></details></details>`;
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
// === Node panels ===
function renderNode() {
  const container = $("#nodebody");
  // === Node 1: Source extraction ===
  if (node === 1) {
    const source = data.source;
    container.innerHTML = `<div class="cards"><div class="card"><h3>SourcePack</h3><p>${esc(data.run.title)}</p><p>${source.words.toLocaleString()} words · ${source.pages || "页数未记录"} pages · ${source.figures.length} extracted figures</p></div><div class="card"><h3>量化表格</h3>${records(source.tables)}</div></div><h3>源图画廊</h3><div class="gallery">${source.figures
      .map((file) => {
        return `<a href="${file.url}" target="_blank" rel="noopener"><img src="${file.url}" alt="${esc(file.name)}" loading="lazy"><small>${esc(file.name)} · ${file.width} × ${file.height} · ${file.ratio}:1</small><small>${esc(file.caption)}</small></a>`;
      })
      .join(
        "",
      )}</div><h3>paper_full.md</h3><div class="card"><pre>${esc(source.paper?.content || "尚未提取")}</pre></div>`;
  }
  // === Node 2: Global commitments ===
  if (node === 2) {
    const text = data.commitments?.content || "# Pending\n尚未建立全局契约";
    container.innerHTML = `<p class="muted">贯穿四种形态的事实边界与叙事约定</p><div class="cards">${String(
      text,
    )
      .split(/^#{1,3} /m)
      .filter(Boolean)
      .map((sectionText) => {
        const [heading, ...rest] = sectionText.split("\n");
        return `<article class="card ${/avoid/i.test(heading) ? "avoid" : /include/i.test(heading) ? "include" : ""}"><h3>${esc(heading)}</h3><p>${esc(rest.join("\n"))}</p></article>`;
      })
      .join("")}</div>${record(data.commitments)}`;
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
    container.innerHTML = `<div class="design-colors"><h3>色彩方案</h3><p class="muted">源文件色板 · 未指定的角色使用 Studio 展示默认值</p><div class="color-grid">${colors.map(([label, color]) => `<div class="color-chip"><i style="background:${/^#[0-9a-f]{3,8}$/i.test(color) ? color : "#FFFFFF"}"></i><strong>${label}</strong><small>${esc(color)}</small></div>`).join("")}</div></div><div class="cards"><article class="card"><h3>版面与留白比例尺</h3><p class="muted">建议比例 · 非成品实测覆盖率</p><div class="proportion" aria-label="核心内容 62%，呼吸留白 26%，标题与出处 12%"><span style="flex:62"></span><span style="flex:26"></span><span style="flex:12"></span></div><div class="proportion-labels"><span>核心内容 <b>62%</b></span><span>呼吸留白 <b>26%</b></span><span>标题与出处 <b>12%</b></span></div></article><article class="card"><h3>排版铁律清单</h3><ul class="rules"><li>去多余边框卡片，让结论自然呼吸</li><li>密集数据表用原生 HTML 三线表</li><li>消融趋势用零基线矢量图</li><li>统一字体与对齐网格，保留证据出处</li></ul><small>Studio 展示规范 · 成品参数以源文件为准</small></article></div><details><summary>查看底层配置 JSON · design_program.json</summary>${records(data.design)}</details>`;
  }
  // === Node 5: Spatial audit ===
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
  container.innerHTML = `<p><a href="${url}" target="_blank" rel="noopener">在新窗口打开 ↗</a>　<a href="${url}" download>下载 ↓</a></p>`;
  if (tab === "slides") {
    container.innerHTML += `<div class="tabs"><button id="prev" aria-label="上一页">←</button><span>${slide + 1} / ${deliverables.slides.length}</span><button id="next" aria-label="下一页">→</button></div><iframe class="viewer" title="Slide preview" sandbox="allow-scripts allow-same-origin" src="${url}"></iframe>`;
    const frame = container.querySelector("iframe");
    frame.onload = () => {
      const doc = frame.contentDocument;
      if (!doc) {
        return;
      }
      const width = Math.max(
        doc.body.scrollWidth,
        doc.documentElement.scrollWidth,
      );
      const height = doc.body.scrollHeight;
      doc.documentElement.style.zoom = Math.min(1, frame.clientWidth / width);
      frame.style.height =
        Math.ceil(height * Math.min(1, frame.clientWidth / width)) + 2 + "px";
    };
    $("#prev").onclick = () => {
      slide =
        (slide + deliverables.slides.length - 1) % deliverables.slides.length;
      deliverable();
    };
    $("#next").onclick = () => {
      slide = (slide + 1) % deliverables.slides.length;
      deliverable();
    };
  } else if (tab === "poster") {
    container.innerHTML +=
      '<label>缩放 <input id="zoom" type="range" min="20" max="150" value="25" aria-label="海报缩放"></label>' +
      `<div class="poster-scroll"><img id="poster" src="${url}" alt="4K academic poster" style="width:100%"></div>`;
    $("#zoom").oninput = () => {
      return ($("#poster").style.width = $("#zoom").value * 4 + "%");
    };
  } else if (tab === "web") {
    container.innerHTML += `<iframe class="viewer" title="Paper website" sandbox="allow-scripts allow-same-origin" src="${url}"></iframe>`;
  } else {
    container.innerHTML += `<video class="viewer" controls preload="metadata" src="${url}"></video><h3>字幕 · SRT</h3><a href="${deliverables.subtitles}" download>下载字幕 ↓</a><pre id="subtitles">加载字幕…</pre>`;
  }
  if (tab === "video" && deliverables.subtitles) {
    fetch(deliverables.subtitles)
      .then((response) => {
        return response.text();
      })
      .then((title) => {
        if ($("#subtitles")) {
          $("#subtitles").textContent = title;
        }
      })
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
    return `<article class="card policy-card"><div class="policy-heading"><h3>${esc(archetypes[policy.archetype] || policy.archetype)}</h3><span class="chip">${esc({evaluated:"已实测", baseline:"初始基线", candidate:"待评估", accepted:"已晋升", measured:"已实测"}[policy.evaluation_status] || policy.evaluation_status)}</span></div><small>${esc(policy.policy_id)}</small><div class="abilities">${scores(policy.scores)}</div><h4>已学到的内容提炼规律 <small>Layer 1</small></h4>${chips(layer1)}<h4>已学到的视觉排版先验 <small>Layer 2</small></h4>${chips(layer2.length ? layer2 : ["尚无可视化先验，详见配置"])}${jsonDetails("查看底层策略参数 JSON", policy)}</article>`;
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
  .then(home)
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
