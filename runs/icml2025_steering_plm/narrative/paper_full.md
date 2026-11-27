# Steering Protein Language Models


<!-- PDF page 1 -->

Steering Protein Language Models

Long-Kai Huang
Rongyi Zhu
Bing He
Jianhua Yao

Tencent AI Lab

Abstract

Protein Language Models (PLMs), pre-trained on extensive evolutionary data from
natural proteins, have emerged as indispensable tools for protein design. While
powerful, PLMs often struggle to produce proteins with precisely specified functionalities or properties due to inherent challenges in controlling their outputs. In
this work, we investigate the potential of Activation Steering, a technique originally
developed for controlling text generation in Large Language Models (LLMs), to
direct PLMs toward generating protein sequences with targeted properties. We
propose a simple yet effective method that employs activation editing to steer PLM
outputs, and extend this approach to protein optimization through a novel editing
site identification module. Through comprehensive experiments on lysozyme-like
sequence generation and optimization, we demonstrate that our methods can be
seamlessly integrated into both auto-encoding and autoregressive PLMs without
requiring additional training. These results highlight a promising direction for
precise protein engineering using foundation models.

1
Introduction

Protein Language Models (PLMs) [22, 25, 17, 8, 20] have emerged as transformative tools for
understanding and designing proteins [26, 37, 6, 24]. By distilling evolutionary information from
billions of protein sequences, these models encode rich biological knowledge about protein structure
and function. Coupled with additional predictors, PLMs achieve state-of-the-art performance in
predicting diverse protein properties [23, 26, 45, 5, 7]. However, their ability to generate proteins
with precisely specified properties remains limited, typically requiring massive sequence generation
followed by resource-intensive screening.

To address this limitation, several strategies have been explored to control the generation. One
straightforward method involves fine-tuning PLMs using a dataset consisting of proteins that exhibit
desired characteristics, thereby converting a general-purpose model into a specialized generator [25].
This approach, however, demands hundreds or even thousands of high-quality data and substantial
computational resources. Besides, it risks diluting the general knowledge encapsulated during the initial pre-training phase. Another strategy incorporates special keyword tags indicating functionalities
or properties during the pre-training, aiming to guide the generation process akin to prompting in
large language models (LLMs) for natural language processing [22, 20]. Yet, this approach lacks
flexibility, as any control requires alignment with the tags used during the pre-training phase, limiting
its adaptability to new controls. These challenges motivate the exploration of inference-time control
methods that preserve model knowledge while enabling precise steering.

Inference-time intervention methods, known as activation steering or activation editing, have been
introduced to guide the generated texts of LLMs toward desired behaviors [38, 40, 28, 41, 19, 16, 47,
3, 30, 14]. These methods presuppose that the models inherently possess the knowledge required to
generate the desired output in the internal representations but may not always actualize this potential
in its outputs. By modifying the internal activations, we can steer the model’s behavior to produce

<!-- PDF page 2 -->

the desired texts. Despite their success in LLMs, these techniques remain largely unexplored in the
context of PLMs, where the unique characteristics of protein languages present additional challenges.

In this paper, we explore the potential of activation steering in PLMs, aiming to guide protein
generation toward sequences with specific properties. We begin by confirming that PLMs indeed
encode knowledge about these properties, as detailed in Section 3.1. Subsequently, we adapt the
Activation Addition technique [40], originally developed for LLMs, to steer the outputs of both
auto-regressive and auto-encoding PLMs. Specifically, we compute a steering vector as the mean
difference in internal representations between proteins with and without the target property. During
inference, we add this vector to the model’s activations, biasing generation toward proteins with the
desired characteristics.

We further extend the proposed method to protein optimization tasks using auto-encoding PLMs,
which predict beneficial mutations in protein sequences toward the target property. Without steering,
standard models, guided by coevolutionary patterns learned from natural proteins, tend to predict
sequences similar to those found in nature. To direct these models towards generating novel proteins
with desired properties, we first identify mutation sites that are crucial for achieving these properties
and then apply activation steering in the prediction. To implement this, we propose a novel algorithm
that selects mutation sites based on the dissimilarity between the token representations and the
steering vector. By integrating this algorithm with activation steering, our method effectively guides
protein sequence optimization toward target properties.

Our work makes three key contributions:

1) We present the first application of activation steering to PLMs, enabling property-specific
protein generation without retraining;
2) We propose a novel protein optimization framework that integrates activation steering with
mutation site identification in auto-encoding PLMs;
3) We provide comprehensive empirical validation on protein generation and optimization
across diverse PLM architectures (ProLLaMA, ESM2, ESM3) and biological properties,
including thermostability, solubility, and green fluorescent protein (GFP) brightness.

