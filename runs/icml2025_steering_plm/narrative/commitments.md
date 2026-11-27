# Snapshot
Supplied PDF: Steering Protein Language Models, Huang, Zhu, He and Yao, Tencent AI Lab. PDF identifies arXiv:2509.07983v2, 12 September 2025. User batch label is ICML 2025; acceptance is unverified in the supplied source.

# Talk Contract
Explain inference-time activation steering and ASPO to a cross-domain scientific audience in 12 slides. One connected RST evidence tree governs all four modalities. Preserve predicted-versus-measured distinction and target-dependent exceptions.

# Must-Include exact quantitative anchors
- Table 1: ESM2 thermostability original 56.48 (12.04), fine-tuning 63.56 (14.87), steering 82.20 (12.92) °C.
- Table 1: ESM3 solubility original 0.257 (0.177), fine-tuning 0.318 (0.215), steering 0.582 (0.264).
- Table 2: ESM3+ASPO medium 88.42 (3.98), hard 86.43 (9.02) °C.
- Table 3: hard AdaLead 0.530 (0.283) exceeds ESM3+ASPO 0.397 (0.247).
- Table 4: hard ESM2+ASPO GFP 3.907 (0.247); diversity 0.406 (0.006), before 0.560 (0.002).
- 100 positive + 100 negative examples; default alpha 1; generation n=1000 per method.
- R=8,T=4 thermostability; R=4,T=2 solubility/GFP. Alpha sensitivity 0.05–20; reported solubility collapse at 20.

# Must-Avoid anti-hallucination boundaries
No invented secondary-structure/perplexity/success-rate values, no digitized alpha curves presented as exact data, no wet-lab claim for generated sequences, no universal ASPO superiority, no venue acceptance claim. Standard deviations are not confidence intervals. Tables use GWG while prose mentions GGS; preserve this source inconsistency. The optimization steering pipeline requires no explicit surrogate at each step, but contrast labels and evaluation use predictors. Appendix A is consulted for metric definitions only and excluded from main-body Markdown.

# Narrative Spine
Representation premise → contrast direction → norm-preserving intervention → generation protocol → quantitative gain → ASPO site selection → target-specific optimization → diversity trade-off → hyperparameter failure → validation boundary.
