#!/usr/bin/env bash
# Start llama-server for one model with the agent's settings, run the benchmark, stop the server.
# Usage: bench/run.sh <qwen|moonshine|qwen-iq2m|gptoss|lfm|granite|gemma|/path/to/model.gguf> [bench.py run options]
# Env:   BENCH_RUNNER=agent (score the real agent via agentbench.py), BENCH_CTX (default 32768), BENCH_PORT (8089), BENCH_SAMPLING (override sampling flags),
#        BENCH_UB (micro-batch), LLM_MODELS (default ~/models)
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
M=${LLM_MODELS:-$HOME/models}
PORT=${BENCH_PORT:-8089}
CTX=${BENCH_CTX:-32768}
KEY=${1:-}
[ -n "$KEY" ] || { sed -n '2,5p' "$0"; exit 2; }
shift

SAMPLING=""
UB=512
QWEN="--temp 0.6 --top-k 20 --top-p 0.95 --min-p 0 --presence-penalty 1.0"
case "$KEY" in
  qwen)    F=$M/Qwen3.6-35B-A3B-UD-IQ1_M.gguf; SAMPLING=$QWEN; UB=1024 ;;   # 9.8 GiB peak, the default since 2026-11-10
  qwen-iq2m) F=$M/Qwen3.6-35B-A3B-UD-IQ2_M.gguf; SAMPLING=$QWEN; UB=1024 ;;  # 11.1 GiB peak, used for runs before 2026-11-10
  gptoss)  F=$M/gpt-oss-20b-MXFP4.gguf ;;
  lfm)     F=$M/LFM2.5-8B-A1B-Q6_K.gguf ;;
  granite) F=$M/granite-4.0-h-tiny-Q4_K_M.gguf ;;
  gemma)   F=$M/gemma-3-12b-it-UD-Q4_K_XL.gguf ;;
  moonshine) F=$M/qwen4-heretic-v3/Qwen4-35B-A3B-Uncensored-Heretic-v3-GSQ-RCO-IQ2_S-00001-of-00002.gguf; UB=512
           SAMPLING="--temp 0.6 --top-k 20 --top-p 0.95 --min-p 0 --load-mode mmap --lazy-mode on -ot per_layer_token_embd=CPU" ;;  # 11.5 GB lookup table stays on the SSD
  *.gguf)  F=$KEY; KEY=$(basename "$KEY" .gguf) ;;
  *) echo "unknown model '$KEY'"; exit 2 ;;
esac
SAMPLING=${BENCH_SAMPLING-$SAMPLING}
UB=${BENCH_UB:-$UB}

[ -f "$F" ] || { echo "Model file missing: $F"; exit 1; }
if pgrep -x llama-server >/dev/null || pgrep -x llama-cli >/dev/null; then
  echo "Another model is running (llama-server or llama-cli). Close it first: they share GPU memory."
  exit 1
fi

# Cap thinking so it can't run away (llama-server reads these). Set LLAMA_ARG_THINK_BUDGET=-1 for no cap.
export LLAMA_ARG_THINK_BUDGET=${LLAMA_ARG_THINK_BUDGET:-1024}
export LLAMA_ARG_THINK_BUDGET_MESSAGE=${LLAMA_ARG_THINK_BUDGET_MESSAGE:-"Thinking budget reached. Answer now: use a tool if one can settle it, and say so if you are unsure."}

mkdir -p "$HERE/results"
LOG="$HERE/results/$KEY-server.log"
ARGS="-ngl 99 -fa on -c $CTX -ctk q8_0 -ctv q8_0 -np 1 --cache-ram 0 --ctx-checkpoints 3 -ub $UB $SAMPLING"
# shellcheck disable=SC2086
"$HERE/../agent/guarded" --floor 700 "${LLAMA_SERVER:-llama-server}" -m "$F" -a "$KEY" --host 127.0.0.1 --port "$PORT" $ARGS >"$LOG" 2>&1 &
SERVER=$!
trap 'kill $SERVER 2>/dev/null; wait $SERVER 2>/dev/null' EXIT

echo "Loading $(basename "$F") ..."
for _ in $(seq 1 300); do
  curl -sf -m 2 "http://127.0.0.1:$PORT/health" >/dev/null && break
  kill -0 $SERVER 2>/dev/null || { echo "Server stopped while loading. Last lines of $LOG:"; tail -20 "$LOG"; exit 1; }
  sleep 1
done
curl -sf -m 2 "http://127.0.0.1:$PORT/health" >/dev/null || { echo "Server did not start in 300 s. See $LOG"; exit 1; }

RUNNER=bench.py; [ "${BENCH_RUNNER:-}" = agent ] && RUNNER=agentbench.py
python3 "$HERE/$RUNNER" run --url "http://127.0.0.1:$PORT" --label "${BENCH_LABEL:-$KEY}" --server-args "$ARGS" "$@"