2
Related Works

Protein Language Models (PLMs) leverage transformer architectures to learn functional and structural patterns from evolutionary protein sequences. PLMs can be broadly categorized into autoencoding (AE) and autoregressive (AR) architectures. AE-PLMs like ESM2 [17] and ESM3 [8]
use masked language modeling to capture bidirectional dependencies, which are essential for understanding protein sequences. AR-PLMs like ProGen [22, 25] adopt causal language modeling,
enabling de novo protein generation. These models excel in diverse tasks: zero-shot mutation effect
prediction [24], evolutionary trajectory modeling [10], and structure-aware design [46]. Their latent
spaces encode biophysical properties, supporting state-of-the-art performance in fitness prediction [9]
and atomic-level structure inference [18].

Recent advances extends PLMs to multitask settings [29, 20] and controllable protein generation [20,
22, 6]. However, steering PLM outputs toward user-specified functional traits, such as increased
stability or solubility, remains challenging. Unlike natural language, protein generation requires
preserving structural viability and evolutionary plausibility, which limits the effectiveness of standard
LLM control methods like prompting or fine-tuning. While PLMs have revolutionized protein
engineering, their latent spaces remain underutilized for targeted activation-based interventions,
highlighting the potential for adapting inference-time steering techniques from NLP to protein design.

Activation Steering modifies a model’s behavior at inference time by perturbing its internal activations, without training or changing model weights. In LLMs, methods like activation addition
(ActAdd) [40] compute steering vectors as contrasts between activations of opposing prompts (e.g.,
truthful vs. deceptive) and inject these into hidden states to influence outputs. Recent works improve this approach: contrastive activation addition (CAA) [28] aggregates steering vectors from
hundreds of contrast pairs (e.g., truthful vs. hallucinated responses) to reduce noise and improve
robustness across diverse prompts. Other methods refine vector extraction through dataset-driven
preferences [16], optimal transport [34], conditional interventions [30], or bi-level optimization [3],
enabling more precise control. These techniques have been used to steer attributes such as style,

<!-- PDF page 3 -->

safety, and truthfulness [47, 19] with applications ranging from bias mitigation [1] to adversarial
robustness [41].

While activation steering is well-studied in LLMs, its application to protein language models (PLMs)
remains unexplored. Unlike LLMs, PLMs generate outputs that reflect biophysical functionalities
rather than linguistic semantics, and their latent spaces are shaped by evolutionary and structural
constraints. Existing LLM methods focus on abstract linguistic properties, while steering PLM
generations requires grounding activation vectors in sequence-function relationships (e.g., stability,
thermostability, or solubility). To bridge this gap, in this work, we adapt activation addition to
PLMs by constructing steering vectors from protein sequences with contrasting functional traits, and
demonstrate that PLM generations can be reliably steered toward user-specified properties.

Protein Optimization aims to design sequences with improved functional properties while preserving
structural viability. Traditional approaches, such as directed evolution (DE), rely on iterative mutation
and screening [32]. Machine learning-assisted DE (MLDE) accelerates this process by predicting
fitness from sequence data [43, 42], but its dependence on experimental labels limits scalability [44].
Zero-shot predictors, such as PLM likelihoods, partially mitigate this by estimating fitness without
labeled data [24, 27], but they struggle to explicitly guide generation toward desired properties.

Recent advances leverage generative PLMs for de novo protein design [21, 25] and latent space
optimization [35, 13]. For example, [13] proposed to smooth noisy fitness landscapes using energybased models to guide Gibbs-with-Gradients sampling, while [35] proposed to optimize sequences in
latent space via denoising autoencoders. However, these methods require training differentiable fitness
proxies or imposing explicit structural constraints, limiting their flexibility. As for reinforcement
learning [15, 2] and evolutionary algorithms [31] based methods, they both face trade-offs between
exploration and computational cost.

In contrast, activation steering offers a lightweight alternative. By perturbing PLM activations at
inference time, we bypass weight updates and expensive sampling and directly inject functional
preferences into generation. Unlike previous PLM-based optimization methods, which use likelihoods
as proxies or fine-tune models on labeled data, our method directly steers generation toward target
properties without explicit fitness predictors.

3
Activation Steering for PLMs

3.1
Premise Verification

Protein language models (PLMs) have been shown to provide effective representations for downstream property prediction tasks [26], indicating that they capture relevant functional and structural
information. This capability forms the foundation for activation steering, where model activations are
manipulated to influence the property of the generated proteins.

