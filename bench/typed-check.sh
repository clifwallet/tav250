#!/usr/bin/env bash
# The 14 everyday requests on the current version, on its own port: bench/typed-check.sh LABEL (about 3 minutes)
cd "$(dirname "$(readlink -f "$0")")/.." || exit 1
R=$(mktemp -d)
XDG_RUNTIME_DIR=$R LLM_PORT=8099 agent/model-server house >"$R/log" 2>&1 & S=$!
trap 'kill $S 2>/dev/null; wait $S; grep guarded "$R/log"' EXIT
until curl -sf -m 2 http://127.0.0.1:8099/health >/dev/null; do kill -0 $S || { tail -2 "$R/log"; exit 1; }; sleep 1; done
timeout 420 python3 bench/agentbench.py run --url http://127.0.0.1:8099 --label "${1:?label}" --set typed2 2>&1 | tail -26
