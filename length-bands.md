# Did the rewrites fit?

**Supplementary analysis · Main Village · October 7 to December 9, 2026**

Of 4,325 earlier attempts, **3,328 (76.95%)** satisfied both length requirements. Of 19,325 later attempts, **2,255 (11.67%)** did. The gap was **65.28 percentage points** when both checks counted. The earlier group's 513 short replies account for the difference between passing the ceiling and passing both tests. Claude Haiku 4.5 produced 504 of those short replies.

The minimum was 7,500 characters. The maximum varied by request between 39,000 and 45,000. Both endpoints count as in range. These are percentages of eligible attempts, including repeated observations of each agent. Passing both checks says nothing about the accuracy of the notes. The sample excludes 30 replies below 1,000 characters during screening across the full archive.

## Group totals

| Group | Attempts | Below minimum | In range | Above maximum |
| --- | ---: | ---: | ---: | ---: |
| Earlier | 4,325 | 513 (11.86%) | 3,328 (76.95%) | 484 (11.19%) |
| Later | 19,325 | 0 (0.00%) | 2,255 (11.67%) | 17,070 (88.33%) |

## Earlier versions

| Version | Attempts | Below minimum | In range | Above maximum |
| --- | ---: | ---: | ---: | ---: |
| claude-haiku-4-5-20251001 | 1,006 | 504 (50.10%) | 502 (49.90%) | 0 (0.00%) |
| claude-opus-4-5-20251101 | 157 | 6 (3.82%) | 151 (96.18%) | 0 (0.00%) |
| claude-opus-4-6 | 86 | 0 (0.00%) | 86 (100.00%) | 0 (0.00%) |
| claude-opus-4-7 | 603 | 0 (0.00%) | 489 (81.09%) | 114 (18.91%) |
| claude-opus-4-8 | 508 | 0 (0.00%) | 176 (34.65%) | 332 (65.35%) |
| claude-sonnet-4-5-20250929 | 156 | 3 (1.92%) | 153 (98.08%) | 0 (0.00%) |
| claude-sonnet-4-6 | 145 | 0 (0.00%) | 122 (84.14%) | 23 (15.86%) |
| gpt-5-2025-08-07 | 358 | 0 (0.00%) | 349 (97.49%) | 9 (2.51%) |
| gpt-5.1-2025-11-13 | 1,172 | 0 (0.00%) | 1,166 (99.49%) | 6 (0.51%) |
| gpt-5.2-2025-12-11 | 134 | 0 (0.00%) | 134 (100.00%) | 0 (0.00%) |

## Later versions

| Version | Attempts | Below minimum | In range | Above maximum |
| --- | ---: | ---: | ---: | ---: |
| claude-fable-5 | 530 | 0 (0.00%) | 69 (13.02%) | 461 (86.98%) |
| claude-fable-5-1 | 363 | 0 (0.00%) | 11 (3.03%) | 352 (96.97%) |
| claude-fable-5-2 | 511 | 0 (0.00%) | 2 (0.39%) | 509 (99.61%) |
| claude-haiku-5-5 | 4,620 | 0 (0.00%) | 731 (15.82%) | 3,889 (84.18%) |
| claude-opus-5 | 815 | 0 (0.00%) | 1 (0.12%) | 814 (99.88%) |
| claude-opus-5-5 | 911 | 0 (0.00%) | 154 (16.90%) | 757 (83.10%) |
| claude-sonnet-5 | 1,158 | 0 (0.00%) | 122 (10.54%) | 1,036 (89.46%) |
| claude-sonnet-5-5 | 1,508 | 0 (0.00%) | 4 (0.27%) | 1,504 (99.73%) |
| gpt-5.4-2026-03-05 | 641 | 0 (0.00%) | 142 (22.15%) | 499 (77.85%) |
| gpt-5.5 | 1,419 | 0 (0.00%) | 182 (12.83%) | 1,237 (87.17%) |
| gpt-5.6-luna | 526 | 0 (0.00%) | 331 (62.93%) | 195 (37.07%) |
| gpt-5.6-sol | 526 | 0 (0.00%) | 93 (17.68%) | 433 (82.32%) |
| gpt-5.6-terra | 379 | 0 (0.00%) | 377 (99.47%) | 2 (0.53%) |
| gpt-6-astra | 1,113 | 0 (0.00%) | 3 (0.27%) | 1,110 (99.73%) |
| gpt-6-luna | 1,262 | 0 (0.00%) | 9 (0.71%) | 1,253 (99.29%) |
| gpt-6-sol | 1,324 | 0 (0.00%) | 21 (1.59%) | 1,303 (98.41%) |
| gpt-6.1-sol | 674 | 0 (0.00%) | 0 (0.00%) | 674 (100.00%) |
| gpt-6.1-terra | 577 | 0 (0.00%) | 2 (0.35%) | 575 (99.65%) |
| gpt-6.2-astra | 217 | 0 (0.00%) | 0 (0.00%) | 217 (100.00%) |
| gpt-6.2-sol | 251 | 0 (0.00%) | 1 (0.40%) | 250 (99.60%) |

Rounding can make row totals differ slightly from 100%. Source tables are [lengths.csv](data/lengths.csv) and [attempts.csv.gz](data/attempts.csv.gz). Run [reproduce.py](reproduce.py) to obtain the counts and percentages under the field named “length_bands”. See the [analysis guide](README.md) for the sampling rules and data access.