To support this premise, we analyze the internal representations of several PLMs. As shown in
Figure 1, t-SNE visualizations of activations from ESM2, ESM3, and ProLLaMA reveals that
proteins with and without target properties form partially distinct clusters in activation space. This
pattern is consistent across different models. These observations confirm that PLMs inherently
encapsulate intrinsic knowledge about specific protein properties and motivate our approach to
steering protein generation toward desired characteristics through activation space manipulation.

3.2
Activation Steering for PLMs

To guide protein generation toward desired properties, we employ activation steering, which modifies
model activations using steering vectors. Specifically, at each layer l, the activation is edited as:

˜hl = hl + αvl,
(1)

where hl and ˜hl are the activations in the l-th layer before and after steering, respectively, vl is the
steering vector for the l-th layer, and α is a scalar hyper-parameter controlling the steering strength.
After modification, the edited activations ˜hl is rescaled to have the same norm as hl before being
passed to the next layer. The steering process is illustrated in Figure 2b. We apply activation steering
to all layers except the input layer and across all tokens.

<!-- PDF page 4 -->

ESM2

Layer 3

Layer 3
Layer 9

Layer 2
Layer 4

Layer 4

ESM3
ProLLaMA

Figure 1: t-SNE visualization of PLM activations from ESM2, ESM3, and ProLLaMA for proteins
with (red) and without (green) the target properties: high thermostability (top row) or high solubility
(bottom row). Partial separation of clusters suggests that property-related information is encoded in
the activation space.

A
B

C
D

Figure 2: Overview of Activation Steering for PLMs and Activation Steering based Protein Optimization (ASPO). (a) Computation of steering vectors: For each layer, the steering vector is computed
as the mean difference in activations between positive (desired property) and negative (undesired
property) protein sets. (b) Activation steering during generation: At each layer, model activations are
modified by adding a scaled steering vector. (c) Identification of mutation sites: For a given protein,
token representations at a selected layer are projected onto the steering vector to compute relatedness
scores. Tokens with the lowest scores (most negatively related to the target property) are selected as
candidate mutation sites. (d) Mutation prediction: Identified mutation sites are masked, and new
amino acids are predicted using activation steering.

The steering vectors used in Equation (1) are computed as the mean difference in representations at the
l-th layer between sets of proteins with and without the desired property. These steering vectors point
in the direction from undesired to desired properties. For AE-PLMs, we use the average activations
across all tokens; for AR-PLMs, we use the last token’s activation. Formally, for AE-PLMs, the
steering vectors are calculated as:

vl =
1
|P|

X

xp∈P

havg

l
(xp) −
1
|N|

X

xn∈N

havg

l
(xn),
(2)

<!-- PDF page 5 -->

Algorithm 1 Activation Steering based Protein Optimization (ASPO)

1: Input: protein sequence x, positive protein sequence set P, negative set N, steering strength α,
layer ℓfor relatedness score computation, number of mutation sites per round T, and number of
rounds R
2: Compute steering vectors {vl} for all layers l = 1, 2, ..., L using Equation (3)
3: for r = 1 to R do
4:
Compute token representations hk

ℓfor all tokens k = 1, 2, ..., K at layer ℓ.
5:
Compute the relatedness scores sk for all tokens using Equation (4).
6:
Obtain the set of the token indices of the T lowest scores in {sk

ℓ} as IT .
7:
Mask tokens at positions in IT .
8:
Predict new amino acids at positions in IT using activation steering (Equation (1)) with
steering vectors {vl}.
9: end for

and for AR-PLMs:

vl =
1
|P|

X

xp∈P

hlast

l
(xp) −
1
|N|

X

xn∈N

hlast

l
(xn),
(3)

where P and N are the positive and negative sets of proteins regarding the desired property, respectively. They are the sets of proteins with and without the desired property. havg

l (xp) and hlast

l (xp)
denote the average activation of all tokens and last token activation of the l-th layer for a sequence
input x, respectively. The computation of steering vectors is illustrated in Figure 2a.

3.3
Protein Optimization via Activation Steering

AE-PLMs predict the amino acid (AA) at a masked position in a protein sequence using the contextual
information of surrounding AAs. While this mechanism leverages coevolutionary patterns from
natural proteins, it does not directly optimize for specific target properties. To optimize a protein for
desired properties, we propose to identify and mutate tokens that are negatively related to the target
property, and apply activation steering to guide PLM’s prediction at these positions toward desired
properties.

A key challenge is to systematically identify which AAs in a sequence are most opposed to the target
property. We address this by leveraging the steering vector vl, which encodes the direction of the
desired property in the model’s representation space. For each token, we compute a relatedness score
as the cosine similarity of its representation hk

