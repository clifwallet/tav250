#!/usr/bin/env bash
# Download one GGUF from Hugging Face into ~/models, resuming, and check its SHA-256.
# Usage: bench/fetch.sh <owner/repo> <path/in/repo.gguf> [local-name.gguf]
set -euo pipefail
REPO=$1; FILE=$2; NAME=${3:-$(basename "$FILE")}
M=${LLM_MODELS:-$HOME/models}
mkdir -p "$M"
[ -f "$M/$NAME" ] && { echo "already have $NAME"; exit 0; }
DIR=$(dirname "$FILE"); [ "$DIR" = . ] && DIR="" || DIR="/$DIR"
# python3 instead of jq: Bazzite has python3 but not jq.
SHA=$(curl -sf "https://huggingface.co/api/models/$REPO/tree/main$DIR?expand=true" |
      python3 -c 'import json,sys; print(next((f.get("lfs") or {}).get("oid", "") for f in json.load(sys.stdin) if f["path"] == sys.argv[1]))' "$FILE" 2>/dev/null || true)
[ -n "$SHA" ] && [ "$SHA" != null ] || { echo "no checksum for $REPO/$FILE"; exit 1; }
echo "Downloading $REPO/$FILE -> $NAME"
for try in $(seq 1 30); do  # resumes; the CDN sometimes resets long transfers
  curl -fL --http1.1 --retry 5 --retry-all-errors -C - -o "$M/$NAME.part" \
    "https://huggingface.co/$REPO/resolve/main/$FILE" && break
  echo "download interrupted, resuming (try $try)"; sleep 5
done
echo "$SHA  $M/$NAME.part" | sha256sum -c --quiet || { echo "BAD checksum: $NAME"; rm -f "$M/$NAME.part"; exit 1; }
mv "$M/$NAME.part" "$M/$NAME"
echo "ok $NAME"
