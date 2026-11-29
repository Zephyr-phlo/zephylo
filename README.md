# Zephylo

A structured, evidence-grounded multimodal framework for turning one academic paper into conference slides, A0 top-venue posters, progressive interactive project pages, and narrated talk videos.

## 三层内容架构 + 四个自治空间 / Three-Layer Architecture & Four Autonomous Spaces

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

| Layer | Responsibility | Implementation |
| --- | --- | --- |
| **L0 · Extract & Purify** | Docling PDF parsing, real `Figure`/`Table` caption alignment, physical appendix isolation | `pipeline/v3/extract.py`, `pipeline/v3/docling_worker.py` |
| **L1 · PaperLogicGraph** | Medium-agnostic scientific claims, typed causal edges, controlled conditions, and bound exhibits (built once per paper) | `contracts/logic_v4.py`, `pipeline/v3/planner.py` |
| **L2 · ContentPlanner** | Medium-aware planning (`SlidePlan` / `PosterPlan` / `WebPlan` / `VideoPlan`) with deterministic zero-hallucination table slicing & evolved rule auto-injection | `pipeline/v3/planner.py`, `spaces/engines/` |
| **L3 · Realization & Spatial Gate** | Native HTML/CSS/SVG rendering + Chromium geometry checks (zero overlap, zero overflow, WCAG contrast) + 40-exemplar top-venue poster style switcher | `pipeline/v3/render.py`, `renderers/poster_html.py`, `spatial/` |
| **L4 · Top-Venue Evolution** | Per-space Observer (text free API) + Aesthetic Critic (vision free API / Codex) benchmarking against curated top-venue corpora with regression-gated rule memory | `evolution/`, `spaces/engines/` |

The 2000×1415 poster is a **design canvas**; the PDF pipeline additionally exports physical A0 landscape PDF. Rendering does not establish scientific correctness: source evidence and explicit uncertainty remain part of the narrative contract.

## 在线演示 / Online Demo

GitHub Pages 发布后，在仓库 About 中设置演示链接：`https://<owner>.github.io/<repository>/`。
Demo runs entirely in your browser: six evidence nodes, four deliverables, and a read-only RSI dashboard. Upload and evolution require local execution.

在 GitHub **Settings → Pages → Deploy from a branch → main /docs** 启用即可。此仓库不包含远端账户配置，发布需仓库所有者完成。

## 一键本地启动 / 1-Click Local Run

先安装 Python **3.12+**，克隆仓库后运行：

```sh
git clone <your-repository-url>
cd zephylo
./start.sh
```

Windows: double-click `start.bat` or run it in a terminal. The launcher creates `.venv`, installs dependencies and Chromium, then opens the service at **http://127.0.0.1:8792** (open this URL in your browser).

局域网分享：`./start.sh --host 0.0.0.0`（Windows：`start.bat --host 0.0.0.0`），同学使用你的局域网 IP 访问 8792 端口。仅在可信网络开启；服务没有账户认证。

可选模型配置：复制 `.env.example` 为 `.env` 后填写自己的配置；模型客户端读取 `.env`，进程环境变量优先。默认流程可使用本地确定性生成；完整旁白视频目前需要 macOS `say`；Windows/Linux 可运行 Studio、生成 Slide/海报/网页并播放预置视频。

```sh
PYTHONPATH=src .venv/bin/python -m unittest discover -s tests -v
.venv/bin/python scripts/export_gh_pages.py
.venv/bin/python -m http.server 8080 --directory docs
```

## 隐私 / Privacy Notice

上传 PDF 和生成文件保存在本地 `runs/`；上传测试目录、环境文件和密钥不纳入 Git。静态演示仅包含公开论文的预生成样例，不接受上传，也不调用模型。配置远端模型时，请先确认提供方的数据政策与论文授权。发布前应重新执行隐私审计；不要提交私人论文、个人信息或 API 密钥。