l to vl:

sk = sim(hk

l , vl) =
v⊤

l hk

l
∥vl∥∥hk

l ∥,
(4)

where sk is the relatedness score of the k-th token in the l-th layer. The projection of a token’s
representation onto vl quantifies relatedness to the target property. Tokens with large positive
projection (large sk) indicate their corresponding AAs are strongly related to the property, while
those with large negative projections (small sk) are less related or even opposed. After computing the
relatedness scores for all tokens, we rank these scores and select the T tokens with the lowest values
(i.e., most negatively related to the target property) as mutation sites. The PLM then predicts new
amino acids for these positions, guided by activation steering. This process is illustrated in Figure 2c
and Figure 2d.

To compute the relatedness score, we need to identify the most informative layer. Specifically, we
split the positive (P) and negative (N) sets into training and validation subsets. For each layer, we
train a linear classifier on the training subset to distinguish between representations from P and N,
and evaluate the validation accuracy on the validation subsets. We then compute the relatedness
scores for the layer with the highest validation accuracy and use them to select the mutation sites.

The mutation process is repeated for R rounds to progressively steer the protein towards the desired
properties. In each round, we compute token representations, calculate their relatedness scores,
and select the mutation sites. We then mask the tokens in the selected positions and predict new
amino acids using activation steering. We refer to this method as Activation Steering based Protein
Optimization (ASPO), summarized in Algorithm 1.

<!-- PDF page 6 -->

Table 1: Comparison of generating lysozyme-like protein with high thermostability or solubility.
Results are reported as mean (std) for each metric.

Base Model
Method
Thermostability
Solubility
Thermostability ↑
Diversity ↑
Novelty ↑
Solubility ↑
Diversity ↑
Novelty ↑

ProLlama

Original Model
56.18 (8.05)
0.931 (0.035)
0.767 (0.064)
0.230 (0.085)
0.931 (0.035)
0.767 (0.064)
Fine-tuning
57.24 (8.64)
0.958 (0.017)
0.798 (0.068)
0.241 (0.086)
0.958 (0.017)
0.838 (0.059)
Activation Steering
67.68 (12.86)
0.927 (0.027)
0.807 (0.063)
0.276 (0.110)
0.964 (0.016)
0.882 (0.056)

ESM2

Original Model
56.48 (12.04)
0.954 (0.023)
0.591 (0.110)
0.289 (0.151)
0.963 (0.019)
0.596 (0.130)
Fine-tuning
63.56 (14.87)
0.953 (0.023)
0.585 (0.099)
0.356 (0.213)
0.961 (0.020)
0.594 (0.132)
Activation Steering
82.20 (12.92)
0.971 (0.023)
0.739 (0.130)
0.494 (0.241)
0.998 (0.001)
0.880 (0.087)

ESM3

Original Model
55.20 (11.14)
0.952 (0.021)
0.573 (0.100)
0.257 (0.177)
0.958 (0.017)
0.579 (0.123)
Fine-tuning
62.82 (14.72)
0.949 (0.021)
0.568 (0.104)
0.318 (0.215)
0.955 (0.017)
0.570 (0.119)
Activation Steering
82.06 (12.06)
0.954 (0.019)
0.614 (0.115)
0.582 (0.264)
0.966 (0.019)
0.639 (0.123)

4
Experiments

In this section, we evaluate the effectiveness of our activation steering method to control protein
language models (PLMs) for property-driven protein generation and optimization.

4.1
Steering PLMs for Protein Generation

4.1.1
Experimental Settings

Tasks: We focus on the generation of lysozyme-like proteins with enhanced thermostability or
solubility by steering PLMs toward these properties.

Base Models: We assess the effectiveness of our method across two types of PLMs: 1) auto-encoding
PLMs (AE-PLMs), including ESM2 (650M) [17] and ESM3-open (1.4B) [8]; and 2) auto-regressive
PLMs (AR-PLMs), including ProLLaMA (7B) [20]. ProLLaMA enables controlled sequence
generation via superfamily descriptions, which we use to restrict outputs to the lysozyme-like family.
For AE-PLMs, which do not generate sequences directly, we start from a reference sequence and, in
each iteration, randomly select and mask 10% of the tokens without replacement, then regenerate
them using the model.

Evaluation Metrics: To evaluate all methods, we assess their generated sequences for target property
fitness, diversity, and novelty. For each metric, we calculate the value for each protein sequence and
report the average with standard deviation. Detailed metric definitions are provided in Section A.1.

