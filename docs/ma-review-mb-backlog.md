# M-A 复核与 M-B 待办

用户确认 M-A 验收通过。基准为 `benchmarks/reports/20261128_1526/`，20/20 篇从零完成，provenance 干净，brain_calls 完整。历史评分器校准分差为 0.3747（约 0.375）。90% 的失败率是有效信号，保留 A8 放行条件和评分器阈值。

E3 先完成三篇三方冒烟，重复评审的最大分差须 ≤5。通过后暂停 E3，待下面四项完成再跑 dev 20 全量。现有报告与联系表用于复现问题。

| 路线图 | 抽查发现 | 后续验证 |
|---|---|---|
| X3 | ViT 封面标题抽成 “AIW 16 16 W:TIRS” | 用 PDF 元数据 title、arXiv 标题及首页最大字号文本交叉校验。覆盖 small-caps、异常字间距，回归 “AN IMAGE IS WORTH 16X16 WORDS”。 |
| X1 | ViT 10 页未使用论文图，第 4 页仅有文字箭头，遗漏 Fig. 1 架构图 | 分别验证 Fig. 1 是否成功抽出和是否绑定到方法页。 |
| X1/X3 | LDM 第 6 页图片顶部带入 “ple NVIDIA A100 ... DDIM steps” 正文残片 | 对照原 PDF 与裁剪图，验证图区域保留完整面板并排除非图注正文。 |
| U5 | ViT 第 6、8 页出现 “5 / Evidence 2” 和 “7 / Evidence 1”。LDM 第 4、8、9、10 页 Evidence 卡复述要点或摘抄原文 | 卡片只取 commitments 的 anchors 和 takeaways。少于 3 个词或与可见要点重复时不渲染。 |
| M-B/M-C | ViT 第 2、3 页标题近重复，全部页面眉标为 OVERVIEW | 加跨页标题相似度检查，核对眉标是否匹配逐页章节角色。 |
| M-B/M-C | 低分论文反复出现 body_font、card_relevance、vertical_balance 扣分 | 优先针对三项做跨论文回归，沿用 M-A 阈值。 |

## A8 失败原因汇总

在后续 `report.md` 中把 A8 的 `needs_repair` 按类别汇总，至少区分缺少必讲证据、展示品不匹配、Reviser 未执行修复、其他或无法判定。同一篇可有多个原因，分别报告涉及论文数与问题条数。引用最终一轮 A8 的原始意见和对应 A5 分组、A7 操作记录，标明证据是否支持定位到 A3 契约、A5 规划或 A7 执行。A8 放行但渲染门禁失败的论文单独统计。

## 调整后的执行顺序

每项独立提交，使用同一批桌面 20 篇从零评测。以 `20261128_1526` 为起始基线，同时比较上一项完成后的结果。记录目标指标均值、最差三篇，以及其他指标是否退步。保持 A8 和 E2 阈值。

| 顺序 | 改动 | 验收目标 |
|---|---|---|
| Fix-1 | 卡片仅使用契约量化锚点和核心收获，相关度 ≥0.35；过滤少于四词、裸数字、要点复述和原文整句。无合格卡片时收紧版式或扩大图表。 | card_relevance 均值 ≥0.7，零占位卡。 |
| Fix-2 | HTML 与 PPTX 内容顶齐，剩余空间给图表或卡片，正文至少等效 18 px。 | vertical_balance 均值 ≥0.8，body_font 均值 ≥0.9，双端截图结构一致。 |
| Fix-3 | A3 必讲项绑定真实已抽取证据，否则降为讲稿内容；A5 在送审前安排全部可见证据；A7 绑定实际证据，无法处理时记录 unresolvable 和原因。 | 缺证据 must_fix 由 48 降至 ≤10，三轮仍失败的论文由 13 降至 ≤4。 |
| Fix-4 | 根据图注定位矢量图，以 3× 渲染并排除正文；交叉校验标题；方法配架构图，实验配定性图或主结果图。 | Figure 编号召回 ≥90%，每篇使用 ≥3 张论文图（注明图不足的例外），20 篇标题正确。 |

最终附 ViT、LDM、Transformer 联系表及修完后的最新 20 篇报告。

当前 E3 门槛仍有缺口。最新 dev 划分有 20 对可读 PDF。历史诊断仅 paper5 的 Zephylo 与作者版均满足重复评分门槛，且未包含官方 ArcDeck。重新冒烟应在最新划分内取样，文档命令使用 paper1、paper2、paper5。当前环境缺少官方 ArcDeck 所需的同模型 API 配置。

## 独立评审与演讲场景基线

生成使用本地配置的主 provider，A6、A8、VLM 视觉评审和 ArcBench 四类评审调用使用独立的 `review_provider`。本地设置从 git 忽略的 `data/brain_settings.json` 或 `ZEPHYLO_REVIEW_PROVIDER` 读取。Antigravity SDK 使用 `GEMINI_API_KEY` 和本地配置的模型。ArcBench 出题与评审可分别用 `ZEPHYLO_ARCBENCH_QUIZ_MODEL` 与 `ZEPHYLO_ARCBENCH_JUDGE_MODEL` 指定，同一论文的题集身份包含出题 provider 和模型。

每次调用保留 provider、状态及失败原因。报告用「异 provider 成功评审次数 ÷ 全部评审尝试次数」计算分离率。线上基线和后续四项对照都须先确认评审配置可调用，保留报告中的在线评审路由供核对。E2 的 Chromium 分项继续按原硬门槛计算，逐页 VLM 独立结果另见 `spatial/visual_reviews.json`。

演讲默认面向同行与导师，15 分钟，11 页含封面。Studio 上传表单和 Slide 空间偏好均支持修改。报告以 140 词/分钟估算总时长，默认验收范围为 10–12 页及 12.75–17.25 分钟。A8 量表和原有放行门槛照常生效。
