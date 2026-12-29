#!/usr/bin/env bash
# Download Qwen3.6-35B-A3B quants (SHA-256 checked) and benchmark each with thinking off.
# Usage: bench/quant-sweep.sh IQ2_XXS IQ1_M ...
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
REPO=unsloth/Qwen3.6-35B-A3B-GGUF
M=${LLM_MODELS:-$HOME/models}
QWEN_SAMPLING="--temp 0.6 --top-k 20 --top-p 0.95 --min-p 0 --presence-penalty 1.0"
TREE=$(curl -sf "https://huggingface.co/api/models/$REPO/tree/main?expand=true")
for Q in "$@"; do
  NAME=Qwen3.6-35B-A3B-UD-$Q.gguf
  if [ ! -f "$M/$NAME" ]; then
    SHA=$(echo "$TREE" | jq -r --arg p "$NAME" '.[] | select(.path==$p) | .lfs.oid')
    [ -n "$SHA" ] && [ "$SHA" != null ] || { echo "no checksum for $NAME"; exit 1; }
    echo "Downloading $NAME"
    for try in $(seq 1 30); do  # resumes; the CDN sometimes resets long transfers
      curl -fL --http1.1 --retry 5 --retry-all-errors -C - -o "$M/$NAME.part" \
        "https://huggingface.co/$REPO/resolve/main/$NAME" && break
      echo "download interrupted, resuming (try $try)"; sleep 5
    done
    echo "$SHA  $M/$NAME.part" | sha256sum -c --quiet || { echo "BAD checksum: $NAME"; rm -f "$M/$NAME.part"; exit 1; }
    mv "$M/$NAME.part" "$M/$NAME"
  fi
done
for Q in "$@"; do
  BENCH_LABEL=qwen-$(echo "$Q" | tr 'A-Z_' 'a-z-')-nothink BENCH_SAMPLING="$QWEN_SAMPLING" BENCH_UB=1024 \
    bash "$HERE/run.sh" "$M/Qwen3.6-35B-A3B-UD-$Q.gguf" --repeat 3 \
    --extra '{"chat_template_kwargs": {"enable_thinking": false}}'
done