Data: To construct the positive and negative sets for steering vector extraction, we first predict
thermostability or solubility for all lysozyme-like proteins in the UniRef50 dataset using propertyspecific predictors. For thermostability, sequences with predicted values above 70°C form the high
thermostability set, and those below 50°C form the low thermostability set. For solubility, we
construct a high solubility set using the sequences with predicted soluble probability higher than 0.8
and a low solubility set using the sequences with predicted soluble probability lower than 0.15. We
randomly sample sequences from each high and low set to form the positive (P) and negative (N)
sets, respectively.

Hyper-parameter settings: We fix positive and negative set sizes for steering vector extraction
at 100 and set α = 1.0 by default. The sensitivity of these hyperparameters will be explored in
Section 4.3.

Baselines: We compare our method to two baselines: (1) PLMs fine-tuned on positive sets (Finetuning), and (2) the original, unmodified models (Original Model). For AE-PLMs, we fine-tune only
the last layer. For AR-PLMs, we use LoRA [11] on all layers with rank 4 and alpha 16. To evaluate
performance, we generate 1000 sequences for each method. For AE-PLMs, we randomly select 1000
lysozyme-like proteins from the UniRef50 dataset as initial reference sequences to generate 1000
sequences.

4.1.2
Results and Analysis

Table 1 summarizes the performance of activation steering compared to fine-tuning and the original
models across both auto-regressive (ProLLaMA) and auto-encoding (ESM2, ESM3) PLMs. For
both thermostability and solubility tasks, activation steering consistently outperforms the baselines in

<!-- PDF page 7 -->

Table 2: Comparison of lysozyme-like protein optimization toward high thermostability. Results are
reported as mean (std).

Medium difficulty
Hard difficulty
Fitness ↑
Diversity
Dissiminit
Dissimhigh
Fitness ↑
Diversity
Dissiminit
Dissimhigh
Before Optimization
59.78 (3.04)
0.879 (0.072)
0
0.601 (0.100)
46.38 (3.11)
0.923 (0.038)
0
0.708 (0.087)
AdaLead
63.56 (11.94)
0.947 (0.036)
0.351 (0.166)
0.697 (0.096)
55.16 (9.29)
0.962 (0.018)
0.626 (0.185)
0.832 (0.069)
PEX
66.80 (10.95)
0.923 (0.053)
0.203 (0.087)
0.651 (0.086)
48.95 (5.75)
0.959 (0.022)
0.185 (0.094)
0.741 (0.073)
GWG
68.25 (9.35)
0.885 (0.068)
0.059 (0.024)
0.611 (0.096)
47.73 (3.90)
0.926 (0.036)
0.049 (0.010)
0.708 (0.081)
ESM2 + ASPO
84.34 (7.59)
0.840 (0.064)
0.290 (0.167)
0.661 (0.114)
74.69 (12.32)
0.828 (0.062)
0.291 (0.163)
0.734 (0.076)
ESM3 + ASPO
88.42 (3.98)
0.803 (0.060)
0.110 (0.055)
0.603 (0.077)
86.43 (9.02)
0.865 (0.048)
0.161 (0.093)
0.714 (0.072)

Table 3: Comparison of lysozyme-like protein optimization toward high solubility. Results are
reported as mean (std) for each metric.

Medium difficulty
Hard difficulty
Fitness ↑
Diversity
Dissiminit
Dissimhigh
Fitness ↑
Diversity
Dissiminit
Dissimhigh
Before Optimization
0.278 (0.012)
0.898 (0.054)
0
0.684 (0.108)
0.085 (0.011)
0.896 (0.056)
0
0.689 (0.097)
AdaLead
0.617(0.247)
0.949 (0.021)
0.475 (0.162)
0.794 (0.079)
0.530 (0.283)
0.959 (0.017)
0.512 (0.177)
0.792 (0.080)
PEX
0.489 (0.246)
0.920 (0.044)
0.080 (0.032)
0.711 (0.101)
0.252 (0.240)
0.927 (0.041)
0.096 (0.043)
0.715 (0.089)
GWG
0.356 (0.115)
0.912 (0.042)
0.060 (0.019)
0.694 (0.101)
0.165 (0.130)
0.919 (0.041)
0.071 (0.030)
0.707 (0.089)
ESM2 + ASPO
0.510 (0.282)
0.860 (0.061)
0.022 (0.011)
0.724 (0.105)
0.349 (0.273)
0.838 (0.052)
0.018 (0.011)
0.710 (0.063)
ESM3 + ASPO
0.654 (0.273)
0.879 (0.054)
0.058 (0.039)
0.720 (0.109)
0.397 (0.247)
0.858 (0.055)
0.057 (0.038)
0.711 (0.060)

