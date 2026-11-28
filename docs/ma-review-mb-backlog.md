# M-A 复核与 M-B 待办

用户确认 M-A 验收通过。基准为 `benchmarks/reports/20261128_1526/`，20/20 篇从零完成，provenance 干净，brain_calls 完整。历史评分器校准分差为 0.3747（约 0.375）。90% 的失败率是有效信号，保留 A8 放行条件和评分器阈值。

先完成 E3 ArcBench，再处理下列待办。现有报告与联系表用于复现问题。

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
