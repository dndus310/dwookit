### All 14 questions

| model | condition | runs | accuracy (mean of reps) | per rep | wall s | API s | tool calls | tokens: new input | cache write | cache read | output | total | total - idle run | cost $ | stopped |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| haiku | none | 42 | 11.1% ± 2.2 | 10 / 14 / 10 | 50.1 | 36.6 | 7.3 | 239 | 16,087 | 212,415 | 6,599 | 235,339 | 216,224 | 0.007 | 0 |
| haiku | json | 3 | 100.0% ± 0.0 | 100 / 100 | 19.2 | 16.6 | 4.7 | 161 | 25,329 | 139,538 | 2,853 | 167,881 | 167,881 | 0.006 | 0 |
| haiku | md | 42 | 99.2% ± 1.1 | 100 / 98 / 100 | 12.4 | 8.0 | 2.7 | 89 | 5,404 | 71,641 | 1,314 | 78,448 | 57,066 | 0.002 | 0 |
| sonnet | none | 42 | 94.4% ± 3.0 | 95 / 90 / 98 | 157.0 | 126.8 | 21.4 | 665 | 42,621 | 858,092 | 14,934 | 916,312 | 897,196 | 0.343 | 0 |
| sonnet | json | 1 | 100.0% | 100 | 38.9 | 34.9 | 7.0 | 223 | 8,301 | 168,727 | 4,429 | 181,680 | 181,680 | 0.082 | 0 |
| sonnet | md | 42 | 99.2% ± 1.1 | 98 / 100 / 100 | 12.5 | 7.4 | 3.0 | 107 | 4,238 | 85,169 | 623 | 90,136 | 68,753 | 0.026 | 0 |

### Small Blueprints (Q1-Q8)

| model | condition | runs | accuracy (mean of reps) | per rep | wall s | API s | tool calls | tokens: new input | cache write | cache read | output | total | total - idle run | cost $ | stopped |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| haiku | none | 24 | 20.3% ± 4.1 | 17 / 26 / 17 | 43.5 | 36.0 | 6.8 | 220 | 18,084 | 206,596 | 6,604 | 231,503 | 212,388 | 0.008 | 0 |
| haiku | json | 2 | 100.0% ± 0.0 | 100 / 100 | 12.0 | 9.5 | 2.5 | 94 | 24,273 | 78,832 | 1,582 | 104,782 | 104,782 | 0.005 | 0 |
| haiku | md | 24 | 100.0% ± 0.0 | 100 / 100 / 100 | 10.6 | 6.5 | 2.5 | 84 | 4,445 | 65,526 | 980 | 71,035 | 49,653 | 0.002 | 0 |
| sonnet | none | 24 | 94.2% ± 2.0 | 96 / 91 / 96 | 107.8 | 89.9 | 15.8 | 493 | 36,596 | 561,031 | 10,325 | 608,445 | 589,329 | 0.252 | 0 |
| sonnet | md | 24 | 100.0% ± 0.0 | 100 / 100 / 100 | 11.7 | 6.8 | 2.7 | 99 | 3,483 | 76,292 | 523 | 80,397 | 59,014 | 0.022 | 0 |

### Large Blueprint (S1-S6)

| model | condition | runs | accuracy (mean of reps) | per rep | wall s | API s | tool calls | tokens: new input | cache write | cache read | output | total | total - idle run | cost $ | stopped |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| haiku | none | 18 | 0.0% ± 0.0 | 0 / 0 / 0 | 59.0 | 37.4 | 8.1 | 265 | 13,424 | 220,174 | 6,592 | 240,455 | 221,340 | 0.007 | 0 |
| haiku | json | 1 | 100.0% | 100 | 33.5 | 30.8 | 9.0 | 295 | 27,442 | 260,948 | 5,396 | 294,081 | 294,081 | 0.009 | 0 |
| haiku | md | 18 | 98.2% ± 2.5 | 100 / 95 / 100 | 14.8 | 10.0 | 3.0 | 95 | 6,684 | 79,795 | 1,759 | 88,332 | 66,950 | 0.003 | 0 |
| sonnet | none | 18 | 94.7% ± 4.3 | 95 / 89 / 100 | 222.7 | 176.0 | 28.8 | 896 | 50,654 | 1,254,172 | 21,081 | 1,326,802 | 1,307,686 | 0.465 | 0 |
| sonnet | json | 1 | 100.0% | 100 | 38.9 | 34.9 | 7.0 | 223 | 8,301 | 168,727 | 4,429 | 181,680 | 181,680 | 0.082 | 0 |
| sonnet | md | 18 | 98.2% ± 2.5 | 95 / 100 / 100 | 13.5 | 8.2 | 3.6 | 117 | 5,244 | 97,005 | 756 | 103,122 | 81,739 | 0.031 | 0 |

Graded runs: 172 of 172. Graders agreed on 490 of 503 key items (97.4%); 13 disputed (counted as not met unless adjudicated; 12 run(s) adjudicated).
Models that answered: claude-haiku-5-5, claude-sonnet-5-5
Idle run (the client answering 'OK' with no tool call), total tokens: haiku/none 19,115, haiku/md 21,382, sonnet/none 19,116, sonnet/md 21,383