Table 4: Comparison of GFP optimization toward high fluorescence brightness. Results are reported
as mean (std) for each metric.

Medium difficulty
Hard difficulty
Fitness ↑
Diversity
Dissiminit
Dissimhigh
Fitness ↑
Diversity
Dissiminit
Dissimhigh
Before Optimization
1.494 (0.340)
0.717 (0.002)
0
0.028 (0.005)
1.325 (0.279)
0.560 (0.002)
0
0.032 (0.005)
AdaLead
1.179 (0.329)
0.737 (0.024)
0.060 (0.088)
0.085 (0.085)
1.255 (0.372)
0.596 (0.041)
0.071 (0.095)
0.099 (0.092)
PEX
1.426 (0.337)
0.719 (0.002)
0.004 (0.004)
0.032 (0.007)
1.320 (0.298)
0.563 (0.003)
0.004 (0.004)
0.036 (0.007)
GWG
1.683 (0.641)
0.721 (0.003)
0.021 (0.002)
0.039 (0.010)
1.510 (0.545)
0.568 (0.004)
0.021 (0.002)
0.043 (0.009)
ESM2 + ASPO
3.862 (0.329)
0.397 (0.005)
0.020 (0.007)
0.010 (0.007)
3.907 (0.247)
0.406 (0.006)
0.022 (0.009)
0.012 (0.009)
ESM3 + ASPO
3.739 (0.357)
0.503 (0.004)
0.021 (0.007)
0.010 (0.007)
3.687 (0.321)
0.507 (0.005)
0.024 (0.009)
0.012 (0.008)

terms of the target property. For example, on ESM2, activation steering achieves a thermostability of
82.20 compared to 63.56 for fine-tuning and 56.48 for the original model. Similar improvements
are observed for solubility, where activation steering reaches 0.494, substantially higher than the
baselines. These results demonstrate that activation steering is highly effective at guiding PLMs to
generate protein sequences with desired properties.

In addition to property optimization, activation steering maintains or even improves sequence diversity
and novelty. For instance, on ESM3, activation steering achieves the highest solubility (0.582) while
also increasing diversity (0.966) and novelty (0.639) compared to the original and fine-tuned models.
This indicates that our method does not simply memorize or overfit to the positive set, but is capable
of generating a broad range of novel and diverse sequences. Overall, these results highlight the
advantage of activation steering for controllable and diverse protein design.

Additional experimental results for our method using ESM-3B and steering multiple target properties
are provided in Section B.

4.2
Steering AE-PLMs for Protein Optimization

4.2.1
Experimental Settings

Tasks: We evaluate our method on three protein optimization tasks: improving thermostability,
solubility, and the fluorescence intensity of Green Fluorescent Protein (GFP). For thermostability and
solubility, we focus on lysozyme-like proteins. For GFP, we follow the established setup in [31, 13].

Evaluation Metrics: We assess all methods using four metrics: target property fitness, diversity,
dissimilarity to the initial set (Dissiminit), and dissimilarity to the high-fitness set (Dissimhigh). Detailed
definitions of these metrics are provided in Section A.1.

As noted by [13], higher diversity and dissimilarity to the initial set do not necessarily equate to
superior performance in protein optimization. Similarly, while high Dissimhigh suggests optimization
toward the high-fitness reference set, it does not guarantee discovery of all possible high-fitness

<!-- PDF page 8 -->

0 10 25
50
100
150
200
250
Number of Samples for Extract Steering Vectors

68

70

72

74

76

78

80

82

ProLLama+AS
ESM2+AS
EMS3+AS

(a) Generation

0 10 25
50
100
150
200
250
Number of Samples for Extract Steering Vectors

60

65

70

75

80

85

90

Before Optimization
ESM2+ASPO
EMS3+ASPO

(b) Optimization-Medium

0 10 25
50
100
150
200
250
Number of Samples for Extract Steering Vectors

45

50

55

60

65

70

75

80

85

(c) Optimization-Hard

0 10 25
50
100
150
200
250
Number of Samples for Extract Steering Vectors

0.25

0.30

0.35

0.40

0.45

0.50

0.55

(d) Generation

0 10 25
50
100
150
200
250
Number of Samples for Extract Steering Vectors

0.30

0.35

0.40

0.45

0.50

0.55

0.60

0.65

(e) Optimization-Medium

0 10 25
50
100
150
200
250
Number of Samples for Extract Steering Vectors

0.10

0.15

0.20

0.25

0.30

0.35

0.40

(f) Optimization-Hard

