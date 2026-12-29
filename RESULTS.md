# Timing results

A is the merged #400 baseline. B is the selected change. C adds queued LP replay to B. Negative changes mean less time. Wins count matched blocks in the same six permutations. The last row for each configuration sums the three searches per invocation before taking the median.

## Search estimates

| Configuration | Workload | A, ms | B, ms | C, ms | B vs A | B wins | C vs B | C wins |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Mac | dense-405b-h100x64 | 10.992 | 8.117 | 6.594 | -26.15% | 5/6 | -18.77% | 6/6 |
| Mac | dense-405b-sn40l-64 | 43.523 | 35.889 | 36.173 | -17.54% | 5/6 | +0.79% | 2/6 |
| Mac | moe-1t-h100x1024 | 8.658 | 4.870 | 4.699 | -43.75% | 6/6 | -3.51% | 5/6 |
| Mac | Sum per launch | 64.076 | 49.125 | 47.112 | -23.33% | 6/6 | -4.10% | 3/6 |
| Linux, 1 vCPU | dense-405b-h100x64 | 12.473 | 9.591 | 9.328 | -23.10% | 6/6 | -2.75% | 5/6 |
| Linux, 1 vCPU | dense-405b-sn40l-64 | 63.013 | 52.250 | 51.478 | -17.08% | 5/6 | -1.48% | 4/6 |
| Linux, 1 vCPU | moe-1t-h100x1024 | 8.958 | 4.712 | 4.799 | -47.40% | 6/6 | +1.85% | 4/6 |
| Linux, 1 vCPU | Sum per launch | 84.483 | 66.726 | 66.561 | -21.02% | 6/6 | -0.25% | 4/6 |
| Linux, 2 vCPUs | dense-405b-h100x64 | 31.188 | 28.945 | 23.730 | -7.19% | 3/6 | -18.02% | 6/6 |
| Linux, 2 vCPUs | dense-405b-sn40l-64 | 125.465 | 112.670 | 119.958 | -10.20% | 5/6 | +6.47% | 4/6 |
| Linux, 2 vCPUs | moe-1t-h100x1024 | 18.782 | 11.309 | 10.755 | -39.79% | 5/6 | -4.89% | 4/6 |
| Linux, 2 vCPUs | Sum per launch | 174.205 | 152.222 | 161.900 | -12.62% | 5/6 | +6.36% | 5/6 |

## Step controls

| Configuration | Workload | A, µs | B, µs | C, µs | B vs A | B wins | C vs B | C wins |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Mac | dense-70b-corsair | 3.699 | 3.491 | 3.658 | -5.61% | 3/6 | +4.78% | 2/6 |
| Mac | dense-70b-per-layer | 13.043 | 13.452 | 14.095 | +3.13% | 4/6 | +4.78% | 2/6 |
| Mac | deepseek-v3-ep-sn40l | 431.012 | 457.661 | 454.694 | +6.18% | 1/6 | -0.65% | 3/6 |

These controls time execution of an existing plan. They stay outside the search total. B's DeepSeek control took more time than A's in five blocks. All observations are retained.

## Paired blocks

| Configuration | Order | A sum, ms | B sum, ms | C sum, ms | B vs A | C vs B |
|---|---|---:|---:|---:|---:|---:|
| Mac | ABC | 64.930 | 56.010 | 52.177 | -13.74% | -6.84% |
| Mac | BCA | 63.222 | 53.327 | 54.637 | -15.65% | +2.46% |
| Mac | CAB | 75.645 | 43.708 | 47.420 | -42.22% | +8.49% |
| Mac | BAC | 65.972 | 44.923 | 46.804 | -31.91% | +4.19% |
| Mac | ACB | 62.019 | 53.405 | 44.943 | -13.89% | -15.85% |
| Mac | CBA | 47.653 | 44.812 | 43.271 | -5.96% | -3.44% |
| Linux, 1 vCPU | ABC | 84.360 | 67.031 | 66.767 | -20.54% | -0.39% |
| Linux, 1 vCPU | BCA | 84.606 | 66.456 | 68.007 | -21.45% | +2.33% |
| Linux, 1 vCPU | CAB | 89.025 | 66.996 | 66.494 | -24.75% | -0.75% |
| Linux, 1 vCPU | BAC | 80.001 | 64.795 | 62.716 | -19.01% | -3.21% |
| Linux, 1 vCPU | ACB | 78.979 | 62.331 | 63.375 | -21.08% | +1.68% |
| Linux, 1 vCPU | CBA | 129.183 | 123.429 | 66.629 | -4.45% | -46.02% |
| Linux, 2 vCPUs | ABC | 169.899 | 149.342 | 198.231 | -12.10% | +32.74% |
| Linux, 2 vCPUs | BCA | 138.552 | 331.454 | 184.478 | +139.23% | -44.34% |
| Linux, 2 vCPUs | CAB | 302.751 | 187.143 | 184.748 | -38.19% | -1.28% |
| Linux, 2 vCPUs | BAC | 190.041 | 151.930 | 125.509 | -20.05% | -17.39% |
| Linux, 2 vCPUs | ACB | 175.816 | 152.514 | 139.322 | -13.25% | -8.65% |
| Linux, 2 vCPUs | CBA | 172.593 | 141.171 | 128.886 | -18.21% | -8.70% |

## Sensitivity to reversing the order

The following entries are percent changes computed using geometric means of the time ratios in mirrored blocks. A negative value means the candidate took less time. The machine-readable [sensitivity data](timings/sensitivity.json) use reductions, with the opposite sign.

| Configuration | Builds | ABC & CBA | BCA & ACB | CAB & BAC |
|---|---|---:|---:|---:|
| Mac | B vs A | -9.93% | -14.77% | -37.27% |
| Mac | C vs B | -5.16% | -7.14% | +6.32% |
| Linux, 1 vCPU | B vs A | -12.87% | -21.27% | -21.93% |
| Linux, 1 vCPU | C vs B | -26.67% | +2.00% | -1.99% |
| Linux, 2 vCPUs | B vs A | -15.21% | +44.06% | -29.70% |
| Linux, 2 vCPUs | C vs B | +10.08% | -28.70% | -9.69% |

B improved all three mirrored pairs on the Mac and the one-vCPU guest. The dual-vCPU middle pair reversed sign. In particular, the second block included a B time of 331.454 ms. The [host load observations](timings/host-load.tsv) and [process counters](timings/linux/resources.tsv) should be read alongside that series.

## Linux process counters

| Configuration | Build | Median CPU time (s) | Median peak RSS (KiB) |
|---|---|---:|---:|
| Linux, 1 vCPU | A | 74.215 | 20,104 |
| Linux, 1 vCPU | B | 75.410 | 20,092 |
| Linux, 1 vCPU | C | 74.435 | 20,088 |
| Linux, 2 vCPUs | A | 94.780 | 21,302 |
| Linux, 2 vCPUs | B | 93.800 | 21,176 |
| Linux, 2 vCPUs | C | 91.575 | 21,078 |

The CPU seconds cover whole Criterion invocations, including adaptive iteration counts. The [measurement method](METHODS.md) explains why these counters do not give CPU cost per search or isolated planner memory.
