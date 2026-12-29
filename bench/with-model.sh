#!/usr/bin/env bash
# Start a model on its own port, run a command, stop the model: [WITH_MODE=moonshine] bench/with-model.sh COMMAND... (port 8099)
cd "$(dirname "$(readlink -f "$0")")/.." || exit 1
R=$(mktemp -d)
XDG_RUNTIME_DIR=$R LLM_PORT=8099 agent/model-server "${WITH_MODE:-house}" >"$R/log" 2>&1 & S=$!
trap 'kill $S 2>/dev/null; wait $S; grep guarded "$R/log"' EXIT
until curl -sf -m 2 http://127.0.0.1:8099/health >/dev/null; do kill -0 $S || { tail -2 "$R/log"; exit 1; }; sleep 1; done
"$@"