Figure 3: Sensitivity to the number of samples used for steering vector extraction. Columns show
results for protein generation, medium-difficulty protein optimization, and hard-difficulty protein
optimization. The first row is for thermostability, and the second row is for solubility.

proteins. Therefore, it is possible for a method that generates high-fitness proteins but achieves just a
fair value of Dissimhigh.

Data: For thermostability and solubility, we use the same positive and negative sets as in our protein
generation experiments. For GFP brightness, we adopt the same data split as [13] and randomly
select 100 sequences from easy difficulty as the positive set and 100 sequences from hard difficulty
as the negative set. We follow [13] to construct a medium difficulty task and a hard difficulty task for
each target property. Each task has an initial set for optimization. For thermostability optimization,
the hard difficulty task uses sequences from the low thermostability set as the initial set, while the
medium difficulty task uses sequences with predicted thermostability between 50°C and 70°C. For
solubility optimization, the hard difficulty task uses sequences from the low solubility set, and the
medium difficulty task uses sequences with predicted soluble probability between 0.3 and 0.6. To
estimate Dissimhigh, we use the high thermostability set and high solubility set as the reference
high-fitness set. For GFP brightness, both initial and high-fitness sets follow [13].

Baselines: We compare our Activation Steering-based Protein Optimization (ASPO) method, implemented on ESM2 and ESM3, against AdaLead [33], PEX [31], and GGS [13]. These baseline
methods all require a surrogate fitness predictor. Therefore, we train the surrogate fitness predictor
using the positive and negative sets for steering vector extraction. Note that the original AdaLead
and PEX both update the surrogate fitness predictor using the generated sequences with ground-truth
fitness obtained from wet-lab experiments in each round. To ensure a fair comparison, we assume no
access to ground-truth fitness during optimization and do not update the surrogate fitness predictor
for these methods.

Hyper-parameter settings: We use the same default settings as the experiments for protein generation to set the positive set and negative set sizes as 100 and steering strength α = 1.0. For protein
optimization specific hyper-parameters, we set the number of optimization rounds R = 8 and the
number of mutation sites per round T = 4 for thermostability experiments and set R = 4 and T = 2
for the solubility and GFP brightness experiments.

<!-- PDF page 9 -->

0.05
0.25
0.5
1
2
5
20
(log2)

60

65

70

75

80

ESM2+AS
EMS3+AS

(a) Generation

0.05
0.25
0.5
1
2
5
20
(log2)

60

65

70

75

80

85

Before Optimization
ESM2+ASPO
EMS3+ASPO

(b) Optimization-Medium

0.05
0.25
0.5
1
2
5
20
(log2)

45

50

55

60

65

70

75

80

85

(c) Optimization-Hard

0.05
0.25
0.5
1
2
5
20
(log2)

0.1

0.2

0.3

0.4

0.5

0.6

0.7

0.8

0.9

(d) Generation

0.05
0.25
0.5
1
2
5
20
(log2)

0.30

0.35

0.40

0.45

0.50

0.55

0.60

0.65

(e) Optimization-Medium

0.05
0.25
0.5
1
2
5
20
(log2)

0.10

0.15

0.20

0.25

0.30

0.35

0.40

(f) Optimization-Hard

Figure 4: Sensitivity of steering strength α. Columns show results for protein generation, mediumdifficulty protein optimization, and hard-difficulty protein optimization. The first row is for thermostability, and the second row is for solubility..

4.2.2
Results and Analysis

Thermostability Optimization. Table 2 shows the results for optimizing the thermostability of
lysozyme-like proteins. Our ASPO methods, ESM2+ASPO and ESM3+ASPO, achieve the highest
fitness scores across medium and hard difficulty settings. Specifically, ESM3+ASPO attains a fitness
of 88.42 (medium) and 86.43 (hard), significantly outperforming all baselines. While AdaLead and
PEX improve fitness over the initial set, their gains are notably smaller. In terms of diversity and
dissimilarity metrics, ASPO methods yield slightly lower diversity compared to baselines, but achieve
low dissimilarity to the initial set and maintain competitive dissimilarity to the high-fitness sets.
This suggests that ASPO effectively steers sequences toward high-fitness regions without excessive
exploration, focusing optimization on relevant sequence space.

Solubility Optimization. Table 3 presents results for solubility optimization. ASPO (especially
ESM3+ASPO) achieves the highest or competitive fitness in both medium and hard solubility tasks,
with fitness values of 0.654 and 0.397, respectively. AdaLead also performs well in terms of fitness,
but at the cost of dissimilarity to the initial set, indicating a broader but less targeted search. In
contrast, ASPO methods maintain lower dissimilarity to the initial set, reflecting a more focused
optimization process. These results demonstrate that ASPO can efficiently improve solubility while
generating sequences that are not excessively divergent from the starting set.

