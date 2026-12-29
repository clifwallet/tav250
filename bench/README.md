# bc250-bench

A benchmark for local agent models on the AMD BC-250. It measures what matters for an agent that should
feel quick: how fast the first token shows up, how fast text streams, and whether the model actually gets
real tasks right: calling tools, editing code, following instructions, and reading long logs.

Every task is graded automatically by code: hidden unit tests, exact answers, parsed configs. There is no
LLM judge, so runs can be compared over time and between machines.

## Run it

Needs `llama-server` (llama.cpp with Vulkan) and Python 3.10+. No pip packages.

```bash
bench/run.sh qwen                   # start the model, run everything, stop the model
bench/run.sh gptoss --only agent    # one category
bench/run.sh /path/to/any.gguf      # any GGUF file
python3 bench/bench.py compare bench/results/*.json
python3 bench/bench.py list
```

Already running a server? Point the bench at it:

```bash
python3 bench/bench.py run --url http://127.0.0.1:8088 --label my-run
```

A full run takes roughly 10 to 25 minutes, depending on the model and on how much it thinks.
Results go to `bench/results/<label>-<date>.json` and a readable `.md` next to it.

## What it measures

**Speed probes** (not scored): prompt processing and generation at about 60, 3K and 12K tokens of prompt,
plus a follow-up turn on a cached 3K-token conversation. That last one is what a normal chat turn in the
agent feels like.

**24 tasks** in seven categories:

| category | tasks | how it's graded |
|---|---|---|
| tools | pick the right tool, fill exact arguments, use two results, abstain when no tool is needed | arguments and final answer checked |
| agent | fix a bug, find the first error across logs, sum a CSV, rename across files, edit a config | the workspace is checked after the run: tests pass, config parses |
| code | write or fix four functions | hidden unit tests |
| instruct | exact JSON, exactly 3 short bullets, a bare shell command, admitting it doesn't know | parsed or pattern-matched |
| sysadmin | write a systemd unit | required lines checked |
| reason | power cost, token time, a logic puzzle, a weekday | exact answer |
| context | find one value and count errors in a 10K-token log | exact answer |

Agent tasks run in a throwaway folder. Code the model writes runs with no network (`unshare -rn`), a
30-second CPU limit, a 2 GB memory limit and a timeout.

While it runs, it records peak GPU memory, power and temperature from sysfs.

## Settings that matter

`run.sh` starts the server with the same settings as the local agent: flash attention, q8_0 KV cache,
32K context, one slot. Override with `BENCH_CTX`, `BENCH_UB` or `BENCH_SAMPLING`. Pass request options
with `--extra`, for example to turn off thinking on Qwen:

```bash
bench/run.sh qwen --extra '{"chat_template_kwargs": {"enable_thinking": false}}'
```

## Add a task

Add a dict to a list in `tasks/*.py`: an `id`, a `category`, a `prompt`, optional `tools` and `files`, and a
`check(ctx)` that returns `(score from 0 to 1, note)`. See `tasks/common.py` for the format.
