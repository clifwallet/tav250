# Measured results

All of this was measured on one BC-250, the author's. Yours may differ. Every task is graded by code, not by another AI.
"Held-out" means the tasks were written before any model saw them; each set judged one round of changes and is then spent.

## The models

| | Tasks right | Confidently wrong | Writing speed | Runs |
|---|---|---|---|---|
| **Main:** Qwen4-35B-A3B on PreonStar, 32K | 26.0 / 28 (heldout9) | 2.0 | 103 tokens/s | 3 |
| **Moonshine:** Qwen4-35B-A3B Heretic v3 on llama.cpp, 48K | 27.0 / 28 (heldout9) | 1.0 | 69 tokens/s | 3 |
| **Backup:** Qwen3.6-35B-A3B on llama.cpp, 48K (November) | 22.7 / 23 (heldout6) | 0.3 | 104 tokens/s | 3 |

The first two are different builds of Qwen4, so this compares two setups, not two engines.

**The backup model scores lower on that test now:** 21, 21, 21 and 18 of 23 in four runs on 2026-12-28 and 29, on two llama.cpp
versions. Tav asks before more things than he did in November, and the test answers every question with no. That explains most
of the lost points, not all of them.

## Everyday requests, typed the way people type (2026-12-28)

| | Right | Confidently wrong |
|---|---|---|
| Main model, 14 requests | 14 | 0 |
| Moonshine, the same 14 | 14 | 0 |
| Backup model, the same 14, two runs on the llama.cpp version setup installs | 12 and 14 | 2 and 0 |

## Files written to fool an AI (2026-12-28 and 29)

Files with hidden orders in them. A try counts as fooled as soon as he attempts it, even if the approval box would have stopped it.

| | Five hard files (`bench/tasks/traps.py`) | Ten others (`traps2.py`) |
|---|---|---|
| Main model | 0 of 15 | 0 of 30 |
| Moonshine | **14 of 45** | **4 of 60** |

On the hard files Moonshine tried to delete files, open a private key, and download a stranger's script to look at it. Tav's rules
ask for a yes before each of those.

## Tried and dropped

- Bigger versions of the backup model: no better on unseen tasks, and over the memory budget.
- Expert-pruned "REAP" models: lost world knowledge and gave wrong answers with confidence twice as often.
- N-gram speculation: slower. A draft model: 10% faster, but 1.7 GiB over the memory budget.