GFP Brightness Optimization. Table 4 presents results for GFP fluorescence brightness optimization.
Here, both ESM2+ASPO and ESM3+ASPO achieve a significant increase in fitness, reaching 3.862
and 3.739 for the medium difficulty task, and 3.907 and 3.687 for the hard difficulty task, respectively.
These values are more than double those of the best-performing baselines. Although the diversity of
ASPO-generated sequences is lower, the marked improvement in the target property demonstrates the
method’s strong optimization capability. Dissimilarity metrics remain low, suggesting that ASPO
finds high-fitness variants close to the initial set, which may be advantageous for practical protein
engineering where minimal sequence changes are preferred.

Summary. Across all tasks and difficulty levels, ASPO consistently achieves the highest or nearhighest fitness values. These results collectively demonstrate that integrating activation steering
with mutation site identification enables more precise and reliable protein optimization compared to
existing search-based methods.

<!-- PDF page 10 -->

4.3
Sensitivity to Hyperparameters

This section analyzes the sensitivity of our activation steering method to two key hyperparameters: 1)
the size of the positive and negative sets used for steering vector extraction, and 2) the hyperparameter
α used for controlling the steering strength in activation addition. We evaluate their impact on both
protein generation and optimization tasks.

Sensitivity to the positive and negative sets size. We investigate how the size of the positive and
negative sets, ranging from 10 to 250 samples, affects the effectiveness of the proposed activation
steering across different model architectures and tasks.

The findings, illustrated in Figure 3, reveal varying trends and optimal set sizes depending on the
architecture and task. For ESM2 and ESM3, performance generally improves as the set size increases
from 10 to 100 samples, stabilizing near peak values as the number of samples continues to grow,
except for the ESM2+ASPO in the hard difficulty task for thermostability optimization. In contrast,
ProLLaMA’s peak performance is achieved with just 10 samples, after which there is a gradual
decline. This pattern suggests that the bidirectional attention mechanisms of AE-PLMs benefit from
larger, more diverse example sets to establish robust steering directions, whereas the average feature
extracted from the last token in AR-PLMs may become less effective with larger sets, potentially due
to increased divergence in the examples.

These observations offer practical guidelines for setting the size of the positive and negative sets.
Using 100 samples generally provides reliable performance across various tasks and architectures,
with diminishing returns observed beyond this point. Specifically, for activation steering on ProL-
LaMA in protein generation tasks, this configuration preserves over 90% of the maximum fitness
performance. For ESM2 and ESM3, it captures more than 95% of the maximum potential gains.
Thus, we recommend a default setting of 100 samples for these experiments.

Sensitivity to steering strength (α). We investigate the impact of the steering strength α, varying it
from 0.05 to 20, across different tasks and models.

As shown in Figure 4, the steering strength α exhibits task-dependent landscapes. For protein generation for enhanced thermostability (Fig. 4.2.2), both ESM2 and ESM3 achieves peak performance
at α = 0.5 and remain stable for α ≥0.5. This suggests that auto-encoding models benefit from
moderate steering strength.

In the case of protein generation for enhanced solubility (Fig. 4.2.2), however, performance drops
sharply for large α values. For both ESM2 and ESM3, we observe that their performance collapses
completely at α = 20, indicating in solubility task, the performance is more sensitive to over-steering
than thermostability task. Generally over-steering (α > 5) catastrophically degrades solubility
performance while only mildly impacting thermostability.

Given these observations, we recommend a default α = 1.0 for most applications, achieving 90-98%
of maximum performance across tasks while avoiding performance cliffs. Practitioners may consider
lowering to α = 0.5 for solubility-focused applications or raising to α = 2.0 for thermostability
optimization.

5
Conclusion

In this paper, we demonstrate the viability of activation steering as a powerful paradigm for guiding
PLM toward generating and optimizing proteins with desired properties. By deriving steering vectors
from contrasting protein sets and applying them to perturb PLM activations during inference, our
method enables precise, training-free control over sequence generation. Our Activation Steeringbased Protein Optimization (ASPO) framework further enhances protein engineering by integrating
activation editing with mutation site identification. Because our approach does not require model
retraining or explicit fitness predictors, it offers a scalable and efficient alternative to traditional
methods such as directed evolution or reinforcement learning based protein optimization. Ultimately,
activation steering provides a promising direction for programmable protein design using foundation
models.