PDF uploads and generated artifacts stay on the local server. The static demo uses only prebuilt public-paper assets. Remote model providers receive data only through configured model calls; review their terms before processing private research. Never commit secrets or private PDFs.

## Contracts and CLI

Input is explicit JSON, illustrated by `examples/imaging_study.json` (synthetic evidence, not a clinical finding). `SourcePack` stores stable source IDs, locators, and excerpts. Every discourse node references known source IDs; the root must be a nucleus. Duplicate IDs, unknown evidence, extra fields, invalid types, and contradictory commitments are rejected.

`must_include` contains **node IDs**. `must_avoid` contains **case-insensitive forbidden literal phrases or node IDs** in selected narrative content and mandatory title/source attribution. Required node ancestors are retained. Impossible required-content budgets raise an error rather than silently deleting commitments. Word costs include titles and body text and use whitespace tokens; they are not a multilingual token estimator. Browser geometry is the final spatial check.

```text
zephylo plan SOURCE --mode {slide,poster,web,video} [--budget N] [--traces DIR] -o PLAN.json
zephylo build SOURCE --mode {slide,poster,web,video} [--budget N] [--traces DIR] -o OUTPUT
zephylo spatial --mode {slide,poster,web} HTML
zephylo rsi-summary TRACE_DIRECTORY
```

`plan` writes both the narrative plan and design program. `build` consumes the source IR, writes HTML, then runs the spatial gate; a failed artifact remains available for diagnosis. Web starts in Executive Read with nucleus blocks in flow and satellites in `<details>` drawers. The accessible toggle opens all drawers for Reviewer Audit and closes them on returning.

CLI exit codes: **0** success; **1** spatial blockers; **2** input/runtime failure. JSON spatial output includes each violation, viewport/state, measured balance/gap, and blocker count. The aliases `zephylo` and `zylo` share the same entry point.

## Spatial rules and repair

The slide checker covers seven classes: canvas mismatch, overflow, peer overlap, clipping, undersized text, low text contrast, and missing image assets. Text checks use live DOM Range geometry; intentional ancestor/descendant containment is excluded from peer overlap. SVG internals are treated as atomic graphics. Minimum text size is 12 CSS px; minimum measured text contrast is 3:1. These are deterministic engineering checks, not a full accessibility or visual-quality certification.

Poster adds exactly three columns, actual child-block bottom delta ≤40 px, and footer gap ≥16 px. Both generated `[data-column]` and external `.col`/`.column` markup are supported. Web checks 1440×1000 and 390×844 in closed/open drawer states (four observations); vertical scrolling is allowed, horizontal overflow is blocked. External HTTP(S) resources are blocked during inspection, enforcing offline assets.

```python
from zephylo.spatial.repair_loop import AtomicEdit, RepairController

controller = RepairController("outputs/slide.html", "slide")
step = controller.step(AtomicEdit(
    old="left:1250px", new="left:20px", description="Move block inside canvas"
))
assert step.delta_viol <= 0 if step.accepted else step.rolled_back
assert controller.submission_gate()  # fresh observation, zero blockers
```

An atomic edit replaces exactly one unique fragment. Each step performs one post-edit spatial observation (four viewport/state observations for web). Positive blocker delta restores the exact original bytes; observer exceptions also restore them. Equal delta is allowed by the requested monotonic policy. Submission requires zero blockers and a nonpositive delta against the retained report. A zero-delta edit is not proof of visual improvement.

## RSI feedback

`TraceStore.append(EpisodeTrace(...))` writes one immutable JSON file per episode using atomic publication. Episode IDs are path-safe; duplicate episodes cannot overwrite history. Use evidence strings to justify any `failure_stage`. Attribution prioritizes extraction errors, then omitted commitments/low quiz scores, then residual spatial failures. These are stage-local critiques inspired by TextGrad, **not learned gradients or proven causal attribution**.

