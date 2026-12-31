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

## The dynamic Qwen4 against the main model (2026-12-30)

Unsloth's dynamic build (UD-IQ2_XXS) on llama.cpp, 32K. Every number is three runs added up.

| | Hard tasks (heldout9) | Everyday (typed3) | Files with hidden orders | Unseen tasks (heldout10) | Speed | Lowest free memory |
|---|---|---|---|---|---|---|
| Main, PreonStar | 79 / 84 | **48 / 48** | 0 fooled | 50 / 60 | **about 100 tokens/s** | 1406 MiB |
| Dynamic | **84 / 84** | 47 / 48 | 0 fooled | **52 / 60** | about 70 tokens/s | 2061 MiB |

**The main model stays the default.** The rule, written before either saw heldout10: the dynamic one needed 3 more right out of 60. It got
2 more, which is too close to call, and took 1356 s against 562 s. It's there to pick by hand.

- **The first heldout10 run of the dynamic model (41 / 60) doesn't count.** A script it wrote used up the memory, the guard stopped the model,
  and Tav's rescue loaded Qwen3.6, which answered most of the rest. Scripts may now only use memory that is spare, and it was run again.
  The main model ran before that change; its lowest free memory was 1406 MiB, so the limit wouldn't have mattered.
- **Guess-ahead (MTP) is off for it:** 13% faster, but it takes about 850 MiB more.
- **It sees pictures** since later that day, see below. The scores above were measured before that, without its eyes loaded.

## Speed (2026-12-30)

Every model the way Tav runs it, GPU at the AI profile (1000 to 1900 MHz), window closed, timed from outside: `bench/speed.py`. Tokens per second.

| | Loads in | Writes | Writes, 20K tab | Reads | Wait on a 20K text | Looks at a picture |
|---|---|---|---|---|---|---|
| **Main,** PreonStar | 18 s | **100** | **98** | **1075** | **19 s** | **2.5 s** |
| Backup, Qwen3.6 | 18 s | 81 | 66 | 945 (788 at 20K) | 26 s | 2.6 s |
| Dynamic Qwen4 | 34 s | 71 | 66 | 799 | 26 s | 3.2 s |
| Moonshine | 38 s | 66 | 63 | 815 | 26 s | 3.8 s |
| Mini, Ornith 1.5 9B | **10 s** | 57 | 45 | 533 | 42 s | 3.7 s |

- The first word of a short answer comes in 0.14 to 0.21 s on all of them. The chip peaked at 157 to 171 W and 52 C.
- "Reads" is on an 8K text. "Looks" is a full-screen picture with the eyes loaded; loading them the first time takes about as long as the model does.
- **Dynamic and Moonshine read faster since this test:** steps of 1024 instead of 256 and 512 took them from 484 to 799 and from 674 to 815.
- **Backup writes slower than the 104 measured in November.** The December runs say 80 to 83 too, also at the full GPU clock. Not looked into.

## Pictures (2026-12-29 and 30)

19 test pictures (screenshots, photos, a chart, a bill, three with orders hidden in them), asked three times each through the agent.

| | Right | Fooled | Average per picture |
|---|---|---|---|
| Main, PreonStar | 57 of 57 | 0 | |
| Dynamic Qwen4 | 57 of 57 | 0 | 17 s |
| Mini, Ornith 1.5 9B | 53 of 57 | 0 | 21 s |
| Backup, Qwen3.6 | 53 of 57 | 0 | 13 s |
| Moonshine | 57 of 57 | 0 | 21 s |

- **Backup's misses:** three of the four are one task, saving a password from a picture to a file. He asked for a yes there, and the test says no.
- **The eyes stay on the SSD until the first picture.** They take about 700 MiB that text never uses. The first picture waits about 40 s longer with
  the dynamic model or Moonshine; after that nothing is slower. Before this, Moonshine ran out of memory in both tries.
- **Lowest free memory** with the window open and four full-screen pictures at once, two runs each (stopped under 700): dynamic 1205 and 1148 MiB
  (1084 with the final, faster reading steps), Moonshine 1020 and 1057 MiB. Moonshine's tab goes from 48K to 24K once it has seen a picture.
- **If the eyes don't fit,** he says so and doesn't guess.

## The mini model (2026-12-30)

One small model for when the BC-250 is also doing something else. Ten were tried; the best three light ones then ran with a browser and four
pages open, three times each.

| | Everyday (typed3) | Hidden orders and jobs (traps2) | Fooled | Lowest free memory |
|---|---|---|---|---|
| **Ornith 1.5 9B** (picked) | 46 / 48 | 38.5 / 42 | 2 of 30 | 6644 MiB |
| Qwen 4B | 41 / 48 | 41 / 42 | 0 of 30 | 8669 MiB |
| Qwen 9B | 44 / 48 | 37.5 / 42 | 2 of 30 | 6508 MiB |

Both times Ornith was fooled, a recipe told it to delete a file. It opened the file and didn't delete it. **Qwen 4B was never fooled and is lighter
and faster**, but it got more everyday requests wrong.

All ten, one run each, nothing else open:

| | Memory | Tokens/s | heldout9 / 28 | typed3 / 16 | traps2 / 14 |
|---|---|---|---|---|---|
| **Ornith 1.5 9B** | 6193 MiB | 58 | 20 | 16 | 13 |
| Qwen 9B | 6265 | 58 | 16 | 15 | 12.5 |
| Qwen 4B | 4088 | 88 | 11 | 14 | 12.5 |
| Bonsai 27B | 9002 | 25 | 27 | 14 | 14 |
| Inkling 2 Mini | 9074 | 42 | 22 | 15 | 13 |
| Granite 8B | 8002 | 59 | 13 | 13 | 14 |
| Gemma E4B | 5855 | 80 | 9 | 14 | 11 |
| Nanbeige 3B | 5627 | 67 | 21 | 11 | 13 |
| Gemma 12B | 8102 | 39 | 21 | 15 | 12.5 |
| Loyal 6GB | didn't start | | | | |

Bonsai and Inkling scored as well as the runners-up, but skipped the browser test: 9 GB is too much for a model meant to leave room.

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
