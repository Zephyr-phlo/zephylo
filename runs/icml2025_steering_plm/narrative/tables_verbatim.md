# Exact extracted source tables

Table 1: Comparison of generating lysozyme-like protein with high thermostability or solubility.
Results are reported as mean (std) for each metric.

                                                  Thermostability                                      Solubility
  Base Model  Method
                                   Thermostability ↑    Diversity ↑     Novelty ↑     Solubility ↑    Diversity ↑     Novelty ↑

                 Original Model         56.18 (8.05)      0.931 (0.035)   0.767 (0.064)   0.230 (0.085)   0.931 (0.035)   0.767 (0.064)
  ProLlama     Fine-tuning             57.24 (8.64)      0.958 (0.017)   0.798 (0.068)   0.241 (0.086)   0.958 (0.017)   0.838 (0.059)
                 Activation Steering     67.68 (12.86)     0.927 (0.027)   0.807 (0.063)   0.276 (0.110)   0.964 (0.016)   0.882 (0.056)
                 Original Model         56.48 (12.04)     0.954 (0.023)   0.591 (0.110)   0.289 (0.151)   0.963 (0.019)   0.596 (0.130)
 ESM2         Fine-tuning            63.56 (14.87)     0.953 (0.023)   0.585 (0.099)   0.356 (0.213)   0.961 (0.020)   0.594 (0.132)
                 Activation Steering     82.20 (12.92)     0.971 (0.023)   0.739 (0.130)   0.494 (0.241)   0.998 (0.001)   0.880 (0.087)
                 Original Model         55.20 (11.14)     0.952 (0.021)   0.573 (0.100)   0.257 (0.177)   0.958 (0.017)   0.579 (0.123)
 ESM3         Fine-tuning            62.82 (14.72)     0.949 (0.021)   0.568 (0.104)   0.318 (0.215)   0.955 (0.017)   0.570 (0.119)
                 Activation Steering     82.06 (12.06)     0.954 (0.019)   0.614 (0.115)   0.582 (0.264)   0.966 (0.019)   0.639 (0.123)



Table 2: Comparison of lysozyme-like protein optimization toward high thermostability. Results are
reported as mean (std).

                                Medium difficulty                                  Hard difficulty
                          Fitness ↑       Diversity       Dissiminit      Dissimhigh      Fitness ↑       Diversity       Dissiminit      Dissimhigh

  Before Optimization   59.78 (3.04)   0.879 (0.072)       0        0.601 (0.100)   46.38 (3.11)   0.923 (0.038)       0        0.708 (0.087)
  AdaLead             63.56 (11.94)   0.947 (0.036)   0.351 (0.166)   0.697 (0.096)   55.16 (9.29)   0.962 (0.018)   0.626 (0.185)   0.832 (0.069)
 PEX                 66.80 (10.95)   0.923 (0.053)   0.203 (0.087)   0.651 (0.086)   48.95 (5.75)   0.959 (0.022)   0.185 (0.094)   0.741 (0.073)
 GWG                68.25 (9.35)   0.885 (0.068)   0.059 (0.024)   0.611 (0.096)   47.73 (3.90)   0.926 (0.036)   0.049 (0.010)   0.708 (0.081)
 ESM2 + ASPO        84.34 (7.59)   0.840 (0.064)   0.290 (0.167)   0.661 (0.114)   74.69 (12.32)   0.828 (0.062)   0.291 (0.163)   0.734 (0.076)
 ESM3 + ASPO        88.42 (3.98)   0.803 (0.060)   0.110 (0.055)   0.603 (0.077)   86.43 (9.02)   0.865 (0.048)   0.161 (0.093)   0.714 (0.072)


Table 3: Comparison of lysozyme-like protein optimization toward high solubility. Results are
reported as mean (std) for each metric.

                                Medium difficulty                                  Hard difficulty
                          Fitness ↑       Diversity       Dissiminit      Dissimhigh      Fitness ↑       Diversity       Dissiminit      Dissimhigh

  Before Optimization   0.278 (0.012)   0.898 (0.054)       0        0.684 (0.108)   0.085 (0.011)   0.896 (0.056)       0        0.689 (0.097)
  AdaLead              0.617(0.247)   0.949 (0.021)   0.475 (0.162)   0.794 (0.079)   0.530 (0.283)   0.959 (0.017)   0.512 (0.177)   0.792 (0.080)
 PEX                 0.489 (0.246)   0.920 (0.044)   0.080 (0.032)   0.711 (0.101)   0.252 (0.240)   0.927 (0.041)   0.096 (0.043)   0.715 (0.089)
 GWG                0.356 (0.115)   0.912 (0.042)   0.060 (0.019)   0.694 (0.101)   0.165 (0.130)   0.919 (0.041)   0.071 (0.030)   0.707 (0.089)
 ESM2 + ASPO       0.510 (0.282)   0.860 (0.061)   0.022 (0.011)   0.724 (0.105)   0.349 (0.273)   0.838 (0.052)   0.018 (0.011)   0.710 (0.063)
 ESM3 + ASPO       0.654 (0.273)   0.879 (0.054)   0.058 (0.039)   0.720 (0.109)   0.397 (0.247)   0.858 (0.055)   0.057 (0.038)   0.711 (0.060)


Table 4: Comparison of GFP optimization toward high fluorescence brightness. Results are reported
as mean (std) for each metric.

                                Medium difficulty                                  Hard difficulty
                          Fitness ↑       Diversity       Dissiminit      Dissimhigh      Fitness ↑       Diversity       Dissiminit      Dissimhigh

  Before Optimization   1.494 (0.340)   0.717 (0.002)       0        0.028 (0.005)   1.325 (0.279)   0.560 (0.002)       0        0.032 (0.005)
  AdaLead             1.179 (0.329)   0.737 (0.024)   0.060 (0.088)   0.085 (0.085)   1.255 (0.372)   0.596 (0.041)   0.071 (0.095)   0.099 (0.092)
 PEX                 1.426 (0.337)   0.719 (0.002)   0.004 (0.004)   0.032 (0.007)   1.320 (0.298)   0.563 (0.003)   0.004 (0.004)   0.036 (0.007)
 GWG                1.683 (0.641)   0.721 (0.003)   0.021 (0.002)   0.039 (0.010)   1.510 (0.545)   0.568 (0.004)   0.021 (0.002)   0.043 (0.009)
 ESM2 + ASPO       3.862 (0.329)   0.397 (0.005)   0.020 (0.007)   0.010 (0.007)   3.907 (0.247)   0.406 (0.006)   0.022 (0.009)   0.012 (0.009)
 ESM3 + ASPO       3.739 (0.357)   0.503 (0.004)   0.021 (0.007)   0.010 (0.007)   3.687 (0.321)   0.507 (0.005)   0.024 (0.009)   0.012 (0.008)