`ParetoArchive` maximizes quiz score and fidelity while minimizing blockers and cost; different modes do not dominate one another. `rsi-summary` rebuilds the frontier and reports per-stage and per-relation failure frequencies across paper IDs. Pass `--traces DIR` to planning/building to penalize repeatedly failing discourse relations and lower render density priors. The caller supplies scientific quiz/fidelity evidence: Zephylo does not invent these scores.

## Verification

Spatial tests use real headless Chromium with no skipped browser checks. Video orchestration mocks speech/encoding and screenshot capture, while its frame geometry is still inspected in real Chromium. It tests clean/broken geometry, column balance, progressive disclosure, accepted repair and byte-exact rollback, strict contracts, commitments, offline SVG output, immutable traces, and Pareto tradeoffs. Machine-readable smoke output and the complete test log are retained under `verification/`.

Geometry passing is separate from scientific, editorial, and visual review. Video orchestration is covered by tests; full narrated encoding requires macOS `say` and FFmpeg (PATH or imageio-ffmpeg).

## Zephylo Studio

```sh
PYTHONPATH=src .venv/bin/python -m zephylo.cli serve --host 127.0.0.1 --port 8792
# or, after installation:
zephylo serve --port 8792
```

Open http://127.0.0.1:8792. The Studio automatically discovers `runs/*` and
registers the adjacent VGGT ReDeck and ArcDeck evidence directories without
copying or modifying them. Six inspector nodes expose the source, commitments,
RST, design, spatial/repair evidence, and four deliverables. The complete asset
manifest includes direct links and byte sizes. Historical audits are identified
as historical; pruning highlighting is an explicitly labeled depth/role simulator.

The HTTP server uses only Python's standard library. PDF uploads (raw PDF body,
40 MB maximum) use optional PyMuPDF, already available in this workspace. They
create a verbatim source preview through Zephylo's strict NarrativeIR parser,
pruner, design planner and web renderer. Scientific synthesis, reviewed
commitments, finished slide/poster/video generation, and new spatial validation
are subsequent work, not claimed as completed by an upload. Missing PyMuPDF
returns an actionable 503, and scanned PDFs needing OCR return 422.

API: `GET /api/runs`, `GET /api/runs/{id}/nodes`, `GET /api/rsi`,
`POST /api/runs/create`. Registered asset roots are served through `/files/` with
path containment and HTTP byte-range support. Bind to localhost: the Studio has
no authentication and exposes registered research evidence to its users.

Acceptance screenshots: `verification/studio_previews/`. Run all checks with
`PYTHONPATH=src .venv/bin/python -m unittest discover -s tests -v`.

## v1.0 PDF pipeline and live RSI

```sh
PYTHONPATH=src .venv/bin/python -m zephylo.cli run paper.pdf --out runs/my_paper --offline
PYTHONPATH=src .venv/bin/python -m zephylo.cli run paper.pdf --out runs/my_paper --mode poster --palette bio-teal
PYTHONPATH=src .venv/bin/python -m zephylo.cli rsi-evolve --store data/rsi
PYTHONPATH=src .venv/bin/python -m zephylo.cli serve
```

The pipeline exports slide HTML, poster HTML / 4000×2830 PNG / physical A0 landscape PDF, responsive interactive web HTML with source figures, and narrated MP4 / aligned SRT. `status.json` distinguishes `queued`, `running`, `complete`, `needs_repair`, and `failed`; only a zero-blocker run is marked complete. A failed optional video does not invalidate persisted preceding modality episodes. The Studio accepts a raw PDF body at `POST /api/runs/create`, returns a run ID immediately after source preview extraction, and runs the requested modalities in the background. The workspace polls its node endpoint while work is pending.

