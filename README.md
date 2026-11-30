# Zephylo

> **一份论文逻辑网，生长多媒介精准表达**  
> A structured, evidence-grounded multimodal framework for turning one academic paper into conference slides, 4K A0 top-venue posters, progressive interactive project pages, and narrated talk videos — with closed-loop top-venue benchmark evolution.

---

## 核心架构：三层内容引擎 + 四个自治媒介空间

一篇论文只构建一次与媒介无关的科学事实底座（`PaperLogicGraph`），再由内容规划器按 **PPT / 海报 / 网页 / 视频** 各自的认知与阅读规律独立编排，并经真实浏览器几何度量与顶会对标进化闭环持续打磨。

```text
共享底座：L0 论文提取与附录隔离 (Docling) → L1 论文逻辑大网 (PaperLogicGraph · 唯一事实源)
                                          │
          ┌───────────────────────────────┼───────────────────────────────┐
          ▼                               ▼                               ▼
     Slide 空间                      Poster 空间                     Web / Video 空间
  ├─ SlidePlan 规划器             ├─ PosterPlan 规划器            ├─ WebPlan / VideoPlan
  ├─ 16:9 渲染与像素自检          ├─ 4K A0 顶会母版 0-LLM 秒切     ├─ 渐进式网页 / 旁白视频
  ├─ 进化规则自动注入             ├─ 进化规则自动注入             ├─ 进化规则自动注入
  └─ 对标 pptx_corpus 进化        └─ 对标 poster_corpus 进化       └─ 对标 web / video 进化
```

| 层级 | 核心职责 | 代码入口 |
| --- | --- | --- |
| **L0 · 原文提取与净化** | Docling PDF 解析、真实 `Figure` / `Table` 图注对齐、物理隔离附录重影图 | `src/zephylo/pipeline/v3/extract.py`, `docling_worker.py` |
| **L1 · 论文逻辑大网** | 抽取与媒介无关的科学主张、有向因果边、同控实验条件与绑定展品（每篇论文仅建一次） | `src/zephylo/contracts/logic_v4.py`, `pipeline/v3/planner.py` |
| **L2 · 多媒介内容规划** | 按媒介生成 `SlidePlan` / `PosterPlan` / `WebPlan` / `VideoPlan`；确定性零幻觉裁表；自动注入本空间进化规则 | `src/zephylo/pipeline/v3/planner.py`, `spaces/engines/` |
| **L3 · 独立排版与自检** | 原生 HTML/CSS/SVG 渲染 + 无头 Chromium 几何度量（零重叠/零溢出/WCAG 对比度）+ 40 套顶会海报母版 0-LLM 秒切 | `src/zephylo/pipeline/v3/render.py`, `renderers/poster_html.py`, `spatial/` |
| **L4 · 顶会对标进化** | 四个空间各自独立的 **观察者（文本免费 API）+ 审美者（视觉对比）+ 守门员规则库**，仅在分数提升且零穿帮时晋级规则 | `src/zephylo/evolution/`, `data/evolution/` |

---

## 顶会对标进化实证（Poster 空间 Round 0 → Round 5）

以 *Latent Diffusion Models* 论文对标 CVPR 顶会海报为例，经 5 轮「观察者 + 审美者」闭环迭代（全程 `0` 重叠 / `0` 溢出），视觉审美分实现单调递增，综合分较基线最高提升 **`+1.550`**：

| 轮次 | 核心进化动作 | 观察者（内容） | 审美者（视觉） | 综合分 | 守门员结论 |
| --- | --- | ---: | ---: | ---: | --- |
| **Round 0** | 初始基线输出 | 6.00 | 6.20 | **6.100** | Baseline |
| **Round 1** | 沉淀 L2 规则：痛点→方法→指标总论点 + 主视觉精简 ≤2 条 | 6.75 | 6.30 | **6.525** (`+0.425`) | ✅ 晋级 2 条规则 |
| **Round 2** | 放开侧栏原图高度上限 + 自动配对第 2 张实证表（Table 2） | 7.40 | 6.40 | **6.900** (`+0.375`) | ✅ 晋级 `R-POSTER-DENSITY-003` |
| **Round 3** | 剥离 Docling 冗余表头（`Method / FID ↓ / IS ↑ / Params`）+ 平衡中栏图占比 | 7.60 | 6.90 | **7.250** (`+0.350`) | ✅ 晋级 `R-POSTER-CLARITY-004` |
| **Round 4** | 轻量白底 KPI 卡 + 去双层图框放大原图 + 规范 Unicode 数学符号 | **8.40** | 6.90 | **7.650** (`+0.400`) | ✅ 晋级 `R-POSTER-TYPO-005` |
| **Round 5** | 左栏自动配对第 5 张重建图（5 图 + 2 表三栏零空洞） | 7.75 | **7.10** | **7.425** | ⚖️ 视觉创新高，综合分波动触发守门员保守拦截 |

完整过程日志与各轮结构化评测见 [`data/evolution/poster/evolution_log.md`](data/evolution/poster/evolution_log.md) 与 [`data/evolution/poster/rules.json`](data/evolution/poster/rules.json)。

---

## Zephylo Studio 可视化工作台

本地启动后提供清爽四步工作台与四个单媒介专属空间：
1. **01 · 论文提取与净化**：查看正文高清原图、结构化 HTML 数据表（可点开原表截图核对）与已隔离的附录图表。
2. **02 · 论文逻辑大网**：交互式浅色逻辑关系图谱 + 双栏科学主张与同控前提卡片。
3. **03 · 多媒介内容方案**：分别审阅海报 / PPT / 网页三套方案，附原图缩略图与一键快捷微调重编。
4. **04 · 顶会排版与自检**：成品预览 + 置顶单页/单媒介微调向导 + 40 套顶会海报母版 0-LLM 换肤。
5. **模型大脑与免费 API**：支持在网页内直接切换主力模型（标准 OpenAI 兼容 API / 本机 Codex CLI / Antigravity）及进化评审模型，内置「⚡ 测试连通性」实时校验。

---

## 快速本地启动 / Quick Start

要求 **Python 3.12+** 与 Playwright Chromium：

```bash
git clone https://github.com/Zephyr-phlo/zephylo.git
cd zephylo
./start.sh
```

或手动启动 Studio 服务：

```bash
PYTHONPATH=src .venv/bin/python -m zephylo.cli serve --host 127.0.0.1 --port 8793
```

打开浏览器访问 **http://127.0.0.1:8793**，在左侧 **「模型大脑与免费 API」** 中填入你的 OpenAI 兼容接口（或直接选择本机 Codex CLI 免 Key 运行）即可开始使用。

### 运行核心测试

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_v3_pipeline.py tests/test_evolution_framework.py -v
```

---

## 隐私与安全 / Privacy Notice

- 所有上传论文 PDF、解析缓存（`data/v3_cache/`）、生成产物（`runs/`）以及本机模型密钥（`.env`、`data/brain_settings.json`）均被 `.gitignore` 严格忽略，**仅保存于本地，绝不上传仓库**。
- 配置外部模型 API 时，请确认所用接口提供商的数据隐私与论文授权条款；切勿将私人论文或 API Key 提交到公开仓库。