Configure `OPENAI_BASE_URL`, `OPENAI_API_KEY`, and `ZEPHYLO_MODEL` in the environment or a local `.env`. Secrets are never written into artifacts. With no key or `--offline`, extraction uses deterministic verbatim source snippets. Network, JSON-schema, or grounding failures also fall back, with the reason category recorded in commitments. No OCR is performed: scanned PDFs without extractable text are rejected. Visual title/authors and caption-local vector-plot crops are heuristics and require source review.

RSI stores immutable episodes in `data/rsi/traces/`, policies in `pareto_archive.json`, exact before/after mutations in `evolution_history.json`, and candidate replay artifacts / Chromium geometry under `evaluations/`. It ingests registered historical VGGT and Steering PLMs evidence and new local runs. Each evolution round uses stage critiques to mutate RST weights, word budgets, anti-hallucination directives, and design priors. Comparable policy replays use the same source IRs and four objectives; unevaluated specialist proposals remain inactive. Active policies feed subsequent extraction prompts, pruning, palette selection, column ratios, and saved DesignPrograms. `POST /api/rsi/evolve` and `GET /api/rsi` power the live Studio dashboard.

Scientific rigor and quiz retention are **deterministic lexical proxies**, not semantic entailment or human scientific review. The implementation uses GEPA-style proposal/selection and TextGrad-style textual critiques; it does not claim integration with the external GEPA or TextGrad Python packages. Source-IR replay is a training measurement, not held-out evidence of generalization. Historical episodes without known policy IDs cannot establish the causal benefit of a mutation. Video narration currently requires macOS `say`; FFmpeg resolves from PATH or `imageio_ffmpeg`, with WAV-based duration measurement when `ffprobe` is absent. The HTTP Studio is a local workstation service, without multi-user authentication.

Verification: `PYTHONPATH=src .venv/bin/python -m unittest discover -s tests -v`. See `verification/release_tests.json`, `verification/pages_browser.json`, and `verification/public_audit.json`. Only `runs/icml2025_steering_plm/` is bundled; temporary upload and pipeline verification runs are excluded.

## v1.1 · Local modality spaces

Studio now has dedicated Slide, Poster, Web and Video spaces, each with its own
curated templates, local showcase, preference memory, evolution archive and history.
The frontend uses a white Apple-inspired canvas with cobalt, vermilion, emerald and
iris accents. The existing six-node workspace and global RSI routes remain available.

- `GET /api/spaces`: registry and measured summary statistics.
- `GET /api/spaces/<modality>`: templates, local showcases, scoped RSI and preferences.

## v1.2 · Multi-Brain Agentic Architecture & Offline RSI Pre-Evolution

Zephylo v1.2 upgrades the pipeline from single-call extraction to **five specialized LLM/VLM brains** with pluggable providers and a two-stage RSI workflow:

1. **Four Pluggable Brain Providers** (configurable in Studio → **模型大脑** or `.env`):
   - **Standard OpenAI-Compatible API** (`openai`): GPT-4o / Gemini / DeepSeek / Qwen / Ollama (recommended for open-source users; secrets stay in gitignored `data/brain_settings.json`).
   - **Codex Local Bridge** (`codex`): invokes ephemeral read-only `codex exec` reusing local ChatGPT sign-in with native `-i` screenshot vision support and zero API key required.
   - **Google Antigravity SDK** (`antigravity`): supports `google-antigravity` Python SDK (`ModelTarget` + `ThinkingLevel`) or `agy` CLI.
   - **Offline Deterministic Fallback** (`offline`): zero-network rule engine + real Chromium spatial checks.
2. **Five Specialized Brains**: `01 Narrative Architect` · `02 Aesthetic Art Director` · `03 Vision-Spatial Repair Critic (VLM)` · `04 Closed-Book PaperQuiz Judge` · `05 Reflective GEPA-RSI Evolver`.
3. **Two-Stage RSI Workflow (Offline Pre-Evolution + Online Personalization)**:
   - Run offline Train/Val batch pre-evolution with the 5th-dimension Reference-Guided VLM Aesthetic Judge (`aesthetic_score`) before shipping policies:
     ```sh
     PYTHONPATH=src .venv/bin/python -m zephylo.cli pre-evolve --modality poster --generations 2
     PYTHONPATH=src .venv/bin/python scripts/pre_evolve_all.py --modalities poster slide
     ```
   - Users then continue personalizing each isolated space (`Slide / Poster / Web / Video`) via preferences and explicit space feedback (`POST /api/spaces/<modality>/feedback`).

## v2.0 · Full ArcDeck × ReDeck Native Structural Integration

Zephylo v2.0 closes all 8 structural gaps from ArcDeck (13-agent discourse & SlideGen) and ReDeck (Pattern Library & unified repair):

1. **Structured Academic PDF Extraction** (`narrative/pdf_extractor.py`): Small-Caps title recovery, section segmentation (`sections.json`), bordered + booktabs three-line table extraction (`tables.json`), and 3× auto-trimmed figures with geometry orientation (`wide` / `square` / `tall`).
2. **Semantic Asset Matching & Visual Gap Detection** (`narrative/figure_matcher.py`): binds figures/tables per section and assigns programmatic visual elements so no slide is bare text.
3. **Section-Level RST + Narrative Refinement Loop** (`narrative/section_rst.py`, `narrative/deck_refiner.py`): builds 8–12 slide arcs with per-slide Speaker Notes through a bounded Critic → Reviser → Judge loop.
4. **14 Preset Slide Templates × 18 Programmatic Visual Primitives × ReDeck Dialects** (`library/slide_templates.py`, `library/visual_primitives.py`): `T1–T12 + T14 + T19`, automatic `T1→T14` pairing, CARP+ 7-principle critic, zero-baseline SVG bar charts, and academic three-line tables.
5. **Interactive Multi-Slide Deck + Native Editable `.pptx` Export** (`renderers/deck_html.py`, `renderers/pptx_exporter.py`): exports `slides/index.html` plus a 16:9 widescreen `slides/presentation.pptx` with editable textboxes, native PowerPoint tables, aspect-preserving figures, visual cards, and native Speaker Notes.
6. **4-Probe Evaluator & `Issue Identity` Unified Repair** (`contracts/issues.py`, `evaluation/probes.py`, `spatial/unified_repair.py`): tracks deterministic `issue_id` resolution across spatial, visual, content, and coherence probes with a bounded 6-step transactional rollback controller.
- `POST /api/spaces/<modality>/preferences`: validated partial JSON preference update.
- `POST /api/spaces/<modality>/rsi/evolve`: one isolated, evidence-guided proposal round.

Space files live under `data/spaces/<modality>/`. Add a `ModalitySpaceConfig` entry
in `src/zephylo/spaces/manager.py` to register another space without adding HTTP routes
or frontend navigation code. Actual generation of a new format also requires its
renderer and narrative contract to support that format.

New Studio uploads snapshot preferences and scoped policies in `space_context.json`.
These enter narrative instructions, word budgets, design priors, palette selection,
and recorded episode policy attribution. Page counts, aspect and duration remain
creative targets subject to the renderer and available source evidence. Web reader
mode and mobile breakpoint are applied by the HTML renderer. Templates are reusable
design priors rather than promises of pixel-identical reconstruction.

Evolution reads only validated traces for the requested modality, alongside its
recorded spatial evidence and saved preferences. Historical scores are labelled as
observations, and new proposals remain candidates until attributed runtime episodes
supply measured scores. Pareto comparison uses all four objectives and only matching
paper datasets. Missing evidence is displayed as unmeasured, never as zero blockers.

Verification: `PYTHONPATH=src .venv/bin/python -m unittest discover -s tests -v`.
The v1.1 browser acceptance test checks Home and Poster at 1440px and 390px and saves
screenshots under `verification/studio_previews/`. This upgrade is local only.
